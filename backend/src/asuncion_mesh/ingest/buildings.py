"""Overture buildings ingestion with height provenance (ADR-004).

Usage:
    uv run python -m asuncion_mesh.ingest.buildings --mode neighborhood
    uv run python -m asuncion_mesh.ingest.buildings --mode city [--release 2026-11-18.0]
"""

from __future__ import annotations

import argparse
import json
import time


import duckdb

from asuncion_mesh.config import DATA_ROOT, PROCESSED_ROOT, UTM_21S, ensure_dirs
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    list_s3_keys,
    log,
    sha256_file,
)

CITY_BBOX = (-57.68, -25.36, -57.54, -25.24)
NEIGHBORHOOD_BBOX = (-57.655, -25.305, -57.615, -25.265)
OVERTURE_URL = (
    "https://overturemaps-us-west-2.s3.amazonaws.com/release/{release}"
    "/theme=buildings/type=building/*.parquet"
)
PAD = 0.01  # degrees padding for S3 predicate pushdown

# ADR-004 class defaults (meters, uncertainty spread)
CLASS_DEFAULTS = {
    "residential": (4.5, 3.0),
    "commercial": (6.0, 4.0),
    "civic": (8.0, 5.0),
    "industrial": (7.0, 4.0),
    "other": (4.0, 3.0),
}

SQL_SETUP_TEMPLATE = """
INSTALL httpfs; LOAD httpfs;
INSTALL spatial; LOAD spatial;
SET memory_limit='6GB';
SET threads=8;
SET temp_directory='{temp}';
SET TimeZone='UTC';
SET geometry_always_xy=true;
"""

PROVENANCE_RANK = (
    "CASE WHEN height IS NOT NULL THEN 0 "
    "WHEN num_floors IS NOT NULL AND num_floors > 0 THEN 1 ELSE 2 END"
)


def build_pipeline(url_list: list[str], xmin: float, ymin: float, xmax: float, ymax: float) -> str:
    """One-shot SQL: pushdown fetch -> precise clip -> dedup -> height provenance."""
    defaults = " ".join(f"WHEN '{c}' THEN {d}" for c, (d, _) in CLASS_DEFAULTS.items())
    spreads = " ".join(f"WHEN '{c}' THEN {s}" for c, (_, s) in CLASS_DEFAULTS.items())
    return f"""
WITH fetched AS (
    SELECT
        id,
        geometry,
        height,
        num_floors,
        class,
        subtype,
        names.primary AS name,
        sources,
        (bbox.xmin + bbox.xmax) / 2 AS center_lon,
        (bbox.ymin + bbox.ymax) / 2 AS center_lat
    FROM read_parquet({url_list}, hive_partitioning=false)
    WHERE bbox.xmin >= {xmin - PAD} AND bbox.xmax <= {xmax + PAD}
      AND bbox.ymin >= {ymin - PAD} AND bbox.ymax <= {ymax + PAD}
),
geom AS (
    SELECT *, geometry AS wkb FROM fetched  -- duckdb spatial auto-decodes GeoParquet geometry
),
clipped AS (
    SELECT * FROM geom
    WHERE ST_IsValid(wkb)
      AND ST_Intersects(wkb, ST_MakeEnvelope({xmin}, {ymin}, {xmax}, {ymax}))
),
tagged AS (
    SELECT * EXCLUDE (wkb),
        ST_Area(ST_Transform(wkb, '{UTM_21S}')) AS area_m2,
        CAST(ST_X(ST_Centroid(wkb)) * 10000 AS BIGINT) AS grid_x,
        CAST(ST_Y(ST_Centroid(wkb)) * 10000 AS BIGINT) AS grid_y,
        {PROVENANCE_RANK} AS prov_rank
    FROM clipped
),
deduped AS (
    SELECT * EXCLUDE (rn) FROM (
        SELECT *, ROW_NUMBER() OVER (
            PARTITION BY grid_x, grid_y, CAST(area_m2 AS DECIMAL(18,1))
            ORDER BY prov_rank ASC, id ASC
        ) AS rn
        FROM tagged
    ) WHERE rn = 1
),
eff AS (
    SELECT *,
        CASE
            WHEN class IN ('residential', 'commercial', 'civic', 'industrial')
                THEN class ELSE 'other'
        END AS eff_class
    FROM deduped
)
SELECT
    id,
    ST_IsValid(geometry) AS geom_ok,
    geometry AS geometry_wkb,
    height,
    num_floors,
    class,
    subtype,
    name,
    sources,
    center_lon,
    center_lat,
    area_m2,
    height_m,
    height_method,
    height_confidence,
    height_uncertainty_m,
    height_note,
    sources[1].dataset AS source,
    (SELECT max(s.update_time) FROM UNNEST(sources) AS s) AS source_date
FROM (
    SELECT * EXCLUDE (eff_class),
        CASE
            WHEN height IS NOT NULL THEN height
            WHEN num_floors IS NOT NULL AND num_floors > 0 THEN num_floors * 3.0
            ELSE CASE eff_class {defaults} ELSE 4.0 END
        END AS height_m,
        CASE
            WHEN height IS NOT NULL THEN 'measured'
            WHEN num_floors IS NOT NULL AND num_floors > 0 THEN 'floors_estimate'
            ELSE 'class_default'
        END AS height_method,
        CASE
            WHEN height IS NOT NULL THEN 'high'
            WHEN num_floors IS NOT NULL AND num_floors > 0 THEN 'medium'
            ELSE 'low'
        END AS height_confidence,
        CASE
            WHEN height IS NOT NULL THEN 0.0
            WHEN num_floors IS NOT NULL AND num_floors > 0 THEN 3.0
            ELSE CASE eff_class {spreads} ELSE 3.0 END
        END AS height_uncertainty_m,
        CASE
            WHEN height IS NOT NULL THEN NULL
            WHEN num_floors IS NOT NULL AND num_floors > 0
                THEN 'height inferred as 3.0 m per floor'
            ELSE 'height defaulted by class: ' || eff_class || ' = '
                 || CAST(CASE eff_class {defaults} ELSE 4.0 END AS VARCHAR) || ' m'
        END AS height_note
    FROM eff
)
"""


