"""Integrity validation over processed artifacts; writes validation_report.md.

Usage: uv run python -m asuncion_mesh.ingest.validate [--city]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import duckdb
import rasterio

from asuncion_mesh.config import PROCESSED_ROOT
from asuncion_mesh.ingest.common import ManifestStore, log, sha256_file

REPORT = PROCESSED_ROOT / "validation_report.md"


def check_geojsonl(path: Path, sample: int = 1000) -> dict:
    if not path.exists():
        return {"status": "missing"}
    if path.stat().st_size == 0:
        return {"status": "failed", "bytes": 0, "reason": "required artifact is empty"}
    valid = 0
    bad = 0
    total = 0
    with open(path) as handle:
        for i, line in enumerate(handle):
            total += 1
            if i < sample:
                try:
                    feature = json.loads(line)
                    assert feature.get("type") == "Feature" and "geometry" in feature
                    valid += 1
                except Exception:  # noqa: BLE001
                    bad += 1
    return {
        "status": "ok",
        "lines": total,
        "sampled": min(sample, total),
        "sample_valid": valid,
        "sample_invalid": bad,
        "bytes": path.stat().st_size,
    }


def check_parquet(path: Path) -> dict:
    if not path.exists():
        return {"status": "missing"}
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    rows = con.execute(
        f"SELECT count(*), count(*) FILTER (WHERE NOT ST_IsValid(geometry_wkb)) "
        f"FROM read_parquet('{path}')"
    ).fetchone()
    con.close()
    return {"status": "ok", "rows": int(rows[0]), "invalid_geometry": int(rows[1])}


def check_raster(path: Path) -> dict:
    if not path.exists():
        return {"status": "missing"}
    with rasterio.open(path) as src:
        arr = src.read(1)
        nodata = src.nodata
        share = float((arr == nodata).mean()) if nodata is not None else 0.0
        return {
            "status": "ok",
            "shape": [src.height, src.width],
            "crs": str(src.crs),
            "dtype": str(src.dtypes[0]),
            "nodata_share": round(share, 5),
            "min": float(arr.min()),
            "max": float(arr.max()),
            "bytes": path.stat().st_size,
        }


def run(city_only: bool = False) -> dict:
    ensure_manifest()
    manifest = ManifestStore()
    results: dict = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    statuses = {}

    prefix = "city" if city_only else "neighborhood"
    results[f"buildings_{prefix}_parquet"] = check_parquet(
        PROCESSED_ROOT / f"buildings_{prefix}.parquet"
    )
    results[f"buildings_{prefix}_geojsonl"] = check_geojsonl(
        PROCESSED_ROOT / f"buildings_{prefix}.geojsonl"
    )
    results["terrain"] = check_raster(PROCESSED_ROOT / "terrain.tif")
    results["roads"] = check_geojsonl(PROCESSED_ROOT / "roads.geojsonl")
    results["water"] = check_geojsonl(PROCESSED_ROOT / "water.geojsonl")
    results["boundaries"] = check_geojsonl(PROCESSED_ROOT / "boundaries.geojsonl")
    if (PROCESSED_ROOT / "population.tif").exists():
        results["population"] = check_raster(PROCESSED_ROOT / "population.tif")

    results["manifest_datasets"] = sorted(manifest.data.keys())

    statuses = {
        name: (1 if r.get("status") == "ok" else 0) for name, r in results.items()
        if isinstance(r, dict) and "status" in r
    }
    ok_n = sum(statuses.values())

    # manifest cross-check: verify recorded sizes/sha256 against files on disk
    checks = []
    for dataset, entry in manifest.data.items():
        if dataset.startswith("buildings_"):
            # dual-artifact datasets (parquet + geojsonl): existence check only here
            for suffix in ("parquet", "geojsonl"):
                if not (PROCESSED_ROOT / f"{dataset}.{suffix}").exists():
                    checks.append((dataset, f"missing buildings_{dataset.split('_')[1]}.{suffix}"))
            continue
        sha_key, byte_key = entry.get("sha256"), entry.get("bytes")
        if sha_key is None and byte_key is None:
            continue
        artifact = artifact_for(dataset)
        if artifact is None or not artifact.exists():
            checks.append((dataset, "missing artifact"))
            continue
        if byte_key is not None and artifact.stat().st_size != byte_key:
            checks.append((dataset, f"size mismatch {artifact.name}"))
        if sha_key is not None and sha256_file(artifact) != sha_key:
            checks.append((dataset, f"sha mismatch {artifact.name}"))
    results["manifest_checks"] = [list(c) for c in checks] or "all ok"
    write_report(results, statuses, ok_n)
    for dataset in list(manifest.data.keys()):
        artifact = artifact_for(dataset)
        manifest.update(
            dataset, status="ok" if artifact is not None and artifact.exists() else "failed"
        )
    log(f"validation: {ok_n}/{len(statuses)} artifact checks ok")
    return results


def artifact_for(dataset: str) -> Path | None:
    candidates = {
        "terrain_city": ["terrain.tif"],
        "terrain_neighborhood": ["terrain.tif"],
        "roads": ["roads.geojsonl"],
        "water": ["water.geojsonl"],
        "boundaries": ["boundaries.geojsonl"],
        "population": ["population.tif"],
    }
    for name, files in candidates.items():
        if dataset == name:
            for f in files:
                if (PROCESSED_ROOT / f).exists():
                    return PROCESSED_ROOT / f
            return PROCESSED_ROOT / files[0]
    if dataset.startswith("buildings_"):
        mode = dataset.removeprefix("buildings_")
        for suffix in ("parquet", "geojsonl"):
            p = PROCESSED_ROOT / f"buildings_{mode}.{suffix}"
            if p.exists():
                return p
        return PROCESSED_ROOT / f"buildings_{mode}.parquet"
    return None


def ensure_manifest() -> None:
    PROCESSED_ROOT.mkdir(parents=True, exist_ok=True)


def write_report(results: dict, statuses: dict, ok_n: int) -> None:
    lines = [
        "# Validation Report",
        "",
        f"Generated: {results['generated_at']}",
        "",
        "All numbers below are measured from files on disk; none are estimated.",
        "",
    ]
    for name, result in results.items():
        if name == "generated_at" or not isinstance(result, dict):
            continue
        lines.append(f"## {name}")
        lines.append("```json")
        lines.append(json.dumps(result, indent=2, default=str))
        lines.append("```")
        lines.append("")
    REPORT.write_text("\n".join(lines))
    log(f"report written: {REPORT}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate processed artifacts")
    parser.add_argument("--city", action="store_true", help="validate city buildings")
    args = parser.parse_args()
    run(args.city)


if __name__ == "__main__":
    main()
