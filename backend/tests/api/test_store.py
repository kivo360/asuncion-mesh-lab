"""Store-level tests: CRUD roundtrips, update immutability, cascade, validators."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from asuncion_mesh.models import (
    NodeCreate,
    NodeParams,
    NodeUpdate,
    ProjectCreate,
    ProjectUpdate,
    ScenarioCreate,
)
from asuncion_mesh.store import MeshStore


def test_project_crud_roundtrip(store: MeshStore) -> None:
    created = store.create_project(ProjectCreate(name="capitol", config={"budget": 5000}))
    fetched = store.get_project(created.id)
    assert fetched is not None
    assert fetched.name == "capitol"
    assert fetched.config == {"budget": 5000}
    assert fetched.created_at == fetched.updated_at
    assert fetched.created_at.endswith("+00:00")

    updated = store.update_project(created.id, ProjectUpdate(name="capital district"))
    assert updated is not None and updated.name == "capital district"
    assert store.get_project(created.id).name == "capital district"
    assert store.delete_project(created.id)
    assert store.get_project(created.id) is None


def test_node_crud_roundtrip_and_defaults(store: MeshStore) -> None:
    project = store.create_project(ProjectCreate(name="p"))
    node = store.create_node(
        project.id,
        NodeCreate(name="relay-1", type="rooftop_relay", lat=-25.28, lon=-57.63),
    )
    assert node is not None
    assert node.params.frequencyMHz == 5800.0
    assert node.params.hardwareFailureProb == 0.01
    listed = store.list_nodes(project.id)
    assert [n.id for n in listed] == [node.id]

    updated = store.update_node(node.id, NodeUpdate(mast_height_m=12.0))
    assert updated is not None and updated.mast_height_m == 12.0
    assert updated.updated_at >= updated.created_at


def test_scenario_roundtrip(store: MeshStore) -> None:
    project = store.create_project(ProjectCreate(name="p"))
    scenario = store.create_scenario(
        project.id, ScenarioCreate(name="outage", kind="power_outage", seed=42)
    )
    assert scenario is not None and scenario.seed == 42
    fetched = store.get_scenario(scenario.id)
    assert fetched is not None and fetched.kind == "power_outage"
    assert store.list_scenarios(project.id)[0].id == scenario.id
    assert store.delete_scenario(scenario.id)


def test_project_update_immutability(store: MeshStore) -> None:
    original_payload = ProjectCreate(name="original", config={"a": 1})
    project = store.create_project(original_payload)
    original_config_dict = {"a": 1}
    updates = ProjectUpdate(name="renamed", config=original_config_dict)
    store.update_project(project.id, updates)
    # payload dicts must be unchanged after the update round-trip
    assert original_config_dict == {"a": 1}
    assert original_payload.config == {"a": 1}
    fetched = store.get_project(project.id)
    assert fetched is not None
    fetched.config["a"] = 999
    assert fetched.config == {"a": 999}
    fresh = store.get_project(project.id)
    assert fresh is not None and fresh.config == {"a": 1}


def test_cascade_delete_nodes_on_project_delete(store: MeshStore) -> None:
    project = store.create_project(ProjectCreate(name="p"))
    node = store.create_node(
        project.id, NodeCreate(name="n", type="rooftop_relay", lat=-25.3, lon=-57.6)
    )
    assert node is not None
    store.delete_project(project.id)
    assert store.get_node(node.id) is None
    assert store.list_nodes(project.id) == []


def test_invalid_lat_rejected() -> None:
    with pytest.raises(ValidationError):
        NodeCreate(name="n", type="rooftop_relay", lat=95.0, lon=0.0)
    with pytest.raises(ValidationError):
        NodeParams(txPowerDbm=100.0)
    with pytest.raises(ValidationError):
        NodeParams(frequencyMHz=0.0)
    with pytest.raises(ValidationError):
        NodeParams(hardwareFailureProb=1.5)
    with pytest.raises(ValidationError):
        NodeCreate(name="n", type="weather_balloon", lat=0.0, lon=0.0)


def test_thread_safety_smoke(store: MeshStore) -> None:
    import threading

    project = store.create_project(ProjectCreate(name="p"))
    errors: list[Exception] = []

    def add_nodes(tag: int) -> None:
        try:
            for i in range(10):
                store.create_node(
                    project.id,
                    NodeCreate(name=f"{tag}-{i}", type="rooftop_relay", lat=1.0, lon=1.0),
                )
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=add_nodes, args=(tag,)) for tag in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    assert len(store.list_nodes(project.id)) == 40
