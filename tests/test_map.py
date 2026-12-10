"""اختبارات صفحة خريطة السويس الأوفلاين ونقاط نهاية الشرائح والخطوط المحلية."""
from __future__ import annotations

import gzip
import json
import re
import sqlite3
from pathlib import Path

import pytest

from backend.routes import map as map_routes
from backend import store
from tools.crop_suez_mbtiles import SUEZ_BBOX, TILE_BBOX, lon_to_tile_x, lat_to_tile_y_xyz

ROOT = Path(__file__).resolve().parent.parent


def _xyz_for_point(lon: float, lat: float, zoom: int) -> tuple[int, int, int]:
    return zoom, lon_to_tile_x(lon, zoom), lat_to_tile_y_xyz(lat, zoom)


def test_map_page_renders_with_local_assets_and_notices(client):
    resp = client.get("/map")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'data-page="map"' in html
    assert "خريطة السويس" in html
    assert "vendor/maplibre/maplibre-gl.js" in html
    assert "vendor/maplibre/maplibre-gl.css" in html
    assert "vendor/maplibre/mapbox-gl-rtl-text.js" in html
    assert "css/map.css" in html
    assert "js/map.js" in html
    assert "OpenStreetMap" in html
    assert "Geofabrik" in html
    assert "ليست حدًا إداريًا رسميًا معتمدًا" in html
    assert "Google Maps" not in html


def test_sidebar_contains_discoverable_map_link(client):
    html = client.get("/").get_data(as_text=True)
    assert 'href="/map"' in html
    assert "خريطة السويس" in html


def test_map_routes_require_authentication(anon_client):
    assert anon_client.get("/map").status_code == 302
    assert anon_client.get("/api/map/info").status_code == 401
    assert anon_client.get("/api/map/tiles/9/302/211.pbf").status_code == 401


def test_map_info_reports_suez_bbox_and_availability(client):
    resp = client.get("/api/map/info")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["available"] is True
    assert data["minzoom"] == 0
    assert data["maxzoom"] == 14
    assert data["bbox"] == list(SUEZ_BBOX)
    assert "OpenStreetMap" in data["attribution"]
    assert "لا يمثّل حدًا إداريًا رسميًا" in data["boundary_note"]


@pytest.mark.parametrize(
    "zoom,lon,lat",
    [
        (9, 32.343133, 29.608620),    # Suez center
        (10, SUEZ_BBOX[0], SUEZ_BBOX[1]),  # SW corner
        (10, SUEZ_BBOX[2], SUEZ_BBOX[3]),  # NE corner
        (14, 32.5498, 29.9668),       # Suez city urban area
    ],
)
def test_suez_bbox_tiles_serve_gzip_vector_pbf(client, zoom, lon, lat):
    z, x, y = _xyz_for_point(lon, lat, zoom)
    resp = client.get(f"/api/map/tiles/{z}/{x}/{y}.pbf")
    assert resp.status_code == 200
    assert resp.mimetype == "application/vnd.mapbox-vector-tile"
    assert resp.headers.get("Content-Encoding") == "gzip"
    assert resp.headers.get("Cache-Control")
    raw = gzip.decompress(resp.data)
    assert len(raw) > 0


@pytest.mark.parametrize("lat", [28.80, 30.40])
def test_mobile_viewport_margin_has_local_tiles(client, lat):
    """Tall viewports must not expose blank strips just outside the Suez fit box."""
    z, x, y = _xyz_for_point(32.34, lat, 8)
    assert client.get(f"/api/map/tiles/{z}/{x}/{y}.pbf").status_code == 200


def test_tile_outside_suez_bbox_returns_204(client):
    resp = client.get("/api/map/tiles/10/0/0.pbf")
    assert resp.status_code == 204
    assert resp.data == b""


@pytest.mark.parametrize(
    "path",
    [
        "/api/map/tiles/15/0/0.pbf",
        "/api/map/tiles/9/9999/0.pbf",
        "/api/map/tiles/9/0/9999.pbf",
    ],
)
def test_invalid_tile_coordinates_return_400(client, path):
    resp = client.get(path)
    assert resp.status_code == 400


