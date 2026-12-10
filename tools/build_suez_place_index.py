"""Build a small offline place search index from the bundled Shortbread MBTiles.

Build-only dependency: ``pip install mapbox-vector-tile==2.2.0``.
The generated JSON is checked in; the application needs no Python tile decoder.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import sqlite3
from pathlib import Path

try:
    from tools.crop_suez_mbtiles import SUEZ_BBOX
except ModuleNotFoundError:  # direct `python tools/build_suez_place_index.py`
    from crop_suez_mbtiles import SUEZ_BBOX

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "static" / "map" / "suez-shortbread-1.0.mbtiles"
OUTPUT = ROOT / "static" / "map" / "suez-places.json"
LAYERS = {"pois": "معلم", "public_transport": "مواصلات", "place_labels": "منطقة"}


def tile_point(z: int, x: int, tms_y: int, local_x: int, local_y: int, extent: int):
    """MapLibre XYZ coordinates from decoded top-left-origin tile coordinates."""
    scale = 1 << z
    xyz_y = scale - 1 - tms_y
    lon = ((x + local_x / extent) / scale) * 360 - 180
    mercator_y = math.pi * (1 - 2 * (xyz_y + local_y / extent) / scale)
    lat = math.degrees(math.atan(math.sinh(mercator_y)))
    return round(lon, 6), round(lat, 6)


def build(source: Path):
    try:
        import mapbox_vector_tile
    except ImportError as exc:
        raise SystemExit("Build-only dependency missing: pip install mapbox-vector-tile==2.2.0") from exc

    found = {}
    conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    try:
        for z, x, tms_y, blob in conn.execute(
            "SELECT zoom_level, tile_column, tile_row, tile_data FROM tiles WHERE zoom_level = 14"
        ):
            decoded = mapbox_vector_tile.decode(gzip.decompress(blob),
                                                default_options={"y_coord_down": True})
            for layer, category in LAYERS.items():
                info = decoded.get(layer)
                if not info:
                    continue
                extent = info.get("extent", 4096)
                for feature in info["features"]:
                    geometry = feature.get("geometry") or {}
                    if geometry.get("type") != "Point":
                        continue
                    props = feature.get("properties") or {}
                    name = str(props.get("name") or props.get("name_en") or "").strip()
                    if not name or len(name) > 120:
                        continue
                    lon, lat = tile_point(z, x, tms_y, *geometry["coordinates"], extent)
                    if not (SUEZ_BBOX[0] <= lon <= SUEZ_BBOX[2]
                            and SUEZ_BBOX[1] <= lat <= SUEZ_BBOX[3]):
                        continue
                    # اسم وموقع متقاربان بسبب تكرار ميزة على حافة البلاطات.
                    key = (layer, name.casefold(), round(lon, 4), round(lat, 4))
                    found[key] = {"name": name, "category": category, "lon": lon, "lat": lat}
    finally:
        conn.close()
    return sorted(found.values(), key=lambda item: (item["name"].casefold(), item["lat"], item["lon"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    places = build(args.source)
    args.output.write_text(json.dumps({"source": "OpenStreetMap / Geofabrik Shortbread v1",
                                       "bbox_only": True, "places": places},
                                      ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Wrote {len(places)} searchable places to {args.output}")


if __name__ == "__main__":
    main()
