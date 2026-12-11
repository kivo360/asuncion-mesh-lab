"""Geographic routes: AOI, search, building inspector with relay suitability."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse

from asuncion_mesh import config

router = APIRouter()

BOUNDARIES_FILE = "boundaries.geojsonl"


def boundaries_path() -> Path:
    return Path(config.PROCESSED_ROOT) / BOUNDARIES_FILE


def _read_boundaries() -> list[dict[str, Any]]:
    path = boundaries_path()
    if not path.exists():
        return []
    features: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue  # malformed line: skip, never fail the endpoint
            if record.get("type") == "Feature":
                features.append(record)
    return features


@router.get("/aoi")
def get_aoi() -> dict[str, Any]:
    boundary = None
    for feature in _read_boundaries():
        if feature.get("properties", {}).get("kind") == "city":
            boundary = feature
            break
        boundary = boundary or feature
    geojson: dict[str, Any] | None = None
    if boundary is not None:
        geojson = {
            "type": "FeatureCollection",
            "features": [boundary],
        }
    return {
        "bbox": list(config.AOI_BBOX),
        "center": list(config.CITY_CENTER),
        "boundary": geojson,
    }


@router.get("/search")
def search(q: str = Query(min_length=1)) -> list[dict[str, Any]]:
    needle = q.strip().lower()
    if not needle:
        return []
    hits: list[dict[str, Any]] = []
    for feature in _read_boundaries():
        name = str(feature.get("properties", {}).get("name", ""))
        if name.lower().startswith(needle) or needle in name.lower():
            hits.append(
                {
                    "source": "boundaries",
                    "id": feature.get("properties", {}).get("id", name),
                    "name": name,
                    "kind": feature.get("properties", {}).get("kind", "barrio"),
                    "bbox": feature.get("bbox"),
                }
            )
            if len(hits) >= 8:
                return hits
    parquet = Path(config.BUILDINGS_PARQUET)
    if parquet.exists() and len(hits) < 8:
        try:
            import duckdb

            rows = duckdb.sql(
                "SELECT id, name, height FROM read_parquet(?) "
                "WHERE lower(name) LIKE ? LIMIT ?",
                [str(parquet), f"%{needle}%", 8 - len(hits)],
            ).fetchall()
            for building_id, name, height in rows:
                hits.append(
                    {
                        "source": "buildings",
                        "id": str(building_id),
                        "name": name,
                        "kind": "building",
                        "height_m": height,
                    }
                )
        except Exception:  # noqa: BLE001 - search must stay 404-safe on data problems
            pass
    return hits


def _terrain_height(lon: float, lat: float) -> float | None:
    tif = Path(config.TERRAIN_TIF)
    if not tif.exists():
        return None
    try:
        import rasterio

        with rasterio.open(tif) as src:
            sample = src.sample([(lon, lat)])
            value = next(iter(sample))[0]
            if src.nodata is not None and value == src.nodata:
                return None
            return float(value)
    except Exception:  # noqa: BLE001 - degraded terrain data must not break inspection
        return None


def _relay_suitability(
    height_m: float | None,
    height_known: bool,
    area_m2: float | None,
    building_class: str | None,
) -> dict[str, Any]:
    """Heuristic relay suitability score 0-100. Honest about what is estimated."""
    score = 0
    reasons: list[str] = []
    if height_known:
        if height_m is None:
            # Observed flag present but the value is missing: fall back honestly.
            height_m = 6.0
            reasons.append("height flag observed but value missing (default estimate)")
        # ~60 points available from height: taller rooftops see further.
        score += min(60.0, max(0.0, (height_m - 3.0) / 12.0 * 60.0))
        reasons.append(f"height measured: {height_m:.1f}m")
    else:
        height_m = height_m if height_m is not None else 6.0
        score += min(30.0, max(0.0, (height_m - 3.0) / 9.0 * 30.0))
        reasons.append("height unknown (default estimate)")

    if area_m2 is not None:
        score += 20.0 if area_m2 >= 100 else 10.0
        reasons.append(f"footprint area: {area_m2:.0f} m²")
    else:
        reasons.append("footprint area unknown")

    if building_class:
        if building_class in ("residential", "apartments", "house", "commercial"):
            score += 10.0
            reasons.append(f"class '{building_class}' typically offers usable roof access")
        elif building_class in ("shed", "garage", "carport"):
            reasons.append(f"class '{building_class}' rarely suitable for a relay")
        else:
            reasons.append(f"class '{building_class}': no suitability rule applied")
    else:
        reasons.append("building class unknown")

    # Roof flatness is not derivable from current data: apply its weight neutrally.
    score += 10.0
    reasons.append("roof flatness unknown (neutral weight)")

    return {"score": round(min(100.0, score), 1), "reasons": reasons}


@router.get("/buildings/{building_id}")
def get_building(building_id: str) -> dict[str, Any]:
    parquet = Path(config.BUILDINGS_PARQUET)
    if not parquet.exists():
        raise HTTPException(status_code=404, detail="building data not available")
    attrs: dict[str, Any] | None = None
    geometry: dict[str, Any] | None = None
    try:
        import duckdb

        con = duckdb.connect()
        try:
            columns = [
                desc[0] for desc in con.execute(
                    "SELECT * EXCLUDE (geometry), ST_AsGeoJSON(geometry) AS geometry_json "
                    "FROM read_parquet(?) LIMIT 0",
                    [str(parquet)],
                ).description
            ]
            row = con.execute(
                "SELECT * EXCLUDE (geometry), ST_AsGeoJSON(geometry) AS geometry_json "
                "FROM read_parquet(?) WHERE id = ? LIMIT 1",
                [str(parquet), building_id],
            ).fetchone()
        finally:
            con.close()
        if row is not None:
            record = dict(zip(columns, row))
            geometry_json = record.pop("geometry_json", None)
            attrs = record
            if geometry_json:
                geometry = json.loads(geometry_json)
    except Exception as exc:  # noqa: BLE001 - report data problems honestly, not 500 noise
        raise HTTPException(status_code=503, detail=f"building query failed: {exc}") from exc
    if attrs is None:
        raise HTTPException(status_code=404, detail="building not found")

    height = attrs.get("height")
    height_known = bool(attrs.get("height_source") in ("observed", "lidar")) or attrs.get(
        "height_is_measured"
    ) is True
    lon = attrs.get("lon") if attrs.get("lon") is not None else attrs.get("centroid_lon")
    lat = attrs.get("lat") if attrs.get("lat") is not None else attrs.get("centroid_lat")
    ground_elev = (
        _terrain_height(float(lon), float(lat)) if lon is not None and lat is not None else None
    )
    suitability = _relay_suitability(
        float(height) if height is not None else None,
        height_known,
        float(attrs["area"]) if attrs.get("area") is not None else None,
        attrs.get("class"),
    )
    return {
        "id": building_id,
        "attributes": attrs,
        "geometry": geometry,
        "groundElev": ground_elev,
        "relaySuitability": suitability,
    }


# ---------------------------------------------------------------------------
# Greater Asunción regional expansion endpoints (tiered AOI, ecosystem,
# anchors, clusters, priority zones, coverage). All fail-soft 404 when the
# underlying artifact has not been generated yet.
# ---------------------------------------------------------------------------

REGIONAL_GEOJSONL = {
    "neighborhoods": "neighborhoods.geojsonl",
    "anchors": "commercial_anchors.geojsonl",
}
REGIONAL_FC = {
    "clusters": "economic_clusters.geojson",
    "priority-zones": "priority_zones.geojson",
}
EXPORT_FILES = {
    "priority_zones": "priority_zones.geojson",
    "neighborhoods": "neighborhoods.geojsonl",
    "commercial_anchors": "commercial_anchors.geojsonl",
    "economic_clusters": "economic_clusters.geojson",
    "building_density.parquet": "building_density.parquet",
    "geographic_coverage_report.json": "geographic_coverage_report.json",
}
ECO_CLASSES = {
    "software_company", "coworking", "incubator", "university", "research",
    "tech_park", "event_venue", "mall", "hotel", "office", "commercial", "other",
}


def _fc_geojsonl(name: str) -> dict[str, Any]:
    path = Path(config.PROCESSED_ROOT) / REGIONAL_GEOJSONL[name]
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{name} not generated yet: {path.name} missing")
    features: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                features.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {"type": "FeatureCollection", "features": features}


def _fc_geojson(name: str, filename: str) -> dict[str, Any]:
    path = Path(config.PROCESSED_ROOT) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{name} not generated yet: {filename} missing")
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail=f"{filename} unreadable: {exc}") from exc


@router.get("/geo/tiers")
def get_tiers() -> dict[str, Any]:
    return {"bboxes": config.TIER_BBOXES, "policy": config.TIER_POLICIES}


@router.get("/geo/neighborhoods")
def get_neighborhoods() -> dict[str, Any]:
    return _fc_geojsonl("neighborhoods")


@router.get("/geo/anchors")
def get_anchors() -> dict[str, Any]:
    return _fc_geojsonl("anchors")


@router.get("/geo/clusters")
def get_clusters() -> dict[str, Any]:
    return _fc_geojson("clusters", REGIONAL_FC["clusters"])


@router.get("/geo/priority-zones")
def get_priority_zones() -> dict[str, Any]:
    return _fc_geojson("priority-zones", REGIONAL_FC["priority-zones"])


@router.get("/geo/eco")
def get_ecosystem(
    eco_class: str | None = Query(default=None),
    bbox: str | None = Query(default=None, description="lon_min,lat_min,lon_max,lat_max"),
) -> dict[str, Any]:
    path = Path(config.PROCESSED_ROOT) / "tech_ecosystem.geojsonl"
    if not path.exists():
        raise HTTPException(status_code=404, detail="tech_ecosystem not generated yet")
    features = []
    counts: dict[str, int] = {}
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                feature = json.loads(line)
            except json.JSONDecodeError:
                continue
            props = feature.get("properties", {})
            klass = props.get("eco_class")
            counts[klass] = counts.get(klass, 0) + 1
            if eco_class and klass != eco_class:
                continue
            if bbox:
                try:
                    xmin, ymin, xmax, ymax = (float(v) for v in bbox.split(","))
                except ValueError:
                    raise HTTPException(status_code=422, detail="bbox must be lon_min,lat_min,lon_max,lat_max")
                coords = feature.get("geometry", {}).get("coordinates", [None, None])
                if not (xmin <= coords[0] <= xmax and ymin <= coords[1] <= ymax):
                    continue
            features.append(feature)
    if eco_class and eco_class not in ECO_CLASSES:
        raise HTTPException(status_code=422, detail=f"unknown eco_class {eco_class}; valid: {sorted(ECO_CLASSES)}")
    return {
        "type": "FeatureCollection",
        "features": features[:5000],
        "summary": {"counts": counts, "returned": min(len(features), 5000), "cap": 5000},
    }


@router.get("/geo/completeness")
def get_completeness() -> dict[str, Any]:
    path = Path(config.PROCESSED_ROOT) / "geographic_coverage_report.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="geographic_coverage_report.json not generated yet")
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=503, detail=f"coverage report unreadable: {exc}") from exc


@router.get("/geo/export/{name}")
def export_geo(name: str) -> FileResponse:
    if name == "metropolitan_extent":
        xmin, ymin, xmax, ymax = config.REGION_BBOX
        feature = {
            "type": "Feature",
            "geometry": {
                "type": "Polygon",
                "coordinates": [[
                    [xmin, ymin], [xmax, ymin], [xmax, ymax], [xmin, ymax], [xmin, ymin],
                ]],
            },
            "properties": {
                "name": "Greater Asunción metropolitan extent",
                "bbox": list(config.REGION_BBOX),
                "provenance": "config-defined REGION_BBOX",
            },
        }
        payload = json.dumps({"type": "FeatureCollection", "features": [feature]})
        return Response(
            content=payload,
            media_type="application/geo+json",
            headers={"Content-Disposition": 'attachment; filename="metropolitan_extent.geojson"'},
        )
    filename = EXPORT_FILES.get(name)
    if filename is None:
        raise HTTPException(status_code=404, detail=f"unknown export {name}; valid: {sorted(EXPORT_FILES)}")
    path = Path(config.PROCESSED_ROOT) / filename
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"export {name} not generated yet: {filename} missing")
    return FileResponse(
        path,
        media_type="application/geo+json" if filename.endswith(("geojson", "geojsonl")) else "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