def export(con: duckdb.DuckDBPyConnection, mode: str, bbox: tuple) -> dict:
    xmin, ymin, xmax, ymax = bbox
    prefix = f"buildings_{mode}"
    rows = con.execute(
        f"""
        SELECT json_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(geometry_wkb)::JSON,
                'properties', json_object(
                    'id', id,
                    'height', height_m,
                    'height_method', height_method,
                    'height_confidence', height_confidence,
                    'height_uncertainty_m', height_uncertainty_m,
                    'height_note', height_note,
                    'num_floors', num_floors,
                    'class', class,
                    'subtype', subtype,
                    'source', source,
                    'source_date', CAST(source_date AS VARCHAR),
                    'name', name,
                    'area_m2', CAST(area_m2 AS DOUBLE)
                )
            )::VARCHAR AS line
        FROM buildings
        """
    ).fetchall()
    geo_path = PROCESSED_ROOT / f"{prefix}.geojsonl"
    with open(geo_path, "w") as handle:
        for (line,) in rows:
            handle.write(line + "\n")
    parquet = str(PROCESSED_ROOT / f"{prefix}.parquet")
    con.execute(
        f"""
        COPY (
            SELECT * EXCLUDE (geom_ok) FROM buildings
        ) TO '{parquet}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )

    stats = con.execute(
        f"""
        SELECT
            count(*) AS total,
            count(*) FILTER (WHERE height_method = 'measured') AS measured,
            count(*) FILTER (WHERE height_method = 'floors_estimate') AS floors,
            count(*) FILTER (WHERE height_method = 'class_default') AS defaults,
            count(*) FILTER (WHERE geom_ok = FALSE) AS invalid_geom,
            avg(area_m2) AS avg_area,
            avg(height_m) AS avg_height
        FROM buildings
        """
    ).fetchone()
    counts = {
        "mode": mode,
        "bbox": list(bbox),
        "total": int(stats[0]),
        "measured": int(stats[1]),
        "floors_estimate": int(stats[2]),
        "class_default": int(stats[3]),
        "invalid_geometry": int(stats[4]),
        "avg_area_m2": round(float(stats[5]), 2) if stats[5] is not None else None,
        "avg_height_m": round(float(stats[6]), 2) if stats[6] is not None else None,
    }
    log(f"buildings {mode}: {counts}")
    return counts


def run(mode: str, release: str) -> dict:
    ensure_dirs()
    DiskGuard().check()
    bbox = CITY_BBOX if mode == "city" else NEIGHBORHOOD_BBOX
    files = list_s3_keys(
        "https://overturemaps-us-west-2.s3.amazonaws.com",
        f"release/{release}/theme=buildings/type=building/",
    )
    url = OVERTURE_URL.format(release=release)
    manifest = ManifestStore()
    started = time.time()
    log(f"querying Overture buildings release={release} mode={mode} bbox={bbox}")

    con = duckdb.connect()
    con.execute(SQL_SETUP_TEMPLATE.format(temp=DATA_ROOT / "tmp"))
    url_list_sql = "[" + ", ".join("'" + u + "'" for u in files) + "]"
    con.execute(
        f"CREATE TABLE buildings AS {build_pipeline(url_list_sql, *bbox)}"
    )
    counts = export(con, mode, bbox)
    counts["duration_s"] = round(time.time() - started, 1)
    counts["release"] = release

    geo_path = PROCESSED_ROOT / f"buildings_{mode}.geojsonl"
    pq_path = PROCESSED_ROOT / f"buildings_{mode}.parquet"
    manifest.update(
        f"buildings_{mode}",
        source_url=url,
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        rowcount=counts["total"],
        sha256_geojsonl=sha256_file(geo_path),
        sha256_parquet=sha256_file(pq_path),
        bytes_geojsonl=geo_path.stat().st_size,
        bytes_parquet=pq_path.stat().st_size,
        license="CDLA-Permissive 2.0",
        height_coverage={
            "measured": counts["measured"],
            "floors_estimate": counts["floors_estimate"],
            "class_default": counts["class_default"],
        },
        notes=f"bbox={bbox}; release {release}; ADR-004 height provenance",
        status="ok",
    )
    log(
        f"coverage: measured {counts['measured']/counts['total']*100:.1f}% | "
        f"floors {counts['floors_estimate']/counts['total']*100:.1f}% | "
        f"default {counts['class_default']/counts['total']*100:.1f}%"
    )
    log(f"geojsonl {geo_path.stat().st_size/1e6:.1f} MB, parquet {pq_path.stat().st_size/1e6:.1f} MB")
    con.close()
    return counts




def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Overture buildings")
    parser.add_argument("--mode", choices=["neighborhood", "city"], required=True)
    parser.add_argument("--release", default="2026-11-18.0")
    args = parser.parse_args()
    run(args.mode, args.release)


if __name__ == "__main__":
    main()
