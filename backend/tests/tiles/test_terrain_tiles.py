"""Terrain tile generation tests on a synthetic 64x64 DEM with known gradient."""

from __future__ import annotations

import numpy as np
import rasterio
from rasterio.transform import from_bounds

from asuncion_mesh.tiles.terrain_tiles import (
    bilinear_sample,
    generate_tiles,
    lonlat_to_tile_xy,
    tile_bounds,
)

# Synthetic DEM: 64x64 over a tight box near Asunción, elev = 100 + 0.5*x(col)
DEM_BOUNDS = (-57.65, -25.30, -57.63, -25.28)  # lon_min, lat_min, lon_max, lat_max


def make_dem(tmp_path) -> object:
    """Write a 64x64 float32 DEM tif, elev = 100 + 0.5*col; return its path."""
    cols, rows = 64, 64
    elev = (100.0 + 0.5 * np.arange(cols)[None, :]) * np.ones((rows, 1))
    path = tmp_path / "dem.tif"
    transform = from_bounds(*DEM_BOUNDS, width=cols, height=rows)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=rows,
        width=cols,
        count=1,
        dtype="float32",
        crs="EPSG:4326",
        transform=transform,
    ) as dst:
        dst.write(elev.astype(np.float32), 1)
    return path


def test_tile_math_roundtrip():
    lon, lat = -57.635, -25.284
    tx, ty = lonlat_to_tile_xy(lon, lat, 12)
    lon_min, lat_min, lon_max, lat_max = tile_bounds(tx, ty, 12)
    assert lon_min <= lon < lon_max
    assert lat_min <= lat < lat_max
    # zoom 12 tile containing Asunción center (known value)
    assert (tx, ty) == (1392, 2345)


def test_bilinear_interpolates_between_columns(tmp_path):
    path = make_dem(tmp_path)
    with rasterio.open(path) as src:
        dem = src.read(1).astype(np.float64)
        transform = src.transform
    mid_lon = (DEM_BOUNDS[0] + DEM_BOUNDS[2]) / 2.0
    vals = bilinear_sample(dem, transform, np.array([mid_lon]), np.array([-25.29]))
    # gradient elev = 100 + 0.5*x over 0.02 deg → midpoint ≈ 100 + 0.5*31.5
    assert abs(vals[0] - 115.75) < 0.1


def test_outside_dem_is_nan(tmp_path):
    path = make_dem(tmp_path)
    with rasterio.open(path) as src:
        dem = src.read(1).astype(np.float64)
        transform = src.transform
    vals = bilinear_sample(
        dem, transform, np.array([0.0]), np.array([-25.29])
    )
    assert np.isnan(vals[0])


def test_render_tile_center_matches_gradient(tmp_path):
    path = make_dem(tmp_path)
    zoom = 15  # tile ~0.011° wide: fully inside the DEM, no NaN center
    tx, ty = lonlat_to_tile_xy(-57.64, -25.29, zoom)
    out_dir = tmp_path / "terrain"
    stats = generate_tiles(path, zoom, zoom, DEM_BOUNDS, out_dir)
    tile_path = out_dir / str(zoom) / str(tx) / f"{ty}.png"
    assert tile_path.exists()
    assert stats[zoom]["tiles"] >= 1

    # expected elevation at the tile's center pixel via tile math + gradient
    lon_min, _, lon_max, _ = tile_bounds(tx, ty, zoom)
    center_lon = (lon_min + lon_max) / 2.0
    expected = 100.0 + 0.5 * (center_lon - DEM_BOUNDS[0]) / (DEM_BOUNDS[2] - DEM_BOUNDS[0]) * 64.0

    with rasterio.open(tile_path) as src:
        rgb = src.read()  # (3, 256, 256)
    cx, cy = 128, 128
    v = rgb[0, cy, cx] * 256.0 + rgb[1, cy, cx] + rgb[2, cy, cx] / 256.0 - 32768.0
    assert abs(v - expected) <= 3.0
