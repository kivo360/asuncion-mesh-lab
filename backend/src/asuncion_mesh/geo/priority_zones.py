"""Building-density grid, priority zones, and geographic coverage report.

Usage:
    uv run python -m asuncion_mesh.geo.priority_zones

Density grid: buildings_city.parquet footprints in UTM 21S, 250 m cells,
count + total footprint area -> building_density.parquet (duckdb COPY).

priority_zones.geojson = union of:
  - resolved priority neighborhoods intersecting the tier-1 bbox,
  - commercial anchors (tier-1 bbox) buffered 1000 m,
  - avenue-matched roads (clusters.yaml avenue patterns, tier-1 bbox) buffered 300 m,
  - top 15% densest grid cells (by building count) dissolved,
  - user-defined zones from data/priority_zones_user.geojson if present.

geographic_coverage_report.json: per priority neighborhood measured building
counts and height-method shares (from the real parquet), place counts,
terrain coverage, zone membership — nothing invented.
"""

from __future__ import annotations

import argparse
import json
import time

import duckdb
import yaml
from shapely.geometry import box, mapping, shape
from shapely.ops import transform, unary_union

from asuncion_mesh.config import PROCESSED_ROOT, REPO_ROOT, TIER_BBOXES
from asuncion_mesh.geo.clusters import CLUSTERS_YAML, TO_WGS, _load_geojsonl, to_utm_valid
from asuncion_mesh.geo.names import normalize_name
from asuncion_mesh.ingest.common import ManifestStore, log, sha256_file

CELL_M = 250
TOP_SHARE = 0.15
ANCHOR_BUFFER_M = 1000
AVENUE_BUFFER_M = 300
USER_ZONES = REPO_ROOT / "data" / "priority_zones_user.geojson"



def build_density_grid() -> int:
    con = duckdb.connect()
    con.execute("""
        INSTALL spatial; LOAD spatial;
        SET memory_limit='6GB'; SET threads=8; SET geometry_always_xy=true;
    """)
    src = PROCESSED_ROOT / "buildings_city.parquet"
    out = PROCESSED_ROOT / "building_density.parquet"
    con.execute(f"""
    CREATE TABLE cells AS
    WITH utm AS (
        SELECT ST_Transform(geometry_wkb, 'EPSG:4326', 'EPSG:32721', true) AS geom
        FROM read_parquet('{src}')
        WHERE geometry_wkb IS NOT NULL
    )
    SELECT
        floor(ST_X(ST_Centroid(geom)) / {CELL_M})::BIGINT AS cx,
        floor(ST_Y(ST_Centroid(geom)) / {CELL_M})::BIGINT AS cy,
        count(*) AS building_count,
        sum(ST_Area(geom)) AS footprint_area_m2
    FROM utm
    GROUP BY cx, cy;
    """)
    con.execute(f"COPY cells TO '{out}' (FORMAT PARQUET);")
    n = con.execute("SELECT count(*) FROM cells").fetchone()[0]
    con.close()
    log(f"building_density.parquet: {n} cells of {CELL_M} m")
    return int(n)


def density_cells_geo(threshold: float) -> list:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial;")
    rows = con.execute(f"""
        SELECT cx, cy, building_count, footprint_area_m2
        FROM read_parquet('{PROCESSED_ROOT / "building_density.parquet"}')
        WHERE building_count >= {threshold}
    """).fetchall()
    con.close()
    polys = []
    for cx, cy, count, area in rows:
        x0, y0 = cx * CELL_M, cy * CELL_M
        cell = box(x0, y0, x0 + CELL_M, y0 + CELL_M)
        feature = {
            "type": "Feature",
            "geometry": mapping(transform(TO_WGS, cell)),
            "properties": {"building_count": int(count), "footprint_area_m2": round(float(area), 1)},
        }
        polys.append(feature)
    return polys


def density_threshold() -> float:
    con = duckdb.connect()
    n, t = con.execute(f"""
        SELECT count(*), quantile_cont(building_count, {1 - TOP_SHARE})
        FROM read_parquet('{PROCESSED_ROOT / "building_density.parquet"}')
    """).fetchone()
    con.close()
    log(f"density cells: {n}, top-15% threshold: {t}")
    return float(t)


def intersecting_bbox(feature: dict, bbox: tuple) -> bool:
    xmin, ymin, xmax, ymax = bbox
    try:
        geom = shape(feature["geometry"])
    except Exception:  # noqa: BLE001
        return False
    return geom.intersects(box(xmin, ymin, xmax, ymax))


def build_priority_zones() -> tuple[dict, list]:
    tier1 = TIER_BBOXES["tier1_priority"]
    parts, sources = [], []

    barrios = [
        f for f in _load_geojsonl(PROCESSED_ROOT / "neighborhoods.geojsonl")
        if intersecting_bbox(f, tier1)
    ]
    for f in barrios:
        parts.append(to_utm_valid(shape(f["geometry"])))
        sources.append(f"neighborhood:{f['properties']['name']}")

    for f in _load_geojsonl(PROCESSED_ROOT / "commercial_anchors.geojsonl"):
        if intersecting_bbox(f, tier1):
            parts.append(to_utm_valid(shape(f["geometry"])).buffer(ANCHOR_BUFFER_M))
            sources.append(f"anchor:{f['properties']['name']}")

    # avenues only: road names matching the configured avenue patterns
    # (clusters.yaml 'avenues' entries), same normalized-containment matcher
    # as clusters.py. Named roads that don't match any pattern are excluded.
    avenue_patterns = [
        normalize_name(a)
        for entry in yaml.safe_load(CLUSTERS_YAML.read_text())["clusters"]
        for a in entry.get("avenues", [])
    ]
    matched_avenues: set[str] = set()
    for f in _load_geojsonl(PROCESSED_ROOT / "roads.geojsonl"):
        name = f.get("properties", {}).get("name")
        if not name:
            continue
        nr = normalize_name(name)
        hit = next((p for p in avenue_patterns if p and (p in nr or nr in p)), None)
        if hit and intersecting_bbox(f, tier1):
            parts.append(to_utm_valid(shape(f["geometry"])).buffer(AVENUE_BUFFER_M))
            matched_avenues.add(name)
    for name in sorted(matched_avenues):
        sources.append(f"avenue:{name}")

    threshold = density_threshold()
    cells = density_cells_geo(threshold)
    for cell in cells:
        parts.append(to_utm_valid(shape(cell["geometry"])))
    if cells:
        sources.append(f"density_top_15pct:{len(cells)}_cells")

    if USER_ZONES.exists():
        user = json.loads(USER_ZONES.read_text())
        feats = user.get("features", [])
        for f in feats:
            parts.append(to_utm_valid(shape(f["geometry"])))
            sources.append(f"user:{f.get('properties', {}).get('name', 'unnamed')}")
        if feats:
            sources.append("user_defined")

    if not parts:
        raise RuntimeError("no priority-zone components resolved")
    union = unary_union(parts).simplify(25.0)
    zones = {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": mapping(transform(TO_WGS, union)),
            "properties": {
                "rank_hint": "tier1_priority",
                "sources": sources,
                "provenance": "constructed",
                "cell_m": CELL_M,
                "density_threshold_buildings": threshold,
            },
        }],
    }
    out = PROCESSED_ROOT / "priority_zones.geojson"
    out.write_text(json.dumps(zones, ensure_ascii=False))
    log(f"priority_zones.geojson: {len(sources)} sources, {len(cells)} density cells")
    return zones, sources


