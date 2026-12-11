"""Overture roads/water + admin boundaries (divisions theme, Overpass fallback).

Usage: uv run python -m asuncion_mesh.ingest.context [--release 2026-11-18.0]
"""

from __future__ import annotations

import argparse
import json
import time

import duckdb
import httpx

from asuncion_mesh.config import AOI_BBOX, PROCESSED_ROOT, ensure_dirs
from asuncion_mesh.ingest.common import (
    DiskGuard,
    ManifestStore,
    list_s3_keys,
    log,
    sha256_file,
)

OVERTURE_BASE = "https://overturemaps-us-west-2.s3.amazonaws.com/release/{release}/theme={theme}/type={type}/*.parquet"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

SQL_SETUP = """
INSTALL httpfs; LOAD httpfs;
INSTALL spatial; LOAD spatial;
SET memory_limit='6GB';
SET threads=8;
SET temp_directory='data/tmp';
SET TimeZone='UTC';
SET geometry_always_xy=true;
"""


def write_geojsonl(rows: list[tuple], path) -> int:
    with open(path, "w") as handle:
        for row in rows:
            handle.write(json.dumps(row) + "\n")
    return len(rows)


def export_theme(
    con, theme: str, type_: str, select_cols: str, out_name: str, release: str
) -> int:
    xmin, ymin, xmax, ymax = AOI_BBOX
    files = list_s3_keys(
        "https://overturemaps-us-west-2.s3.amazonaws.com",
        f"release/{release}/theme={theme}/type={type_}/",
    )
    url = "[" + ", ".join("'" + f + "'" for f in files) + "]"
    sql = f"""
    SELECT json_object(
        'type', 'Feature',
        'geometry', ST_AsGeoJSON(geometry)::JSON,
        'properties', json_object({select_cols})
    )::VARCHAR AS line
    FROM read_parquet({url}, hive_partitioning=false)
    WHERE bbox.xmin >= {xmin} AND bbox.xmax <= {xmax}
      AND bbox.ymin >= {ymin} AND bbox.ymax <= {ymax}
      AND ST_Intersects(
          geometry,
          ST_MakeEnvelope({xmin}, {ymin}, {xmax}, {ymax})
      )
    """
    rows = con.execute(sql).fetchall()
    out = PROCESSED_ROOT / out_name
    count = write_geojsonl([(json.loads(r[0]),) for r in rows], out)
    return count


def roads_and_water(release: str) -> dict:
    con = duckdb.connect()
    con.execute(SQL_SETUP)
    counts = {}
    counts["roads"] = export_theme(
        con,
        "transportation",
        "segment",
        "'id', id, 'class', class, 'subtype', subtype, 'name', names.primary",
        "roads.geojsonl",
        release,
    )
    log(f"roads: {counts['roads']} features")
    # 2026-11 releases moved water into the base theme (no standalone water theme);
    # polygons and lines now live in one type=water dataset
    counts["water"] = export_theme(
        con, "base", "water",
        "'id', id, 'class', class, 'subtype', subtype, 'name', names.primary, "
        "'geom_type', ST_GeometryType(geometry)",
        "water_base.geojsonl.tmp", release,
    )
    counts["waterway"] = 0
    log(f"water (base theme, merged): {counts['water']} features")
    con.close()
    return counts


def overpass_boundaries() -> int:
    xmin, ymin, xmax, ymax = AOI_BBOX
    query = f"""
    [out:json][timeout:100];
    (
      relation["boundary"="administrative"]["admin_level"~"^(6|7|8|9|10)$"]
        ({ymin},{xmin},{ymax},{xmax});
    );
    out body geom;
    """
    raw_path = PROCESSED_ROOT / "overpass_response.json"
    if not raw_path.exists():
        with httpx.Client(timeout=120.0) as client:
            last_exc = None
            for attempt in range(1, 3 + 1):
                try:
                    response = client.post(
                        OVERPASS_URL, data={"data": query},
                        headers={"User-Agent": "asuncion-mesh-lab/0.1"},
                    )
                    response.raise_for_status()
                    raw_path.write_bytes(response.content)
                    break
                except Exception as exc:  # noqa: BLE001
                    last_exc = exc
                    log(f"overpass attempt {attempt} failed: {exc}")
                    time.sleep(3 * attempt)
            else:
                raise RuntimeError(f"overpass failed after retries: {last_exc}")
    data = json.loads(raw_path.read_text())
    out = PROCESSED_ROOT / "boundaries.geojsonl"
    count = 0
    seen = set()
    with open(out, "w") as handle:
        for element in data.get("elements", []):
            tags = element.get("tags", {})
            name = tags.get("name")
            level = tags.get("admin_level")
            if not name or name in seen:
                continue
            members = element.get("members", [])
            rings = [
                m.get("geometry", [])
                for m in members
                if m.get("type") == "way" and m.get("role") in ("outer", "")
            ]
            if not rings:
                continue
            coords = [[(pt["lon"], pt["lat"]) for pt in ring if pt] for ring in rings]
            coords = [c for c in coords if len(c) >= 4]
            if not coords:
                continue
            seen.add(name)
            feature = {
                "type": "Feature",
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [
                        [[tuple(pt) for pt in ring]] for ring in coords
                    ],
                },
                "properties": {
                    "name": name,
                    "admin_level": int(level),
                    "kind": "city" if level == "6" else "barrio",
                },
            }
            handle.write(json.dumps(feature) + "\n")
            count += 1
    log(f"boundaries from Overpass: {count} features")
    return count


