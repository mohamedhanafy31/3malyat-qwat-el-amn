"""اختبارات صفحة خريطة السويس الأوفلاين ونقاط نهاية الشرائح والخطوط المحلية."""
from __future__ import annotations

import gzip
import re
import sqlite3
from pathlib import Path

import pytest

from backend.routes import map as map_routes
from tools.crop_suez_mbtiles import SUEZ_BBOX, lon_to_tile_x, lat_to_tile_y_xyz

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
    assert "لا يمثّل حدًا إداريًا رسميًا" in html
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
        assert count == 3806
        meta = dict(conn.execute("SELECT name, value FROM metadata").fetchall())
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
