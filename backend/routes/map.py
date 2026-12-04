"""خريطة محافظة السويس الأوفلاين — تقديم شرائح المتجهات (MBTiles) وملفات الخطوط محليًا."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from flask import Blueprint, Response, jsonify

bp = Blueprint("map_api", __name__)

ROOT = Path(__file__).resolve().parents[2]
MBTILES_PATH = ROOT / "static" / "map" / "suez-shortbread-1.0.mbtiles"
GLYPHS_DIR = ROOT / "static" / "map" / "glyphs"

MIN_ZOOM = 0
MAX_ZOOM = 14
SUEZ_BBOX = [31.832933259, 28.946099521, 32.853332288, 30.271140259]
SUEZ_CENTER = [32.343133, 29.608620]

_RANGE_RE = re.compile(r"^\d+-\d+$")
_ALLOWED_FONTS = frozenset({"Noto Sans Regular", "Noto Sans Medium"})


@bp.get("/api/map/info")
def map_info():
    """معلومات حزمة الخريطة المحلية ونطاق العرض (ليس حدًا إداريًا رسميًا)."""
    return jsonify({
        "available": MBTILES_PATH.is_file(),
        "minzoom": MIN_ZOOM,
        "maxzoom": MAX_ZOOM,
        "bbox": SUEZ_BBOX,
        "center": SUEZ_CENTER,
        "schema": "shortbread-1.0",
        "attribution": "© مساهمو OpenStreetMap (ODbL) — Geofabrik Shortbread",
        "boundary_note": (
            "نطاق العرض المستطيل المحيط بمحافظة السويس للتصفح والاستكشاف فقط، "
            "ولا يمثّل حدًا إداريًا رسميًا معتمدًا."
        ),
    })


@bp.get("/api/map/tiles/<z>/<x>/<y>.pbf")
def vector_tile(z: str, x: str, y: str):
    """تقديم شريحة متجهة PBF من ملف MBTiles المحلي (XYZ -> TMS)."""
    try:
        zi, xi, yi = int(z), int(x), int(y)
    except ValueError:
        return jsonify({"error": "إحداثيات الشريحة غير صالحة."}), 400
    if zi < MIN_ZOOM or zi > MAX_ZOOM:
        return jsonify({"error": "مستوى التكبير خارج النطاق المدعوم (0–14)."}), 400
    grid = 1 << zi
    if xi < 0 or xi >= grid or yi < 0 or yi >= grid:
        return jsonify({"error": "إحداثيات الشريحة خارج نطاق الشبكة."}), 400
    if not MBTILES_PATH.is_file():
        return jsonify({"error": "ملف بيانات الخريطة المحلية غير متاح."}), 503

    tms_y = grid - 1 - yi
    conn = None
    try:
        conn = sqlite3.connect(f"file:{MBTILES_PATH}?mode=ro", uri=True)
        row = conn.execute(
            "SELECT tile_data FROM tiles "
            "WHERE zoom_level = ? AND tile_column = ? AND tile_row = ?",
            (zi, xi, tms_y),
        ).fetchone()
    except sqlite3.Error:
        return jsonify({"error": "تعذّر قراءة قاعدة بيانات الخريطة المحلية."}), 503
    finally:
        if conn is not None:
            conn.close()

    if row is None or not row[0]:
        resp = Response(b"", status=204)
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    tile_bytes = bytes(row[0])
    resp = Response(tile_bytes, status=200, mimetype="application/vnd.mapbox-vector-tile")
    if tile_bytes[:2] == b"\x1f\x8b":
        resp.headers["Content-Encoding"] = "gzip"
    resp.headers["Cache-Control"] = "public, max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.get("/api/map/glyphs/<path:fontstack>/<range_spec>.pbf")
def font_glyphs(fontstack: str, range_spec: str):
    """تقديم ملفات الخطوط (SDF PBF) محليًا لخريطة MapLibre بدون اتصال."""
    if not _RANGE_RE.fullmatch(range_spec):
        return jsonify({"error": "نطاق المحارف غير صالح."}), 400

    candidates = [part.strip() for part in fontstack.split(",") if part.strip()]
    chosen_dir = None
    for name in candidates:
        if name in _ALLOWED_FONTS:
            candidate_dir = GLYPHS_DIR / name
            if candidate_dir.is_dir():
                chosen_dir = candidate_dir
                break

    if chosen_dir is None:
        return jsonify({"error": "الخط المطلوب غير متاح محليًا."}), 404

    pbf_path = (chosen_dir / f"{range_spec}.pbf").resolve()
    if pbf_path.parent != chosen_dir.resolve():
        return jsonify({"error": "مسار غير صالح."}), 400

    if pbf_path.is_file():
        data = pbf_path.read_bytes()
        resp = Response(data, status=200, mimetype="application/x-protobuf")
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    # نطاق محارف غير مضمّن محليًا: نرجع رسالة فارغة صالحة حتى لا تتعطل التسميات.
    resp = Response(b"", status=200, mimetype="application/x-protobuf")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp
