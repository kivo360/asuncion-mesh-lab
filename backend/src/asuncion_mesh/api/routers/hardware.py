"""Hardware catalog routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from asuncion_mesh.hardware_catalog import default_catalog
from asuncion_mesh.models import HardwareProfile, HardwareProfileCreate
from asuncion_mesh.store import MeshStore

router = APIRouter()


def _store() -> MeshStore:
    from asuncion_mesh.main import get_store

    return get_store()


@router.get("/hardware", response_model=list[HardwareProfile])
def list_hardware() -> list[HardwareProfile]:
    return _store().list_hardware()


@router.post("/hardware", response_model=HardwareProfile, status_code=201)
def create_custom_profile(payload: HardwareProfileCreate) -> HardwareProfile:
    return _store().create_hardware(payload)


class HardwareImportRow(BaseModel):
    """UI import row contract: power/gain/beamwidth flat, `verified` explicit."""

    name: str = Field(min_length=1, max_length=200)
    category: str
    cost_usd: float | None = Field(default=None, ge=0.0)
    power_watts: float | None = Field(default=None, ge=0.0)
    antenna_gain_dbi: float | None = None
    beamwidth_deg: float | None = None
    source_url: str = ""
    vendor: str = ""
    verified: bool = False


class HardwareImportRequest(BaseModel):
    rows: list[HardwareImportRow]


@router.post("/hardware/import", response_model=list[HardwareProfile],
             status_code=201)
def import_hardware(payload: HardwareImportRequest) -> list[HardwareProfile]:
    """Bulk import of UI-provided hardware rows. Flat power_watts /
    antenna_gain_dbi / beamwidth_deg are mapped into the stored `specs` dict
    (matching the seeded catalog layout); `verified` is stored top-level and
    defaults to False — imported rows are approximate until verified."""
    created = []
    for row in payload.rows:
        specs: dict[str, Any] = {"approximate": not row.verified}
        if row.power_watts is not None:
            specs["power_watts"] = row.power_watts
        if row.antenna_gain_dbi is not None:
            specs["antenna_gain_dbi"] = row.antenna_gain_dbi
        if row.beamwidth_deg is not None:
            specs["beamwidth_deg"] = row.beamwidth_deg
        specs["note"] = ("imported row; verified flag supplied by importer"
                         if row.verified else
                         "imported row, unverified — validate before procurement")
        profile = _store().create_hardware(HardwareProfileCreate(
            name=row.name, category=row.category, vendor=row.vendor,
            source_url=row.source_url, specs=specs, cost_usd=row.cost_usd,
            verified=row.verified))
        created.append(profile)
    return created


@router.get("/hardware/{hardware_id}", response_model=HardwareProfile)
def get_hardware(hardware_id: str) -> HardwareProfile:
    profile = _store().get_hardware(hardware_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="hardware profile not found")
    return profile


@router.post("/hardware/seed-defaults", response_model=list[HardwareProfile])
def seed_defaults() -> list[HardwareProfile]:
    """Idempotently insert the default catalog; re-seeding does not duplicate rows."""
    store = _store()
    for profile in default_catalog():
        store.upsert_hardware(profile)
    return store.list_hardware()
