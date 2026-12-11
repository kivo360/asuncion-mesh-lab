"""Terrarium-encoded terrain tile generation from a float DEM (EPSG:4326).

Reads config.TERRAIN_TIF into memory (city bbox is small at 30 m; larger
rasters would need windowed processing — an 8 GB RAM ceiling guards that).
For each XYZ zoom in the configured range, renders 256x256 terrarium PNGs
(R = floor(v/256), G = v % 256, B = frac(v) * 256 with v = elev + 32768),
bilinear-sampling the DEM in lon/lat space. Tiles fully outside the DEM
(nodata) are skipped. Deterministic.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import rasterio

from asuncion_mesh import config
from asuncion_mesh.tiles.png_encoder import write_rgb_png

TILE_SIZE = 256

TERRARIUM_OFFSET = 32768.0


def parse_zoom_range(spec: str) -> tuple[int, int]:
    lo, hi = spec.split("-")
    z_lo, z_hi = int(lo), int(hi)
    if not (0 <= z_lo <= z_hi <= 22):
        raise ValueError(f"invalid zoom range {spec}")
    return z_lo, z_hi


def lonlat_to_tile_xy(lon: float, lat: float, zoom: int) -> tuple[int, int]:
    """Web-mercator tile index (x, y) at zoom for a lon/lat point."""
    n = 2**zoom
    x = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return int(x), int(y)


def tile_bounds(tx: int, ty: int, zoom: int) -> tuple[float, float, float, float]:
    """(lon_min, lat_min, lon_max, lat_max) of an XYZ tile."""
    n = 2**zoom
    lon_min = tx / n * 360.0 - 180.0
    lon_max = (tx + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * ty / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1.0 - 2.0 * (ty + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max


def bilinear_sample(
    dem: np.ndarray, transform: rasterio.Affine, lons: np.ndarray, lats: np.ndarray
) -> np.ndarray:
    """Bilinear sample of a north-up DEM at lon/lat arrays; outside → NaN.

    Fractional pixel coordinates come from the inverse affine, not
    rasterio.transform.rowcol (which floors to integers by default).
    GDAL pixel values live at cell centers: shift corner coords by -0.5
    before interpolating.
    """
    inv = ~transform
    a, b, c, d, e, f = inv.a, inv.b, inv.c, inv.d, inv.e, inv.f
    cols = a * lons + b * lats + c - 0.5
    rows = d * lons + e * lats + f - 0.5
    height, width = dem.shape
    inside = (
        (cols >= 0) & (cols <= width - 1) & (rows >= 0) & (rows <= height - 1)
    )
    cols_safe = np.clip(cols, 0, width - 1)
    rows_safe = np.clip(rows, 0, height - 1)
    x0 = np.floor(cols_safe).astype(np.int64)
    y0 = np.floor(rows_safe).astype(np.int64)
    x1 = np.clip(x0 + 1, 0, width - 1)
    y1 = np.clip(y0 + 1, 0, height - 1)
    fx = cols_safe - x0
    fy = rows_safe - y0
    top = dem[y0, x0] * (1 - fx) + dem[y0, x1] * fx
    bottom = dem[y1, x0] * (1 - fx) + dem[y1, x1] * fx
    values = top * (1 - fy) + bottom * fy
    return np.where(inside, values, np.nan)


def encode_terrarium(elev_m: np.ndarray) -> np.ndarray:
    """elev meters (H, W) → terrarium RGB uint8 (H, W, 3). NaN → 0."""
    v = np.nan_to_num(elev_m, nan=0.0) + TERRARIUM_OFFSET
    r = np.floor(v / 256.0)
    g = np.floor(v % 256.0)
    b = np.floor((v - np.floor(v)) * 256.0)
    rgb = np.stack([r, g, b], axis=-1)
    return np.clip(rgb, 0, 255).astype(np.uint8)


def render_tile(
    dem: np.ndarray, transform: rasterio.Affine, tx: int, ty: int, zoom: int
) -> np.ndarray | None:
    """Render one 256x256 terrarium tile; None if fully outside the DEM."""
    lon_min, lat_min, lon_max, lat_max = tile_bounds(tx, ty, zoom)
    # pixel-center sampling: offsets (i+0.5)/N across the tile, row 0 = north
    offsets = (np.arange(TILE_SIZE) + 0.5) / TILE_SIZE
    lats = lat_max + offsets * (lat_min - lat_max)
    lons = lon_min + offsets * (lon_max - lon_min)
    lon_grid, lat_grid = np.meshgrid(lons, lats)
    elev = bilinear_sample(dem, transform, lon_grid, lat_grid)
    if np.all(np.isnan(elev)):
        return None
    return encode_terrarium(elev)


def generate_tiles(dem_path: Path, zoom_lo: int, zoom_hi: int, bbox: tuple[float, float, float, float], out_dir: Path) -> dict:
    """Generate terrarium tiles for the bbox; return per-zoom stats."""
    with rasterio.open(dem_path) as src:
        itemsize = np.dtype(src.dtypes[0]).itemsize
        if src.width * src.height * src.count * itemsize > 8 * 1024**3:
            raise MemoryError("DEM too large to read whole; windowed processing required")
        dem = src.read(1).astype(np.float64)
        if src.nodata is not None:
            dem[dem == src.nodata] = np.nan
        dem[~np.isfinite(dem)] = np.nan
        transform = src.transform
    stats: dict[int, dict] = {}
    total_bytes = 0
    for zoom in range(zoom_lo, zoom_hi + 1):
        x_min, y_max = lonlat_to_tile_xy(bbox[0], bbox[1], zoom)
        x_max, y_min = lonlat_to_tile_xy(bbox[2], bbox[3], zoom)
        written = 0
        tile_bytes = 0
        zoom_dir = out_dir / str(zoom)
        for tx in range(x_min, x_max + 1):
            for ty in range(y_min, y_max + 1):
                pixels = render_tile(dem, transform, tx, ty, zoom)
                if pixels is None:
                    continue
                tile_path = zoom_dir / str(tx) / f"{ty}.png"
                tile_path.parent.mkdir(parents=True, exist_ok=True)
                write_rgb_png(tile_path, pixels)
                written += 1
                tile_bytes += tile_path.stat().st_size
        stats[zoom] = {"tiles": written, "bytes": tile_bytes}
        total_bytes += tile_bytes
        print(f"zoom {zoom}: {written} tiles, {tile_bytes} bytes")
    print(f"total: {sum(s['tiles'] for s in stats.values())} tiles, {total_bytes} bytes")
    return {z: stats[z] for z in stats}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="asuncion_mesh.tiles.terrain_tiles", description=__doc__
    )
    parser.add_argument("--zooms", default=f"{config.TERRAIN_ZOOM_RANGE[0]}-{config.TERRAIN_ZOOM_RANGE[1]}")
    parser.add_argument("--dem", type=Path, default=config.TERRAIN_TIF)
    parser.add_argument(
        "--bbox", type=float, nargs=4, default=list(config.AOI_BBOX),
        metavar=("LON_MIN", "LAT_MIN", "LON_MAX", "LAT_MAX"),
    )
    parser.add_argument("--out", type=Path, default=config.TERRAIN_TILES_DIR)
    args = parser.parse_args(argv)
    z_lo, z_hi = parse_zoom_range(args.zooms)
    if not args.dem.exists():
        print(f"missing DEM {args.dem}", file=sys.stderr)
        return 2
    generate_tiles(args.dem, z_lo, z_hi, tuple(args.bbox), args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
