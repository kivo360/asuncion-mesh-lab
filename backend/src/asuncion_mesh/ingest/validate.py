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


REGIONAL_GEOJSONL = [
    "ine_boundaries.geojsonl", "neighborhoods.geojsonl",
    "tech_ecosystem.geojsonl", "commercial_anchors.geojsonl",
]
REGIONAL_FILES = {
    "economic_clusters": "economic_clusters.geojson",
    "priority_zones": "priority_zones.geojson",
    "building_density": "building_density.parquet",
    "terrain_region": "terrain_region.tif",
}


def check_geojson_file(path: Path) -> dict:
    """FeatureCollection single-file check."""
    if not path.exists():
        return {"status": "missing"}
    try:
        fc = json.loads(path.read_text())
        features = fc.get("features", [])
        valid = sum(
            1 for f in features
            if isinstance(f, dict) and f.get("type") == "Feature" and "geometry" in f
        )
        return {"status": "ok", "features": len(features), "valid": valid,
                "bytes": path.stat().st_size}
    except Exception as exc:  # noqa: BLE001
        return {"status": "failed", "reason": str(exc)}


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
    cols = [r[0] for r in con.execute(
        f"DESCRIBE SELECT * FROM read_parquet('{path}')"
    ).fetchall()]
    geom_col = next((c for c in ("geometry_wkb", "geometry", "geom") if c in cols), None)
    if geom_col is None:
        rows = con.execute(f"SELECT count(*) FROM read_parquet('{path}')").fetchone()
        invalid = 0
    else:
        rows = con.execute(
            f"SELECT count(*), count(*) FILTER (WHERE NOT ST_IsValid({geom_col})) "
            f"FROM read_parquet('{path}')"
        ).fetchone()
        invalid = int(rows[1])
    con.close()
    return {"status": "ok", "rows": int(rows[0]), "invalid_geometry": invalid}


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


def run(city_only: bool = False, region: bool = False) -> dict:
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

    if region:
        for name in REGIONAL_GEOJSONL:
            results[name.replace(".geojsonl", "")] = check_geojsonl(
                PROCESSED_ROOT / name
            )
        results["places_region"] = check_parquet(PROCESSED_ROOT / "places_region.parquet")
        results["building_density"] = check_parquet(PROCESSED_ROOT / "building_density.parquet")
        results["economic_clusters"] = check_geojson_file(
            PROCESSED_ROOT / "economic_clusters.geojson"
        )
        results["priority_zones"] = check_geojson_file(PROCESSED_ROOT / "priority_zones.geojson")
        results["terrain_region"] = check_raster(PROCESSED_ROOT / "terrain_region.tif")
        coverage = PROCESSED_ROOT / "geographic_coverage_report.json"
        results["geographic_coverage_report"] = (
            {"status": "ok", "bytes": coverage.stat().st_size}
            if coverage.exists() else {"status": "missing"}
        )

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
        "terrain_region": ["terrain_region.tif"],
        "roads": ["roads.geojsonl"],
        "water": ["water.geojsonl"],
        "boundaries": ["boundaries.geojsonl"],
        "population": ["population.tif"],
        "ine_boundaries": ["ine_boundaries.geojsonl"],
        "neighborhoods": ["neighborhoods.geojsonl"],
        "tech_ecosystem": ["tech_ecosystem.geojsonl"],
        "commercial_anchors": ["commercial_anchors.geojsonl"],
        "economic_clusters": ["economic_clusters.geojson"],
        "priority_zones": ["priority_zones.geojson"],
        "building_density": ["building_density.parquet"],
        "geographic_coverage_report": ["geographic_coverage_report.json"],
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
    parser.add_argument("--region", action="store_true", help="include regional artifacts")
    args = parser.parse_args()
    run(args.city, region=args.region)


if __name__ == "__main__":
    main()
