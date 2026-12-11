"""Node CRUD routes under /api/projects/{pid}/nodes."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from asuncion_mesh.models import Node, NodeCreate, NodeUpdate
from asuncion_mesh.store import MeshStore

router = APIRouter()


def _store() -> MeshStore:
    from asuncion_mesh.main import get_store

    return get_store()


@router.post(
    "/projects/{project_id}/nodes", response_model=Node, status_code=status.HTTP_201_CREATED
)
def create_node(project_id: str, payload: NodeCreate) -> Node:
    node = _store().create_node(project_id, payload)
    if node is None:
        raise HTTPException(status_code=404, detail="project not found")
    return node


@router.get("/projects/{project_id}/nodes", response_model=list[Node])
def list_project_nodes(project_id: str) -> list[Node]:
    if _store().get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="project not found")
    return _store().list_nodes(project_id)


@router.get("/projects/{project_id}/nodes/{node_id}", response_model=Node)
def get_node_in_project(project_id: str, node_id: str) -> Node:
    node = _store().get_node(node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status_code=404, detail="node not found")
    return node


@router.delete("/projects/{project_id}/nodes/{node_id}", status_code=204)
def delete_node_in_project(project_id: str, node_id: str) -> None:
    node = _store().get_node(node_id)
    if node is None or node.project_id != project_id:
        raise HTTPException(status_code=404, detail="node not found")
    _store().delete_node(node_id)
