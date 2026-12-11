"""Vector MBTiles serving and terrain tile static mount."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from asuncion_mesh import config

logger = logging.getLogger(__name__)

router = APIRouter()

GZIP_MAGIC = b"\x1f\x8b"
VECTOR_MIME = "application/vnd.mapbox-vector-tile"

SET_KEYS = {"buildings", "context"}


def _mbtiles_for(set_key: str) -> Path:
    return Path(config.BUILDINGS_MBTILES) if set_key == "buildings" else Path(config.CONTEXT_MBTILES)


def _read_tile(mbtiles: Path, z: int, x: int, y: int) -> bytes | None:
    if not mbtiles.exists():
        return None
    try:
        con = sqlite3.connect(f"file:{mbtiles}?mode=ro", uri=True)
        try:
            row = con.execute(
                "SELECT tile_data FROM tiles WHERE zoom_level = ? AND tile_column = ? "
                "AND tile_row = ?",
                (z, x, y),
            ).fetchone()
        finally:
            con.close()
        return row[0] if row else None
    except sqlite3.Error as exc:
        logger.debug("mbtiles read failed for %s: %s", mbtiles, exc)
        return None


@router.get("/tiles/vector/{set_key}/{z}/{x}/{y}.pbf")
def get_vector_tile(set_key: str, z: int, x: int, y: int) -> Response:
    if set_key not in SET_KEYS:
        raise HTTPException(status_code=404, detail="unknown tile set")
    # MapLibre requests XYZ (y from top); MBTiles v3 stores TMS (y from bottom)
    tms_y = (2**z - 1) - y
    blob = _read_tile(_mbtiles_for(set_key), z, x, tms_y)
    if blob is None:
        raise HTTPException(status_code=404, detail="tile not found")
    headers = {}
    if blob[:2] == GZIP_MAGIC:
        headers["Content-Encoding"] = "gzip"
    return Response(content=blob, media_type=VECTOR_MIME, headers=headers)


@router.get("/tiles/terrain/{z}/{x}/{y}.png")
def get_terrain_tile(z: int, x: int, y: int) -> Response:
    tile = Path(config.TERRAIN_TILES_DIR) / str(z) / str(x) / f"{y}.png"
    if not tile.exists():
        raise HTTPException(status_code=404, detail="tile not found")
    return FileResponse(tile, media_type="image/png")
