"""Named economic-cluster construction from data/clusters.yaml.

Usage:
    uv run python -m asuncion_mesh.geo.clusters

Components per cluster: anchors (matched against commercial_anchors /
tech_ecosystem places, buffered 1000 m), barrios (matched against INE
ine_boundaries.geojsonl + OSM boundaries.geojsonl, polygon as-is), avenues
(matched against roads.geojsonl by normalized name containment, buffered
300 m), or an explicit bbox override. All geometry is unioned in EPSG:32721
(UTM 21S), simplified at 25 m, and exported back to EPSG:4326.

Output: data/processed/economic_clusters.geojson
Properties: name, provenance='constructed', component_sources, unresolved[],
area_km2. Unresolved components are recorded, never fabricated.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import yaml
from pyproj import Transformer
from shapely.geometry import Polygon, mapping, shape
from shapely.ops import transform, unary_union
from shapely.validation import make_valid

from asuncion_mesh.config import PROCESSED_ROOT, REPO_ROOT, UTM_21S, WGS84
from asuncion_mesh.geo.names import normalize_name, names_match
from asuncion_mesh.ingest.common import ManifestStore, log, sha256_file

CLUSTERS_YAML = REPO_ROOT / "data" / "clusters.yaml"
ANCHOR_BUFFER_M = 1000
AVENUE_BUFFER_M = 300

TO_UTM = Transformer.from_crs(WGS84, UTM_21S, always_xy=True).transform
TO_WGS = Transformer.from_crs(UTM_21S, WGS84, always_xy=True).transform


def to_utm_valid(geom_wgs):
    """Project to UTM 21S and repair invalid rings (OSM/INE boundary artifacts)."""
    geom = transform(TO_UTM, geom_wgs)
    return geom if geom.is_valid else make_valid(geom)


def _load_geojsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return out


def load_polygons_by_name() -> dict[str, dict]:
    """name -> feature from neighborhood + INE + OSM boundary layers."""
    out: dict[str, dict] = {}
    for path in (
        PROCESSED_ROOT / "neighborhoods.geojsonl",
        PROCESSED_ROOT / "ine_boundaries.geojsonl",
        PROCESSED_ROOT / "boundaries.geojsonl",
    ):
        for feature in _load_geojsonl(path):
            name = feature.get("properties", {}).get("name")
            if name and feature.get("geometry"):
                out.setdefault(normalize_name(name), feature)
    return out


def match_avenues(avenue_names: list[str], roads: list[dict]) -> tuple[list[dict], list[str]]:
    """Match avenue names against roads.geojsonl name containment (documented:
    containment is road-name-contains-query so 'Av. Aviadores del Chaco'
    matches query 'Aviadores del Chaco')."""
    matched, matched_keys = [], set()
    for query in avenue_names:
        nq = normalize_name(query)
        for road in roads:
            name = road.get("properties", {}).get("name") or ""
            if not name:
                continue
            nr = normalize_name(name)
            if (nq and (nq in nr or nr in nq)) and id(road) not in matched_keys:
                matched.append(road)
                matched_keys.add(id(road))
    return matched, [q for q in avenue_names if not any(
        normalize_name(q) in normalize_name(r.get("properties", {}).get("name") or "") or
        normalize_name(r.get("properties", {}).get("name") or "") in normalize_name(q)
        for r in matched
    )]


def build_cluster(entry: dict, polys: dict[str, dict], anchors: list[dict], roads: list[dict]) -> dict:
    name = entry["name"]
    parts, sources, unresolved = [], [], []
    buffer_m = entry.get("buffer_m", 1500)

    if entry.get("bbox"):
        xmin, ymin, xmax, ymax = entry["bbox"]
        geom_wgs = Polygon([(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xmin, ymin)])
        sources.append("bbox_override")
    else:
        for anchor_name in entry.get("anchors", []):
            hit = next((a for a in anchors if names_match(anchor_name, a["name"])), None)
            if hit:
                pt_utm = transform(TO_UTM, shape(hit["geometry"]))
                parts.append(pt_utm.buffer(ANCHOR_BUFFER_M))
                sources.append(f"anchor:{hit['name']}")
            else:
                unresolved.append(f"anchor:{anchor_name}")
        for barrio_name in entry.get("barrios", []):
            hit = next((f for n, f in polys.items() if names_match(barrio_name, f["properties"].get("name"))), None)
            if hit:
                parts.append(to_utm_valid(shape(hit["geometry"])))
                sources.append(f"barrio:{hit['properties']['name']}")
            else:
                unresolved.append(f"barrio:{barrio_name}")
        matched_roads, unresolved_avenues = match_avenues(entry.get("avenues", []), roads)
        for road in matched_roads:
            line = to_utm_valid(shape(road["geometry"]))
            parts.append(line.buffer(AVENUE_BUFFER_M))
            sources.append(f"avenue:{road['properties']['name']}")
        unresolved.extend(f"avenue:{u}" for u in unresolved_avenues)

    if parts:
        union = unary_union(parts)
        union = union.simplify(25.0)
        geom_wgs = transform(TO_WGS, union)
    elif not entry.get("bbox"):
        geom_wgs = Polygon()

    area_km2 = 0.0
    if geom_wgs and not geom_wgs.is_empty:
        area_km2 = transform(TO_UTM, geom_wgs).area / 1e6
    return {
        "type": "Feature",
        "geometry": mapping(geom_wgs) if geom_wgs and not geom_wgs.is_empty else None,
        "properties": {
            "name": name,
            "provenance": "constructed",
            "component_sources": sources,
            "unresolved": unresolved,
            "area_km2": round(area_km2, 3),
            "buffer_m": buffer_m,
            "source": "constructed from INE/OSM boundaries + Overture anchors + OSM roads",
        },
    }


def run(config_path: Path = CLUSTERS_YAML) -> dict:
    started = time.time()
    config = yaml.safe_load(config_path.read_text())
    polys = load_polygons_by_name()
    anchors = [
        {"name": f["properties"]["name"], "geometry": f["geometry"]}
        for f in _load_geojsonl(PROCESSED_ROOT / "commercial_anchors.geojsonl")
    ]
    # also allow non-mall anchors (e.g. UNA campus) from tech ecosystem
    for f in _load_geojsonl(PROCESSED_ROOT / "tech_ecosystem.geojsonl"):
        eco = f["properties"]["eco_class"]
        if eco in ("university", "software_company", "coworking"):
            anchors.append({"name": f["properties"]["name"], "geometry": f["geometry"]})
    roads = _load_geojsonl(PROCESSED_ROOT / "roads.geojsonl")
    log(f"inputs: {len(polys)} boundary polys, {len(anchors)} anchors, {len(roads)} roads")

    features = [build_cluster(entry, polys, anchors, roads) for entry in config["clusters"]]
    fc = {"type": "FeatureCollection", "features": features}
    out_path = PROCESSED_ROOT / "economic_clusters.geojson"
    out_path.write_text(json.dumps(fc, ensure_ascii=False))
    unresolved_total = sorted({u for f in features for u in f["properties"]["unresolved"]})
    manifest = ManifestStore()
    manifest.update(
        "economic_clusters",
        source=f"{config_path.name} + boundaries + anchors + roads",
        generated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        sha256=sha256_file(out_path),
        bytes=out_path.stat().st_size,
        featurecount=len(features),
        license="derived — constructed geometry",
        unresolved=unresolved_total,
        status="ok",
    )
    log(f"clusters: {[f['properties']['name'] for f in features]}")
    log(f"unresolved: {unresolved_total}")
    return {"count": len(features), "unresolved": unresolved_total,
            "duration_s": round(time.time() - started, 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Build economic clusters")
    parser.add_argument("--config", default=str(CLUSTERS_YAML))
    args = parser.parse_args()
    run(Path(args.config))


if __name__ == "__main__":
    main()