def coverage_report() -> dict:
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial; SET geometry_always_xy=true;")
    neighborhoods = _load_geojsonl(PROCESSED_ROOT / "neighborhoods.geojsonl")
    per = []
    import rasterio

    terrain_bounds = ()
    terrain_path = PROCESSED_ROOT / "terrain.tif"
    if terrain_path.exists():
        with rasterio.open(terrain_path) as src:
            terrain_bounds = src.bounds
    priority_geom = None
    pz_path = PROCESSED_ROOT / "priority_zones.geojson"
    if pz_path.exists():
        priority_geom = shape(json.loads(pz_path.read_text())["features"][0]["geometry"])

    places = _load_geojsonl(PROCESSED_ROOT / "tech_ecosystem.geojsonl")
    from shapely.geometry import Point
    place_pts = [(Point(f["geometry"]["coordinates"]), f) for f in places if f["geometry"]]

    from shapely.validation import make_valid

    for feature in neighborhoods:
        geom = shape(feature["geometry"])
        if not geom.is_valid:
            geom = make_valid(geom)
        props = feature["properties"]
        wkb = con.execute(
            "SELECT ST_AsWKB(ST_GeomFromGeoJSON(?))", [json.dumps(mapping(geom))]
        ).fetchone()[0]
        row = con.execute(f"""
            SELECT count(*),
                   count(*) FILTER (WHERE height_method = 'measured'),
                   count(*) FILTER (WHERE height_method = 'floors_estimate'),
                   count(*) FILTER (WHERE height_method = 'class_default')
            FROM read_parquet('{PROCESSED_ROOT / "buildings_city.parquet"}')
            WHERE ST_Intersects(geometry_wkb, ST_GeomFromWKB(?)::GEOMETRY)
        """, [bytes(wkb)]).fetchone()
        total = int(row[0]) or 1
        places_count = sum(1 for pt, _ in place_pts if geom.covers(pt) or geom.intersects(pt))
        covered = bool(
            terrain_bounds
            and geom.within(box(*terrain_bounds))
        )
        per.append({
            "name": props["name"],
            "buildings": int(row[0]),
            "measured_height_share": round(float(row[1]) / total, 4),
            "floors_share": round(float(row[2]) / total, 4),
            "default_share": round(float(row[3]) / total, 4),
            "places_count": places_count,
            "terrain_covered": covered,
            "in_priority_zone": bool(priority_geom is not None and geom.intersects(priority_geom)),
        })
    con.close()
    unresolved = {
        "neighborhoods": json.loads(
            (PROCESSED_ROOT / "manifest.json").read_text()
        ).get("ine_boundaries", {}).get("neighborhoods_unresolved", [])
        if (PROCESSED_ROOT / "manifest.json").exists() else [],
    }
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "neighborhoods": per,
        "totals": {
            "neighborhoods": len(per),
            "buildings": sum(p["buildings"] for p in per),
            "places": sum(p["places_count"] for p in per),
            "terrain_covered": sum(1 for p in per if p["terrain_covered"]),
            "in_priority_zone": sum(1 for p in per if p["in_priority_zone"]),
        },
        "unresolved": unresolved,
        "metric_note": "shares computed from buildings_city.parquet height_method and "
                       "tech_ecosystem.geojsonl point-in-polygon counts; no invented values",
    }
    out = PROCESSED_ROOT / "geographic_coverage_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    log(f"coverage report: {report['totals']}")
    return report


def run() -> dict:
    started = time.time()
    cells = build_density_grid()
    zones, sources = build_priority_zones()
    report = coverage_report()
    manifest = ManifestStore()
    for name, path in (
        ("building_density", PROCESSED_ROOT / "building_density.parquet"),
        ("priority_zones", PROCESSED_ROOT / "priority_zones.geojson"),
    ):
        manifest.update(
            name,
            generated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            sha256=sha256_file(path),
            bytes=path.stat().st_size,
            license="derived — constructed from ingested layers",
            status="ok",
        )
    manifest.update("building_density", cell_m=CELL_M, cellcount=cells)
    manifest.update(
        "geographic_coverage_report",
        generated_at=report["generated_at"],
        bytes=(PROCESSED_ROOT / "geographic_coverage_report.json").stat().st_size,
        status="ok",
    )
    return {"cells": cells, "zone_sources": len(sources), "duration_s": round(time.time() - started, 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Priority zones + coverage report")
    args = parser.parse_args()
    run()


if __name__ == "__main__":
    main()
