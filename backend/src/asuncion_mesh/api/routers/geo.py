"""Geographic routes: AOI, search, building inspector with relay suitability."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Query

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
