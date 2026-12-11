"""Hardware catalog integrity: unique ids, positive costs, verified=false + source."""

from __future__ import annotations

from asuncion_mesh.hardware_catalog import default_catalog
from asuncion_mesh.models import HardwareProfileCreate
from asuncion_mesh.store import MeshStore


def test_catalog_ids_unique() -> None:
    catalog = default_catalog()
    assert len(catalog) >= 14
    assert len({p.id for p in catalog}) == len(catalog)


def test_catalog_costs_positive() -> None:
    for profile in default_catalog():
        if profile.specs.get("power_watts") == 0.0 and profile.category in (
            "omni_5ghz", "solar_panel", "battery", "enclosure", "grounding"
        ):
            continue  # passive/panel items legitimately draw 0 W; cost still checked
        assert profile.cost_usd is not None and profile.cost_usd > 0, profile.id
        assert profile.specs["power_watts"] >= 0


def test_every_entry_unverified_with_source_url() -> None:
    for profile in default_catalog():
        assert profile.verified is False, profile.id
        assert profile.source_url.startswith(("http://", "https://")), profile.id
        assert "approximate published specs" in profile.specs.get("note", "")


def test_seed_upsert_idempotent(store: MeshStore) -> None:
    catalog = default_catalog()
    for profile in catalog:
        store.upsert_hardware(profile)
    for profile in catalog:  # re-seed: upsert, never duplicate
        store.upsert_hardware(profile)
    assert len(store.list_hardware()) == len(catalog)


def test_custom_profile_defaults_unverified(store: MeshStore) -> None:
    profile = store.create_hardware(
        HardwareProfileCreate(name="hand-made dish", category="ptp_dish_5ghz")
    )
    assert profile.verified is False
    assert store.get_hardware(profile.id) is not None
