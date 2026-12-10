#!/usr/bin/env python3
"""Crop an Egypt Shortbread MBTiles archive to the Suez Governorate viewport.

Reproducible offline data preparation script. Standard library only.

Usage:
    python3 tools/crop_suez_mbtiles.py \
        --source /tmp/egypt-shortbread-1.0.mbtiles \
        --output static/map/suez-shortbread-1.0.mbtiles \
        --overwrite
"""
from __future__ import annotations

import argparse
import math
import sqlite3
from pathlib import Path

# Shared encompassing Suez viewport bbox [min_lon, min_lat, max_lon, max_lat].
# Note: This bounding box is a viewport/crop rectangle for offline exploration
# only; it is NOT an authoritative administrative boundary.
SUEZ_BBOX = (31.832933259, 28.946099521, 32.853332288, 30.271140259)
# Include the nearby context visible on tall/mobile viewports after fitBounds.
# This is tile coverage only; the governorate viewport remains SUEZ_BBOX.
TILE_BBOX = (31.55, 28.70, 33.15, 30.50)
SUEZ_CENTER = (32.343133, 29.608620, 9)
DEFAULT_MIN_ZOOM = 0
DEFAULT_MAX_ZOOM = 14


def lon_to_tile_x(lon: float, zoom: int) -> int:
    n = 1 << zoom
    return max(0, min(n - 1, int(math.floor((lon + 180.0) / 360.0 * n))))


def lat_to_tile_y_xyz(lat: float, zoom: int) -> int:
    lat_clamped = max(-85.05112878, min(85.05112878, lat))
    rad = math.radians(lat_clamped)
    n = 1 << zoom
    y = int(math.floor((1.0 - math.asinh(math.tan(rad)) / math.pi) / 2.0 * n))
    return max(0, min(n - 1, y))


def zoom_tms_range(bbox: tuple[float, float, float, float], zoom: int) -> tuple[int, int, int, int]:
    """Return (x_min, x_max, tms_y_min, tms_y_max) for a lon/lat bbox at zoom."""
    min_lon, min_lat, max_lon, max_lat = bbox
    x_min = lon_to_tile_x(min_lon, zoom)
    x_max = lon_to_tile_x(max_lon, zoom)
    y_xyz_top = lat_to_tile_y_xyz(max_lat, zoom)
    y_xyz_bottom = lat_to_tile_y_xyz(min_lat, zoom)
    n_minus_1 = (1 << zoom) - 1
    tms_y_min = n_minus_1 - y_xyz_bottom
    tms_y_max = n_minus_1 - y_xyz_top
    return x_min, x_max, tms_y_min, tms_y_max


def crop_mbtiles(
    source: Path,
    output: Path,
    bbox: tuple[float, float, float, float] = TILE_BBOX,
    min_zoom: int = DEFAULT_MIN_ZOOM,
    max_zoom: int = DEFAULT_MAX_ZOOM,
    overwrite: bool = False,
) -> dict:
    if not source.is_file():
        raise FileNotFoundError(f"Source MBTiles not found: {source}")
    if output.exists():
        if not overwrite:
            raise FileExistsError(f"Output already exists (use --overwrite): {output}")
        output.unlink()
    output.parent.mkdir(parents=True, exist_ok=True)

    src_conn = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst_conn = sqlite3.connect(str(output))
    try:
        src_cur = src_conn.cursor()
        dst_cur = dst_conn.cursor()

        dst_cur.execute("CREATE TABLE metadata (name text, value text)")
        dst_cur.execute(
            "CREATE TABLE tiles ("
            "zoom_level integer, tile_column integer, tile_row integer, tile_data blob)"
        )

        # Copy metadata, updating bounds/center/zooms to match the Suez crop.
        meta = dict(src_cur.execute("SELECT name, value FROM metadata").fetchall())
        meta["bounds"] = f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}"
        meta["center"] = f"{SUEZ_CENTER[0]},{SUEZ_CENTER[1]},{SUEZ_CENTER[2]}"
        meta["minzoom"] = str(min_zoom)
        meta["maxzoom"] = str(max_zoom)
        meta["description"] = (
            "Suez Governorate viewport crop of Geofabrik Egypt Shortbread v1 "
            "(not an authoritative administrative boundary)"
        )
        dst_cur.executemany(
            "INSERT INTO metadata (name, value) VALUES (?, ?)",
            list(meta.items()),
        )

        total_tiles = 0
        for z in range(min_zoom, max_zoom + 1):
            x0, x1, y0, y1 = zoom_tms_range(bbox, z)
            rows = src_cur.execute(
                "SELECT zoom_level, tile_column, tile_row, tile_data "
                "FROM tiles "
                "WHERE zoom_level = ? AND tile_column BETWEEN ? AND ? AND tile_row BETWEEN ? AND ?",
                (z, x0, x1, y0, y1),
            ).fetchall()
            if rows:
                dst_cur.executemany(
                    "INSERT INTO tiles (zoom_level, tile_column, tile_row, tile_data) "
                    "VALUES (?, ?, ?, ?)",
                    rows,
                )
                total_tiles += len(rows)

        dst_cur.execute(
            "CREATE UNIQUE INDEX tile_index ON tiles (zoom_level, tile_column, tile_row)"
        )
        dst_conn.commit()
        dst_cur.execute("VACUUM")
        integrity = dst_cur.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        src_conn.close()
        dst_conn.close()

    return {
        "source": str(source),
        "output": str(output),
        "tiles": total_tiles,
        "bytes": output.stat().st_size,
        "integrity": integrity,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Crop Egypt Shortbread MBTiles to Suez viewport")
    parser.add_argument("--source", type=Path, default=Path("/tmp/egypt-shortbread-1.0.mbtiles"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("static/map/suez-shortbread-1.0.mbtiles"),
    )
    parser.add_argument("--min-zoom", type=int, default=DEFAULT_MIN_ZOOM)
    parser.add_argument("--max-zoom", type=int, default=DEFAULT_MAX_ZOOM)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()

    result = crop_mbtiles(
        source=args.source,
        output=args.output,
        min_zoom=args.min_zoom,
        max_zoom=args.max_zoom,
        overwrite=args.overwrite,
    )
    print(
        f"Cropped {result['tiles']} tiles -> {result['output']} "
        f"({result['bytes'] / (1024 * 1024):.2f} MiB, integrity={result['integrity']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
