"""Project CRUD routes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from asuncion_mesh.models import Project, ProjectCreate, ProjectUpdate
from asuncion_mesh.store import MeshStore

router = APIRouter()


def _store() -> MeshStore:
    from asuncion_mesh.main import get_store

    return get_store()


@router.get("/projects", response_model=list[Project])
def list_projects() -> list[Project]:
    return _store().list_projects()


@router.post("/projects", response_model=Project, status_code=201)
def create_project(payload: ProjectCreate) -> Project:
    return _store().create_project(payload)


@router.get("/projects/{project_id}", response_model=Project)
def get_project(project_id: str) -> Project:
    project = _store().get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.patch("/projects/{project_id}", response_model=Project)
def update_project(project_id: str, payload: ProjectUpdate) -> Project:
    project = _store().update_project(project_id, payload)
    if project is None:
        raise HTTPException(status_code=404, detail="project not found")
    return project


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: str) -> None:
    if not _store().delete_project(project_id):
        raise HTTPException(status_code=404, detail="project not found")
