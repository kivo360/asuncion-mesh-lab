"""Copernicus GLO-30 DEM download, merge, clip, and derivative rasters.

Usage: uv run python -m asuncion_mesh.ingest.terrain --mode neighborhood|city
"""

from __future__ import annotations

import argparse
import time

import numpy as np
import rasterio
from rasterio.merge import merge
from rasterio.transform import from_bounds
from rasterio.warp import reproject, Resampling

from asuncion_mesh.config import (
    AOI_BBOX, RAW_ROOT, PROCESSED_ROOT, REGIONAL_TERRAIN_TIF, REGION_BBOX, ensure_dirs,
)
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    ResumableDownloader,
    log,
    sha256_file,
)

TILES = ["S26_00_W058_00", "S25_00_W058_00"]
REGION_TILES = ["S26_00_W058_00", "S25_00_W058_00", "S26_00_W057_00", "S25_00_W057_00"]
TILE_URL = (
    "https://copernicus-dem-30m.s3.amazonaws.com/"
    "Copernicus_DSM_COG_10_{tile}_DEM/Copernicus_DSM_COG_10_{tile}_DEM.tif"
)
PAD = 0.02
PROFILE = {
    "driver": "GTiff",
    "dtype": "float32",
    "count": 1,
    "crs": "EPSG:4326",
    "compress": "deflate",
    "nodata": -32767.0,
}


def download_tiles(mode: str) -> list:
    wanted = {"city": TILES, "neighborhood": TILES[:1], "region": REGION_TILES}[mode]
    downloader = ResumableDownloader()
    paths = []
    for tile in wanted:
        url = TILE_URL.format(tile=tile)
        dest = RAW_ROOT / "glo30" / f"Copernicus_DSM_COG_10_{tile}_DEM.tif"
        if not dest.exists():
            downloader.download(url, dest)
        paths.append(dest)
        log(f"tile {tile}: {dest.stat().st_size / 1e6:.1f} MB")
    return paths


def clip_to_bbox(sources: list, bbox: tuple, out_path) -> tuple[float, float, float]:
    """Merge tiles, reproject-resample (all are EPSG:4326) and clip to padded bbox."""
    xmin, ymin, xmax, ymax = bbox
    xmin_p, ymin_p, xmax_p, ymax_p = (
        xmin - PAD, ymin - PAD, xmax + PAD, ymax + PAD,
    )
    mosaic, transform = merge(sources)
    mosaic = mosaic[0]
    src = rasterio.open(sources[0])
    px = abs(src.transform.a)
    py = abs(src.transform.e)
    src.close()
    width = int((xmax_p - xmin_p) / px)
    height = int((ymax_p - ymin_p) / py)
    out = np.full((height, width), PROFILE["nodata"], dtype="float32")
    reproject(
        mosaic,
        out,
        src_transform=transform,
        src_crs="EPSG:4326",
        src_nodata=None,
        dst_transform=from_bounds(xmin_p, ymin_p, xmax_p, ymax_p, width, height),
        dst_crs="EPSG:4326",
        dst_nodata=PROFILE["nodata"],
        resampling=Resampling.bilinear,
    )
    profile = PROFILE.copy()
    profile.update(
        height=height, width=width, transform=from_bounds(
            xmin_p, ymin_p, xmax_p, ymax_p, width, height
        )
    )
    with rasterio.open(out_path, "w", **profile) as dst:
        dst.write(out, 1)
    return float(np.nanmin(out)), float(np.nanmax(out)), float(np.nanmean(out))


def hillshade_and_slope(dem_path, out_dir, hillshade_name: str = "hillshade.tif") -> None:
    with rasterio.open(dem_path) as src:
        elev = src.read(1).astype("float64")
        transform = src.transform
        nodata = src.nodata
        profile = src.profile
    # cell sizes in meters (AOI ~25.3 S: dlon * cos(lat))
    px_m = abs(transform.a) * 111320.0 * np.cos(np.deg2rad(25.3))
    py_m = abs(transform.e) * 110540.0

    gy, gx = np.gradient(elev, py_m, px_m)
    slope = np.degrees(np.arctan(np.sqrt(gx**2 + gy**2)))

    azimuth, altitude = 315.0, 45.0
    az_rad = np.deg2rad(360.0 - azimuth + 90.0)
    alt_rad = np.deg2rad(altitude)
    slope_rad = np.arctan(np.sqrt(gx**2 + gy**2))
    aspect = np.arctan2(-gx, gy)
    shaded = (
        np.sin(alt_rad) * np.cos(slope_rad)
        + np.cos(alt_rad) * np.sin(slope_rad) * np.cos(az_rad - aspect)
    )
    hs = np.clip(shaded, 0, 1) * 255.0

    slope_name = "slope_region.tif" if hillshade_name == "hillshade_region.tif" else "slope.tif"
    for name, arr, dtype in ((hillshade_name, hs, "uint8"), (slope_name, slope, "float32")):
        prof = profile.copy()
        prof.update(driver="GTiff", dtype=dtype, compress="deflate", count=1)
        if dtype == "uint8":
            prof.pop("nodata", None)
        out = out_dir / name
        with rasterio.open(out, "w", **prof) as dst:
            dst.write(arr.astype(dtype), 1)
        log(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB)")


def run(mode: str) -> dict:
    ensure_dirs()
    DiskGuard().check()
    bbox_by_mode = {
        "city": AOI_BBOX,
        "neighborhood": (-57.655, -25.305, -57.615, -25.265),
        "region": REGION_BBOX,
    }
    bbox = bbox_by_mode[mode]
    out = REGIONAL_TERRAIN_TIF if mode == "region" else PROCESSED_ROOT / "terrain.tif"
    hillshade_name = "hillshade_region.tif" if mode == "region" else "hillshade.tif"
    manifest = ManifestStore()
    paths = download_tiles(mode)
    started = time.time()
    stats = clip_to_bbox(paths, bbox, out)
    hillshade_and_slope(out, PROCESSED_ROOT, hillshade_name=hillshade_name)
    with rasterio.open(out) as src:
        arr = src.read(1)
        nodata_share = float((arr == src.nodata).mean())
        meta = {"width": src.width, "height": src.height}
    result = {
        "mode": mode,
        "min_elev_m": round(stats[0], 2),
        "max_elev_m": round(stats[1], 2),
        "mean_elev_m": round(stats[2], 2),
        "nodata_share": round(nodata_share, 5),
        "raster_shape": list(meta.values()),
        "bytes": out.stat().st_size,
        "duration_s": round(time.time() - started, 1),
    }
    log(f"terrain {mode}: {result}")
    manifest.update(
        f"terrain_{mode}",
        source_url=TILE_URL.format(tile=paths[0].name.replace("Copernicus_DSM_COG_10_", "").replace("_DEM.tif", "")),
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(out),
        bytes=out.stat().st_size,
        pixelcount=int(meta['width'] * meta['height']),
        license="Copernicus / ECMWF open license",
        **{k: v for k, v in result.items() if k not in ("mode", "duration_s", "bytes")},
        status="ok",
    )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="GLO-30 terrain ingest")
    parser.add_argument("--mode", choices=["neighborhood", "city", "region"], required=True)
    args = parser.parse_args()
    run(args.mode)


if __name__ == "__main__":
    main()
