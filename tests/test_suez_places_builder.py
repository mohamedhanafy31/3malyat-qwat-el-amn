"""Focused tests for the build-time offline place catalog rules."""
from __future__ import annotations

import json

from tools.build_suez_places import add_overture, classify, deduplicate_osm, names_from_tags, overture_category


def test_osm_names_prefer_arabic_and_keep_search_aliases():
    names = names_from_tags({"name": "Suez Hospital", "name:ar": "مستشفى السويس",
                             "name:en": "Suez Hospital", "alt_name": "المستشفى العام"})
    assert names == ["مستشفى السويس", "Suez Hospital", "المستشفى العام"]


def test_osm_classification_includes_more_than_shortbread_pois():
    assert classify({"office": "government"}, True) == ("إدارة", "government")
    assert classify({"amenity": "school"}, False) == ("تعليم", "school")
    assert classify({"amenity": "bench"}, False) is None
    assert classify({"landuse": "industrial"}, True) == ("منطقة", "industrial")
    assert classify({"building": "yes"}, False) is None


def test_same_name_node_and_area_are_not_two_places():
    point = {"id": "osm:n:1", "name": "متحف السويس", "named": True,
             "geometry": "node", "lon": 32.5, "lat": 29.5}
    building = {**point, "id": "osm:w:2", "geometry": "way", "lon": 32.5001}
    other_building = {**point, "id": "osm:w:3", "geometry": "way", "lon": 32.51}
    assert [item["id"] for item in deduplicate_osm([building, point, other_building])] == [
        "osm:n:1", "osm:w:3"]


def test_overture_categories_are_useful_for_filtering():
    assert overture_category("gas_station") == "خدمات"
    assert overture_category("grocery_store") == "تسوق"
    assert overture_category("dental_clinic") == "صحة"
    assert overture_category("hotel") == "معلم"


def test_overture_only_adds_inside_high_confidence_non_duplicates(tmp_path):
    __import__("pytest").importorskip("shapely")
    from shapely.geometry import box

    boundary = box(32.0, 29.0, 33.0, 30.0)
    base = [{"id": "osm:n:1", "name": "مدرسة السويس", "names": ["مدرسة السويس", "Suez School"],
             "named": True, "category": "تعليم", "kind": "school", "lon": 32.5, "lat": 29.5,
             "source": "OpenStreetMap", "geometry": "node"}]
    rows = [
        ("same", "Suez School", 32.5001, 29.5001, 0.99),
        ("good", "Suez Museum", 32.6, 29.6, 0.95),
        ("weak", "Unknown Hotel", 32.7, 29.7, 0.6),
        ("outside", "Outside", 34.0, 29.7, 0.99),
    ]
    geojson = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"id": key, "name": name,
          "category": "museum", "confidence": confidence,
          "sources_json": [{"dataset": "Microsoft", "license": "CDLA-Permissive-2.0"}]},
         "geometry": {"type": "Point", "coordinates": [lon, lat]}}
        for key, name, lon, lat, confidence in rows]}
    path = tmp_path / "overture.geojson"
    path.write_text(json.dumps(geojson), encoding="utf-8")
    counts = add_overture(base, path, boundary)
    assert counts["duplicate"] == 1
    assert counts["added"] == 1
    assert counts["low_confidence"] == 1
    assert len(base) == 2
    assert base[1]["id"] == "overture:good"