def try_divisions_theme(con, release: str) -> int:
    xmin, ymin, xmax, ymax = AOI_BBOX
    files = list_s3_keys(
        "https://overturemaps-us-west-2.s3.amazonaws.com",
        f"release/{release}/theme=divisions/type=division_area/",
    )
    if not files:
        return 0
    url = "[" + ", ".join("'" + f + "'" for f in files) + "]"
    try:
        rows = con.execute(
            f"""
            SELECT json_object(
                'type', 'Feature',
                'geometry', ST_AsGeoJSON(geometry)::JSON,
                'properties', json_object(
                    'id', id, 'name', names.primary,
                    'subtype', subtype, 'class', class,
                    'country', country
                )
            )::VARCHAR AS line
            FROM read_parquet({url}, hive_partitioning=false)
            WHERE bbox.xmin >= {xmin - 0.05} AND bbox.xmax <= {xmax + 0.05}
              AND bbox.ymin >= {ymin - 0.05} AND bbox.ymax <= {ymax + 0.05}
              AND country = 'PY'
            """
        ).fetchall()
    except Exception as exc:  # noqa: BLE001
        log(f"divisions theme unavailable: {exc}")
        return 0
    out = PROCESSED_ROOT / "boundaries_overture.geojsonl"
    count = write_geojsonl([(json.loads(r[0]),) for r in rows], out)
    log(f"divisions theme: {count} PY division_area features")
    return count


def run(release: str) -> dict:
    ensure_dirs()
    DiskGuard().check()
    manifest = ManifestStore()
    counts = roads_and_water(release)
    con = duckdb.connect()
    con.execute(SQL_SETUP)
    divisions = try_divisions_theme(con, release)
    con.close()
    boundaries = overpass_boundaries()
    counts["boundaries_overpass"] = boundaries
    counts["boundaries_overture_divisions"] = divisions

    for name, fname in (
        ("roads", "roads.geojsonl"),
        ("boundaries", "boundaries.geojsonl"),
    ):
        path = PROCESSED_ROOT / fname
        manifest.update(
            name,
            source_url=OVERTURE_BASE.format(release=release, theme=theme_of(name), type="segment")
            if name == "roads"
            else OVERPASS_URL,
            fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            sha256=sha256_file(path),
            bytes=path.stat().st_size,
            featurecount=counts["roads" if name == "roads" else "boundaries_overpass"],
            license="CDLA-Permissive 2.0" if name == "roads" else "ODbL (OSM)",
            status="ok",
        )
    # water: merge waterway + water_area into one file
    water_out = PROCESSED_ROOT / "water.geojsonl"
    parts = [
        PROCESSED_ROOT / "water_areas.geojsonl.tmp",
        PROCESSED_ROOT / "waterways.geojsonl.tmp",
    ]
    with open(water_out, "w") as handle:
        for part in parts:
            if part.exists():
                handle.write(part.read_text())
                part.unlink()
    manifest.update(
        "water",
        source_url=OVERTURE_BASE.format(release=release, theme="water", type="*"),
        fetched_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(water_out),
        bytes=water_out.stat().st_size,
        featurecount=counts["water"] + counts["waterway"],
        license="CDLA-Permissive 2.0",
        status="ok",
    )
    log(f"context done: {counts}")
    return counts


def theme_of(name: str) -> str:
    return "transportation" if name == "roads" else "divisions"


def main() -> None:
    parser = argparse.ArgumentParser(description="Context layers: roads/water/boundaries")
    parser.add_argument("--release", default="2026-11-18.0")
    args = parser.parse_args()
    run(args.release)


if __name__ == "__main__":
    main()
