"""Build the offline Suez place catalog from raw OSM, optionally Overture Places.

Build-time only: ``pip install osmium shapely``. Neither dependency is needed by
the application. Input PBF/GeoJSON files are downloaded on a connected machine;
only the small generated catalog and Suez boundary ship to offline users.
"""
from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = ROOT / "static/map/suez-places.json"
DEFAULT_BOUNDARY_OUTPUT = ROOT / "static/map/suez-boundary.geojson"
NAME_KEYS = ("name:ar", "name", "official_name", "alt_name", "name:en", "short_name", "loc_name")
PLACE_KEYS = ("place", "amenity", "healthcare", "shop", "tourism", "historic",
              "leisure", "office", "craft", "public_transport", "railway",
              "aeroway", "natural", "man_made", "landuse", "building")
TRANSPORT_RAIL = {"station", "halt", "tram_stop", "subway_entrance"}
TRANSPORT_AIR = {"aerodrome", "terminal", "helipad"}
NATURAL_LANDMARKS = {"peak", "beach", "spring", "cave_entrance", "rock", "bay", "cape"}
MANMADE_LANDMARKS = {"lighthouse", "tower", "water_tower", "pier", "bridge", "monument"}
EXCLUDED_AMENITIES = {"bench", "waste_basket", "vending_machine", "post_box",
                      "telephone", "recycling", "drinking_water", "toilets"}
HEALTH_AMENITIES = {"hospital", "clinic", "doctors", "dentist", "pharmacy", "veterinary"}
EDUCATION_AMENITIES = {"school", "university", "college", "kindergarten", "library"}
SECURITY_AMENITIES = {"police", "fire_station", "courthouse", "townhall", "post_office"}
WORSHIP_AMENITIES = {"place_of_worship", "grave_yard"}
FOOD_AMENITIES = {"restaurant", "cafe", "fast_food", "food_court", "bar"}
MONEY_AMENITIES = {"bank", "atm", "bureau_de_change"}
KIND_LABELS = {"police": "قسم شرطة", "fire_station": "مطافئ", "hospital": "مستشفى",
               "clinic": "عيادة", "pharmacy": "صيدلية", "school": "مدرسة",
               "university": "جامعة", "place_of_worship": "دار عبادة",
               "restaurant": "مطعم", "cafe": "مقهى", "fuel": "محطة وقود",
               "bank": "بنك", "atm": "ماكينة صراف", "bus_stop": "موقف حافلات",
               "station": "محطة", "beach": "شاطئ"}


def names_from_tags(tags: dict[str, str]) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for key in NAME_KEYS:
        for value in tags.get(key, "").split(";"):
            value = value.strip()
            if value and len(value) <= 160 and value.casefold() not in seen:
                names.append(value)
                seen.add(value.casefold())
    return names


def classify(tags: dict[str, str], named: bool) -> tuple[str, str] | None:
    if tags.get("place"):
        return "منطقة", tags["place"]
    if tags.get("railway") in TRANSPORT_RAIL:
        return "مواصلات", tags["railway"]
    if tags.get("public_transport") or tags.get("highway") == "bus_stop":
        return "مواصلات", tags.get("public_transport") or "bus_stop"
    if tags.get("aeroway") in TRANSPORT_AIR:
        return "مواصلات", tags["aeroway"]
    amenity = tags.get("amenity", "")
    if amenity:
        if amenity in EXCLUDED_AMENITIES and not named:
            return None
        if amenity in HEALTH_AMENITIES:
            return "صحة", amenity
        if amenity in EDUCATION_AMENITIES:
            return "تعليم", amenity
        if amenity in SECURITY_AMENITIES:
            return "خدمات عامة", amenity
        if amenity in WORSHIP_AMENITIES:
            return "ديني", amenity
        if amenity in FOOD_AMENITIES:
            return "طعام", amenity
        if amenity in MONEY_AMENITIES:
            return "مال", amenity
        return "خدمات", amenity
    if tags.get("healthcare"):
        return "صحة", tags["healthcare"]
    if tags.get("shop"):
        return "تسوق", tags["shop"]
    if tags.get("tourism"):
        return "معلم", tags["tourism"]
    if tags.get("historic"):
        return "معلم", tags["historic"]
    if tags.get("leisure"):
        return "ترفيه", tags["leisure"]
    if tags.get("office"):
        return "إدارة", tags["office"]
    if tags.get("craft"):
        return "خدمات", tags["craft"]
    if tags.get("natural") in NATURAL_LANDMARKS:
        return "معلم طبيعي", tags["natural"]
    if tags.get("man_made") in MANMADE_LANDMARKS or (named and tags.get("man_made")):
        return "معلم", tags["man_made"]
    if named and tags.get("landuse"):
        return "منطقة", tags["landuse"]
    if named and tags.get("building"):
        return "مبنى", tags["building"]
    return None


def load_suez_boundary(path: Path):
    from shapely.geometry import shape

    payload = json.loads(path.read_text(encoding="utf-8"))
    features = payload.get("features", []) if payload.get("type") == "FeatureCollection" else [payload]
    matches = [feature for feature in features if feature.get("properties", {}).get("shapeISO") == "EG-SUZ"]
    if len(matches) != 1:
        raise ValueError("Boundary source must contain exactly one EG-SUZ feature")
    feature = matches[0]
    geometry = shape(feature["geometry"])
    if geometry.is_empty or not geometry.is_valid:
        raise ValueError("Suez boundary geometry is empty or invalid")
    return feature, geometry


def build_osm_places(pbf: Path, boundary) -> list[dict]:
    import osmium
    from shapely.geometry import Point, shape

    factory = osmium.geom.GeoJSONFactory()
    places = []
    min_lon, min_lat, max_lon, max_lat = boundary.bounds
    for obj in osmium.FileProcessor(str(pbf)).with_areas():
        if not (obj.is_node() or obj.is_area()):
            continue
        tags = {tag.k: tag.v for tag in obj.tags}
        if not any(key in tags for key in PLACE_KEYS) and tags.get("highway") != "bus_stop":
            continue
        names = names_from_tags(tags)
        classification = classify(tags, bool(names))
        if classification is None:
            continue
        if obj.is_node():
            if not obj.location.valid():
                continue
            if not (min_lon <= obj.location.lon <= max_lon and min_lat <= obj.location.lat <= max_lat):
                continue
            point = Point(obj.location.lon, obj.location.lat)
            source_id = f"osm:n:{obj.id}"
            geometry_kind = "node"
        else:
            # Most Egyptian areas are far from Suez. Reject by their envelope
            # before constructing a costly Shapely polygon.
            ring_points = [(node.lon, node.lat) for ring in obj.outer_rings() for node in ring
                           if node.location.valid()]
            if not ring_points:
                continue
            left = min(x for x, _ in ring_points)
            right = max(x for x, _ in ring_points)
            bottom = min(y for _, y in ring_points)
            top = max(y for _, y in ring_points)
            if right < min_lon or left > max_lon or top < min_lat or bottom > max_lat:
                continue
            try:
                area = shape(json.loads(factory.create_multipolygon(obj)))
            except (ValueError, RuntimeError):
                continue
            if area.is_empty or not area.is_valid:
                continue
            point = area.representative_point()
            geometry_kind = "relation" if not obj.from_way() else "way"
            source_id = f"osm:{'r' if geometry_kind == 'relation' else 'w'}:{obj.orig_id()}"
        if not boundary.covers(point):
            continue
        category, kind = classification
        label = names[0] if names else KIND_LABELS.get(kind, category + " غير مسمى")
        places.append({"id": source_id, "name": label, "names": names,
                       "named": bool(names), "category": category, "kind": kind,
                       "lon": round(point.x, 6), "lat": round(point.y, 6),
                       "source": "OpenStreetMap", "geometry": geometry_kind})
    return places


def normalize_name(value: str) -> str:
    return re.sub(r"\s+", " ", value.casefold().strip())


def deduplicate_osm(places: list[dict]) -> list[dict]:
    """Prefer a mapped point over a nearby area with the same exact name."""
    nodes: dict[str, list[dict]] = {}
    for item in places:
        if item["geometry"] == "node" and item["named"]:
            nodes.setdefault(normalize_name(item["name"]), []).append(item)
    result = []
    for item in places:
        if item["geometry"] in {"way", "relation"} and item["named"]:
            nearby = nodes.get(normalize_name(item["name"]), [])
            if any(math.hypot((node["lat"] - item["lat"]) * 111000,
                              (node["lon"] - item["lon"]) * 96000) < 30
                   for node in nearby):
                continue
        result.append(item)
    return result


def overture_category(kind: str) -> str:
    if kind in {"atm", "bank", "credit_union"}:
        return "مال"
    if any(part in kind for part in ("clinic", "hospital", "pharmacy", "dentist")):
        return "صحة"
    if any(part in kind for part in ("school", "college", "university")):
        return "تعليم"
    if any(part in kind for part in ("restaurant", "cafe", "food", "bakery")):
        return "طعام"
    if any(part in kind for part in ("store", "shop", "market")):
        return "تسوق"
    if any(part in kind for part in ("gas_station", "fuel", "post_office")):
        return "خدمات"
    if any(part in kind for part in ("gym", "fitness", "sports", "park")):
        return "ترفيه"
    if any(part in kind for part in ("mosque", "church", "worship")):
        return "ديني"
    if any(part in kind for part in ("government", "administration")):
        return "إدارة"
    return "معلم"


