"""WorldPop constrained 100 m population probe/fetch for Paraguay.

Usage: uv run python -m asuncion_mesh.ingest.worldpop --probe|--fetch
"""

from __future__ import annotations

import argparse
import time

import httpx
import numpy as np
import rasterio
from rasterio.mask import mask
from rasterio.warp import transform_bounds
from shapely.geometry import box, mapping

from asuncion_mesh.config import AOI_BBOX, PROCESSED_ROOT, ensure_dirs
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    ResumableDownloader,
    log,
    sha256_file,
)

BASE = "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained"
PROBE_CANDIDATES = [
    f"{BASE}/100m/PY/py_ppp_2020_constrained.tif",
    f"{BASE}/2020/PY/py_ppp_2020_constrained_100m.tif",
    f"{BASE}/2020/PY/py_ppp_2020.tif",
    f"{BASE}/PY/py_ppp_2020_constrained.tif",
    f"{BASE}/100m/PY/py_ppp_2020_constrained_100m.tif",
    f"{BASE}/2020/PY/",
    f"{BASE}/2020/BSGM/PRY/pry_ppp_2020_constrained.tif",
    f"{BASE}/2020/BSGM/PRY/pry_ppp_2020_UNadj_constrained.tif",
    f"{BASE}/2020/BSGM/PRY/",
    f"{BASE}/",
]
MAX_FETCH_BYTES = 300_000_000


def probe() -> list[tuple[str, int, int | None]]:
    results = []
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        for url in PROBE_CANDIDATES:
            try:
                if url.endswith("/"):
                    response = client.get(url)
                    size = len(response.content)
                else:
                    response = client.head(url)
                    length = response.headers.get("Content-Length")
                    size = int(length) if length else None
                results.append((url, response.status_code, size))
                log(f"{response.status_code} {url} ({size} bytes)")
            except Exception as exc:  # noqa: BLE001
                results.append((url, -1, None))
                log(f"error {url}: {exc}")
    return results


def confirmed_url(probe_results) -> tuple[str, int] | None:
    for url, status, size in probe_results:
        if status == 200 and not url.endswith("/"):
            if size is None or size <= MAX_FETCH_BYTES:
                return url, size or 0
            log(f"{url} exists but is {size} bytes (> {MAX_FETCH_BYTES}); skipping")
    return None


def run(mode: str) -> dict:
    ensure_dirs()
    DiskGuard().check()
    manifest = ManifestStore()
    probe_results = probe()

    if mode == "probe":
        return {"probe": [list(r) for r in probe_results]}

    confirmed = confirmed_url(probe_results)
    out = PROCESSED_ROOT / "population.tif"
    if confirmed is None:
        manifest.update(
            "population",
            source_url=BASE,
            fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            status="unavailable",
            notes="population: unavailable via worldpop constrained layout; using building-density proxy",
        )
        log("no confirmed worldpop constrained file; recorded proxy fallback (ADR-010)")
        return {"outcome": "proxy_fallback"}

    url, expected = confirmed
    raw = RAW_ROOT_LOCAL() / "worldpop_py_2020_constrained.tif"
    if not raw.exists():
        ResumableDownloader().download(url, raw, expected_size=expected or None)
    xmin, ymin, xmax, ymax = AOI_BBOX
    with rasterio.open(raw) as src:
        if src.crs and src.crs.to_epsg() != 4326:
            bounds = transform_bounds(src.crs, "EPSG:4326", *src.bounds)
        else:
            bounds = src.bounds
        if (
            xmin < bounds[0] or xmax > bounds[2] or ymin < bounds[1] or ymax > bounds[3]
        ):
            raise RuntimeError(
                f"AOI {AOI_BBOX} outside raster bounds {tuple(bounds)}; refusing to fabricate"
            )
        clipped, clipped_transform = mask(
            src, [mapping(box(xmin, ymin, xmax, ymax))], crop=True, nodata=src.nodata
        )
        profile = src.profile.copy()
        profile.update(
            driver="GTiff",
            height=clipped.shape[1],
            width=clipped.shape[2],
            transform=clipped_transform,
            compress="deflate",
        )
    with rasterio.open(out, "w", **profile) as dst:
        dst.write(clipped)
    valid = clipped[clipped != (profile.get("nodata") if profile.get("nodata") is not None else -99999)]
    valid = valid[np.isfinite(valid)]
    result = {
        "outcome": "fetched",
        "source_url": url,
        "bytes": raw.stat().st_size,
        "shape": list(clipped.shape),
        "total_pop_est": float(valid.sum()) if valid.size else None,
        "nodata_share": float((clipped == profile.get("nodata")).mean()),
    }
    log(f"population: {result}")
    manifest.update(
        "population",
        source_url=url,
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(out),
        bytes=out.stat().st_size,
        pixelcount=int(clipped.shape[1] * clipped.shape[2]),
        license="CC-BY 4.0",
        status="ok",
        notes="2020 constrained estimate",
    )
    return result


def RAW_ROOT_LOCAL():
    from asuncion_mesh.config import RAW_ROOT

    return RAW_ROOT / "worldpop"


def main() -> None:
    parser = argparse.ArgumentParser(description="WorldPop population probe/fetch")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--probe", action="store_true")
    group.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    run("probe" if args.probe else "fetch")


if __name__ == "__main__":
    main()
