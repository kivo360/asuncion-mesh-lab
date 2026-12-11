"""Hardware catalog routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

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