def test_missing_mbtiles_returns_503_and_unavailable_info(client, monkeypatch, tmp_path):
    missing = tmp_path / "missing.mbtiles"
    monkeypatch.setattr(map_routes, "MBTILES_PATH", missing)

    info = client.get("/api/map/info")
    assert info.status_code == 200
    assert info.get_json()["available"] is False

    tile = client.get("/api/map/tiles/9/302/211.pbf")
    assert tile.status_code == 503
    assert "غير متاح" in tile.get_json()["error"]


def test_local_glyphs_serve_arabic_and_fallback_stacks(client):
    ar = client.get("/api/map/glyphs/Noto%20Sans%20Regular/1536-1791.pbf")
    assert ar.status_code == 200
    assert ar.mimetype == "application/x-protobuf"
    assert len(ar.data) > 1000

    stack = client.get("/api/map/glyphs/Noto%20Sans%20Regular,Noto%20Sans%20Medium/0-255.pbf")
    assert stack.status_code == 200
    assert stack.mimetype == "application/x-protobuf"
    assert len(stack.data) > 1000

    unbundled = client.get("/api/map/glyphs/Noto%20Sans%20Regular/512-767.pbf")
    assert unbundled.status_code == 200
    assert unbundled.mimetype == "application/x-protobuf"
    assert unbundled.data == b""

    assert client.get("/api/map/glyphs/UnknownFont/0-255.pbf").status_code == 404
    assert client.get("/api/map/glyphs/Noto%20Sans%20Regular/bad.pbf").status_code == 400


def test_no_external_runtime_urls_in_map_assets(client):
    html = client.get("/map").get_data(as_text=True)
    map_js = (ROOT / "static" / "js" / "map.js").read_text(encoding="utf-8")
    map_css = (ROOT / "static" / "css" / "map.css").read_text(encoding="utf-8")

    # No external URLs in HTML/JS/CSS (ignore XML namespace strings if any).
    for label, text in [("html", html), ("map.js", map_js), ("map.css", map_css)]:
        urls = re.findall(r"https?://[^\s'\"`<>)]+", text)
        non_xml = [u for u in urls if not u.startswith("http://www.w3.org/")]
        assert not non_xml, f"External runtime URL found in {label}: {non_xml}"


def test_bundled_mbtiles_integrity_and_metadata():
    db = ROOT / "static" / "map" / "suez-shortbread-1.0.mbtiles"
    assert db.is_file()
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        assert integrity == "ok"
        count = conn.execute("SELECT COUNT(*) FROM tiles").fetchone()[0]
        assert count == 7870
        meta = dict(conn.execute("SELECT name, value FROM metadata").fetchall())
        assert meta["bounds"] == ",".join(str(value) for value in TILE_BBOX)
        assert meta["minzoom"] == "0"
        assert meta["maxzoom"] == "14"
        assert "OpenStreetMap" in meta["author"]
    finally:
        conn.close()


def test_theme_switch_updates_paint_in_place_without_set_style():
    """تبديل الوضعين الفاتح والداكن يحدث ألوان الطبقات موضعيًا دون setStyle."""
    map_js = (ROOT / "static" / "js" / "map.js").read_text(encoding="utf-8")
    assert "function applyThemePaint(" in map_js
    assert "setPaintProperty(" in map_js
    assert "triggerRepaint()" in map_js
    assert "setStyle(" not in map_js


def test_map_place_controls_and_offline_index_are_bundled(client):
    html = client.get("/map").get_data(as_text=True)
    for control in ("mapFullscreenBtn", "mapPlacesBtn", "mapSearchInput",
                    "mapSavedList", "mapLocationForm", "mapAddPointBtn",
                    "mapCategoryFilter", "mapMoreResultsBtn"):
        assert control in html
    assert "suez-places.json" in html
    assert "suez-boundary.geojson" in html
    payload = json.loads((ROOT / "static/map/suez-places.json").read_text(encoding="utf-8"))
    assert payload["version"] == 2
    assert payload["bbox_only"] is False
    assert len(payload["places"]) > 372
    assert payload["stats"]["osm"] > 300
    assert len({place["id"] for place in payload["places"]}) == len(payload["places"])
    for place in payload["places"]:
        assert place["name"] and place["category"] and place["source"]
        assert place["named"] == bool(place["names"])
        assert SUEZ_BBOX[0] <= place["lon"] <= SUEZ_BBOX[2]
        assert SUEZ_BBOX[1] <= place["lat"] <= SUEZ_BBOX[3]
    boundary = json.loads((ROOT / "static/map/suez-boundary.geojson").read_text(encoding="utf-8"))
    assert boundary["type"] == "Feature"
    assert boundary["properties"]["name"] == "محافظة السويس"
    assert boundary["geometry"]["type"] in ("Polygon", "MultiPolygon")


def test_map_places_render_from_independent_clustered_source():
    map_js = (ROOT / "static/js/map.js").read_text(encoding="utf-8")
    assert 'cluster: true, clusterMaxZoom: 12' in map_js
    assert 'id: "place-points"' in map_js
    assert 'id: "place-clusters"' in map_js
    assert 'className = "map-selected-pin"' in map_js
    assert '"source-layer": "pois"' not in map_js


def test_initial_security_forces_location_has_address_but_no_invented_pin(client):
    response = client.get("/api/map/locations")
    assert response.status_code == 200
    locations = response.get_json()["locations"]
    assert len(locations) == 1
    assert locations[0]["name"] == "إدارة قوات الأمن"
    assert "شارع ناصر" in locations[0]["address"]
    assert locations[0]["lat"] is None and locations[0]["lon"] is None
    assert locations[0]["verification"] == "address_only"
    assert "map_locations" not in store.assemble()  # القراءة لا تكتب بيانات تشغيلية


def test_saved_location_crud_persists_and_records_changes(client):
    listed = client.get("/api/map/locations").get_json()
    revision = listed["revision"]
    point = {"name": "مكان تجريبي", "address": "السويس", "category": "معلم",
             "lat": 29.9668, "lon": 32.5498, "revision": revision}
    created = client.post("/api/map/locations", json=point)
    assert created.status_code == 201
    location_id = created.get_json()["location"]["id"]
    assert location_id.startswith("MAP-")
    assert client.post("/api/map/locations", json=point).status_code == 409
    assert any(row["id"] == location_id for row in store.assemble()["map_locations"])

    revision = client.get("/api/map/locations").get_json()["revision"]
    edited = client.patch(f"/api/map/locations/{location_id}",
                          json={"name": "مكان معدل", "revision": revision})
    assert edited.status_code == 200
    assert edited.get_json()["location"]["name"] == "مكان معدل"
    assert edited.get_json()["location"]["lat"] == point["lat"]

    revision = client.get("/api/map/locations").get_json()["revision"]
    deleted = client.delete(f"/api/map/locations/{location_id}", json={"revision": revision})
    assert deleted.status_code == 200
    assert [row["id"] for row in client.get("/api/map/locations").get_json()["locations"]] == [
        "suez-security-forces-nasser"]
    actions = [row["action"] for row in store.assemble()["change_log"]
               if row.get("entity") == "map_location"]
    assert actions[-3:] == ["create", "update", "delete"]


def test_initial_location_can_be_pinned_then_deleted_without_reseeding(client):
    url = "/api/map/locations/suez-security-forces-nasser"
    response = client.patch(url, json={"lat": 29.9668, "lon": 32.5498})
    assert response.status_code == 200
    assert response.get_json()["location"]["verification"] == "user_set"
    assert client.delete(url).status_code == 200
    assert client.get("/api/map/locations").get_json()["locations"] == []


@pytest.mark.parametrize("payload", [
    {"name": "", "lat": 29.96, "lon": 32.55},
    {"name": "x" * 121, "lat": 29.96, "lon": 32.55},
    {"name": "اختبار"},
    {"name": "اختبار", "lat": True, "lon": 32.55},
    {"name": "اختبار", "lat": 29.96, "lon": 0},
    {"name": "اختبار", "lat": 29.96, "lon": 32.55, "category": "غير معروف"},
])
def test_location_validation_rejects_bad_payload(client, payload):
    assert client.post("/api/map/locations", json=payload).status_code == 400


def test_saved_locations_require_authentication(anon_client):
    assert anon_client.get("/api/map/locations").status_code == 401
    assert anon_client.post("/api/map/locations", json={"name": "x"}).status_code == 401