def add_overture(places: list[dict], path: Path, boundary, min_confidence: float = 0.9) -> Counter:
    """Merge an Overture bbox GeoJSON export; preserve IDs and source provenance."""
    from shapely.geometry import Point

    payload = json.loads(path.read_text(encoding="utf-8"))
    counts: Counter = Counter()
    existing = [(normalize_name(alias), item["lon"], item["lat"])
                for item in places if item["named"] for alias in item["names"]]
    for feature in payload.get("features", []):
        properties = feature.get("properties") or {}
        geometry = feature.get("geometry") or {}
        if geometry.get("type") != "Point":
            counts["non_point"] += 1
            continue
        lon, lat = geometry["coordinates"][:2]
        name = str(properties.get("name") or "").strip()
        if not name or len(name) > 160 or not boundary.covers(Point(lon, lat)):
            counts["unnamed_or_outside"] += 1
            continue
        confidence = properties.get("confidence")
        if confidence is None or float(confidence) < min_confidence:
            counts["low_confidence"] += 1
            continue
        name_key = normalize_name(name)
        # This is deliberately conservative: same name within ~70m is a likely
        # duplicate; names shared by distant branches remain separate.
        if any(n == name_key and abs(x - lon) < 0.00075 and abs(y - lat) < 0.00075
               for n, x, y in existing):
            counts["duplicate"] += 1
            continue
        source_id = str(properties.get("id") or "").strip()
        if not source_id:
            counts["missing_id"] += 1
            continue
        upstream = properties.get("sources_json") or []
        if isinstance(upstream, str):
            upstream = json.loads(upstream)
        upstream = sorted({(str(item.get("dataset")), str(item.get("license")))
                           for item in upstream if item.get("dataset") and item.get("license")})
        if not upstream:
            counts["missing_provenance"] += 1
            continue
        kind = str(properties.get("category") or "place")
        category = overture_category(kind)
        places.append({"id": "overture:" + source_id, "name": name, "names": [name],
                       "named": True, "category": category, "kind": kind,
                       "lon": round(lon, 6), "lat": round(lat, 6), "source": "Overture Maps",
                       "geometry": "point", "confidence": round(float(confidence), 3),
                       "upstream": [{"dataset": dataset, "license": license_name}
                                    for dataset, license_name in upstream]})
        existing.append((name_key, lon, lat))
        counts["added"] += 1
        for dataset, _license in upstream:
            counts["source:" + dataset] += 1
    return counts


def build(pbf: Path, boundary_path: Path, output: Path, boundary_output: Path,
          overture_path: Path | None = None) -> dict:
    feature, boundary = load_suez_boundary(boundary_path)
    places = deduplicate_osm(build_osm_places(pbf, boundary))
    osm_count = len(places)
    overture_counts = add_overture(places, overture_path, boundary) if overture_path else Counter()
    places.sort(key=lambda item: (item["name"].casefold(), item["id"]))
    payload = {"version": 2, "bbox_only": False, "boundary": "geoBoundaries EGY ADM1 EG-SUZ (OSM-derived, 2017)",
               "sources": ["OpenStreetMap"] + (["Overture Maps"] if overture_path else []),
               "stats": {"osm": osm_count, "overture": dict(overture_counts),
                         "categories": dict(Counter(item["category"] for item in places))},
               "places": places}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    boundary_output.write_text(json.dumps({"type": "Feature", "properties": {"name": "محافظة السويس",
                                     "source": "geoBoundaries EGY ADM1; OSM-derived; ODbL; represented 2017"},
                                     "geometry": feature["geometry"]}, ensure_ascii=False,
                                     separators=(",", ":")), encoding="utf-8")
    return payload["stats"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--osm", type=Path, required=True, help="Geofabrik Egypt OSM PBF")
    parser.add_argument("--boundary", type=Path, required=True, help="geoBoundaries EGY ADM1 GeoJSON")
    parser.add_argument("--overture", type=Path, help="Optional Overture Places bbox GeoJSON export")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--boundary-output", type=Path, default=DEFAULT_BOUNDARY_OUTPUT)
    args = parser.parse_args()
    print(json.dumps(build(args.osm, args.boundary, args.output, args.boundary_output,
                           args.overture), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
