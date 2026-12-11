"""Scenario CRUD routes (no run execution stubs — persistence only)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from asuncion_mesh.models import Scenario, ScenarioCreate, ScenarioUpdate
from asuncion_mesh.store import MeshStore

router = APIRouter()


def _store() -> MeshStore:
    from asuncion_mesh.main import get_store

    return get_store()


@router.get("/projects/{project_id}/scenarios", response_model=list[Scenario])
def list_scenarios(project_id: str) -> list[Scenario]:
    if _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    return _store().list_scenarios(project_id)


@router.post("/projects/{project_id}/scenarios", response_model=Scenario, status_code=201)
def create_scenario(project_id: str, payload: ScenarioCreate) -> Scenario:
    scenario = _store().create_scenario(project_id, payload)
    if scenario is None:
        raise HTTPException(status_code=404, detail="project not found")
    return scenario


@router.get("/scenarios/{scenario_id}", response_model=Scenario)
def get_scenario(scenario_id: str) -> Scenario:
    scenario = _store().get_scenario(scenario_id)
    if scenario is None:
        raise HTTPException(status_code=404, detail="scenario not found")
    return scenario


@router.patch("/scenarios/{scenario_id}", response_model=Scenario)
def update_scenario(scenario_id: str, payload: ScenarioUpdate) -> Scenario:
    scenario = _store().update_scenario(scenario_id, payload)
    if scenario is None:
        raise HTTPException(status_code=404, detail="scenario not found")
    return scenario


@router.delete("/scenarios/{scenario_id}", status_code=204)
def delete_scenario(scenario_id: str) -> None:
    if not _store().delete_scenario(scenario_id):
        raise HTTPException(status_code=404, detail="scenario not found")
