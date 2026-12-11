"""SQLite persistence for projects, nodes, scenarios, hardware, and runs."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from pathlib import Path

from asuncion_mesh import config
from asuncion_mesh.models import (
    HardwareProfile,
    HardwareProfileCreate,
    Node,
    NodeCreate,
    NodeParams,
    NodeUpdate,
    Project,
    ProjectCreate,
    ProjectUpdate,
    Run,
    RunCreate,
    RunStatus,
    Scenario,
    ScenarioCreate,
    ScenarioUpdate,
    utc_now_iso,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    type TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    elevation_m REAL,
    mast_height_m REAL,
    params_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scenarios (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    config_json TEXT NOT NULL DEFAULT '{}',
    seed INTEGER,
    results_json TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hardware (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    vendor TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    verified INTEGER NOT NULL DEFAULT 0,
    specs_json TEXT NOT NULL DEFAULT '{}',
    cost_usd REAL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL REFERENCES scenarios(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    params_json TEXT NOT NULL DEFAULT '{}',
    seed INTEGER,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def short_id() -> str:
    return uuid.uuid4().hex[:12]


def db_path() -> Path:
    return Path(os.environ.get("MESH_DB_PATH", str(config.DEFAULT_DB_PATH)))


def _row_project(row: sqlite3.Row) -> Project:
    return Project(
        id=row["id"],
        name=row["name"],
        note=row["note"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        config=json.loads(row["config_json"]),
    )


def _row_node(row: sqlite3.Row) -> Node:
    return Node(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        type=row["type"],
        lat=row["lat"],
        lon=row["lon"],
        elevation_m=row["elevation_m"],
        mast_height_m=row["mast_height_m"],
        params=NodeParams(**json.loads(row["params_json"])),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _row_scenario(row: sqlite3.Row) -> Scenario:
    return Scenario(
        id=row["id"],
        project_id=row["project_id"],
        name=row["name"],
        kind=row["kind"],
        config=json.loads(row["config_json"]),
        seed=row["seed"],
        results=json.loads(row["results_json"]) if row["results_json"] else None,
        created_at=row["created_at"],
    )


def _row_hardware(row: sqlite3.Row) -> HardwareProfile:
    return HardwareProfile(
        id=row["id"],
        name=row["name"],
        category=row["category"],
        vendor=row["vendor"],
        source_url=row["source_url"],
        verified=bool(row["verified"]),
        specs=json.loads(row["specs_json"]),
        cost_usd=row["cost_usd"],
        created_at=row["created_at"],
    )


def _row_run(row: sqlite3.Row) -> Run:
    return Run(
        id=row["id"],
        scenario_id=row["scenario_id"],
        kind=row["kind"],
        params=json.loads(row["params_json"]),
        seed=row["seed"],
        status=RunStatus(row["status"]),
        created_at=row["created_at"],
    )


class MeshStore:
    """Thread-safe SQLite store. All timestamps UTC ISO; ids are short uuid4 hex."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path if path is not None else db_path()
        if self._path.parent != Path(""):
            self._path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(
            self._path, check_same_thread=False, timeout=30
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._lock:
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> MeshStore:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # -- projects ---------------------------------------------------------
    def create_project(self, payload: ProjectCreate) -> Project:
        now = utc_now_iso()
        project = Project(
            id=short_id(), name=payload.name, note=payload.note,
            created_at=now, updated_at=now, config=dict(payload.config),
        )
        with self._lock:
            self._conn.execute(
                "INSERT INTO projects (id, name, note, created_at, updated_at, config_json) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    project.id, project.name, project.note, project.created_at,
                    project.updated_at, json.dumps(project.config),
                ),
            )
            self._conn.commit()
        return project

    def get_project(self, project_id: str) -> Project | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM projects WHERE id = ?", (project_id,)
            ).fetchone()
        return _row_project(row) if row else None

    def list_projects(self) -> list[Project]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM projects ORDER BY created_at").fetchall()
        return [_row_project(row) for row in rows]

    def update_project(self, project_id: str, payload: ProjectUpdate) -> Project | None:
        current = self.get_project(project_id)
        if current is None:
            return None
        # Immutable update semantics: build a new record from the old one.
        updated = current.model_copy(
            update={
                "name": payload.name if payload.name is not None else current.name,
                "note": payload.note if payload.note is not None else current.note,
                "config": payload.config if payload.config is not None else current.config,
                "updated_at": utc_now_iso(),
            }
        )
        with self._lock:
            self._conn.execute(
                "UPDATE projects SET name = ?, note = ?, updated_at = ?, config_json = ? "
                "WHERE id = ?",
                (updated.name, updated.note, updated.updated_at, json.dumps(updated.config), project_id),
            )
            self._conn.commit()
        return updated

    def delete_project(self, project_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            self._conn.commit()
        return cursor.rowcount > 0

    # -- nodes ------------------------------------------------------------
    def create_node(self, project_id: str, payload: NodeCreate) -> Node | None:
        if self.get_project(project_id) is None:
            return None
        now = utc_now_iso()
        node = Node(
            id=short_id(), project_id=project_id, name=payload.name, type=payload.type,
            lat=payload.lat, lon=payload.lon, elevation_m=payload.elevation_m,
            mast_height_m=payload.mast_height_m, params=payload.params,
            created_at=now, updated_at=now,
        )
        with self._lock:
            self._conn.execute(
                "INSERT INTO nodes (id, project_id, name, type, lat, lon, elevation_m, "
                "mast_height_m, params_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    node.id, node.project_id, node.name, node.type.value, node.lat, node.lon,
                    node.elevation_m, node.mast_height_m, node.params.model_dump_json(),
                    node.created_at, node.updated_at,
                ),
            )
            self._conn.commit()
        return node

    def get_node(self, node_id: str) -> Node | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM nodes WHERE id = ?", (node_id,)).fetchone()
        return _row_node(row) if row else None

    def list_nodes(self, project_id: str) -> list[Node]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM nodes WHERE project_id = ? ORDER BY created_at", (project_id,)
            ).fetchall()
        return [_row_node(row) for row in rows]

    def update_node(self, node_id: str, payload: NodeUpdate) -> Node | None:
        current = self.get_node(node_id)
        if current is None:
            return None
        updates: dict = {
            key: value
            for key, value in {
                "name": payload.name,
                "lat": payload.lat,
                "lon": payload.lon,
                "elevation_m": payload.elevation_m,
                "mast_height_m": payload.mast_height_m,
                "params": payload.params,
            }.items()
            if value is not None
        }
        updates["updated_at"] = utc_now_iso()
        updated = current.model_copy(update=updates)
        with self._lock:
            self._conn.execute(
                "UPDATE nodes SET name = ?, lat = ?, lon = ?, elevation_m = ?, "
                "mast_height_m = ?, params_json = ?, updated_at = ? WHERE id = ?",
                (
                    updated.name, updated.lat, updated.lon, updated.elevation_m,
                    updated.mast_height_m, updated.params.model_dump_json(),
                    updated.updated_at, node_id,
                ),
            )
            self._conn.commit()
        return updated

    def delete_node(self, node_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM nodes WHERE id = ?", (node_id,))
            self._conn.commit()
        return cursor.rowcount > 0

    # -- scenarios --------------------------------------------------------
    def create_scenario(self, project_id: str, payload: ScenarioCreate) -> Scenario | None:
        if self.get_project(project_id) is None:
            return None
        scenario = Scenario(
            id=short_id(), project_id=project_id, name=payload.name, kind=payload.kind,
            config=dict(payload.config), seed=payload.seed, results=None,
            created_at=utc_now_iso(),
        )
        with self._lock:
            self._conn.execute(
                "INSERT INTO scenarios (id, project_id, name, kind, config_json, seed, "
                "results_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    scenario.id, scenario.project_id, scenario.name, scenario.kind.value,
                    json.dumps(scenario.config), scenario.seed, None, scenario.created_at,
                ),
            )
            self._conn.commit()
        return scenario

    def get_scenario(self, scenario_id: str) -> Scenario | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM scenarios WHERE id = ?", (scenario_id,)
            ).fetchone()
        return _row_scenario(row) if row else None

    def list_scenarios(self, project_id: str) -> list[Scenario]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM scenarios WHERE project_id = ? ORDER BY created_at", (project_id,)
            ).fetchall()
        return [_row_scenario(row) for row in rows]

    def update_scenario(self, scenario_id: str, payload: ScenarioUpdate) -> Scenario | None:
        current = self.get_scenario(scenario_id)
        if current is None:
            return None
        updated = current.model_copy(
            update={
                key: value
                for key, value in {
                    "name": payload.name,
                    "kind": payload.kind,
                    "config": payload.config,
                    "seed": payload.seed,
                    "results": payload.results,
                }.items()
                if value is not None
            }
        )
        with self._lock:
            self._conn.execute(
                "UPDATE scenarios SET name = ?, kind = ?, config_json = ?, seed = ?, "
                "results_json = ? WHERE id = ?",
                (
                    updated.name, updated.kind.value, json.dumps(updated.config),
                    updated.seed,
                    json.dumps(updated.results) if updated.results is not None else None,
                    scenario_id,
                ),
            )
            self._conn.commit()
        return updated

    def delete_scenario(self, scenario_id: str) -> bool:
        with self._lock:
            cursor = self._conn.execute("DELETE FROM scenarios WHERE id = ?", (scenario_id,))
            self._conn.commit()
        return cursor.rowcount > 0

    # -- hardware ---------------------------------------------------------
    def upsert_hardware(self, profile: HardwareProfile) -> HardwareProfile:
        with self._lock:
            self._conn.execute(
                "INSERT INTO hardware (id, name, category, vendor, source_url, verified, "
                "specs_json, cost_usd, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, "
                "category = excluded.category, vendor = excluded.vendor, "
                "source_url = excluded.source_url, verified = excluded.verified, "
                "specs_json = excluded.specs_json, cost_usd = excluded.cost_usd",
                (
                    profile.id, profile.name, profile.category, profile.vendor,
                    profile.source_url, int(profile.verified), json.dumps(profile.specs),
                    profile.cost_usd, profile.created_at,
                ),
            )
            self._conn.commit()
        return profile

    def create_hardware(self, payload: HardwareProfileCreate) -> HardwareProfile:
        profile = HardwareProfile(
            id=short_id(), name=payload.name, category=payload.category,
            vendor=payload.vendor, source_url=payload.source_url,
            verified=payload.verified,
            specs=dict(payload.specs), cost_usd=payload.cost_usd,
            created_at=utc_now_iso(),
        )
        return self.upsert_hardware(profile)

    def get_hardware(self, hardware_id: str) -> HardwareProfile | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM hardware WHERE id = ?", (hardware_id,)
            ).fetchone()
        return _row_hardware(row) if row else None

    def list_hardware(self) -> list[HardwareProfile]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM hardware ORDER BY category, name"
            ).fetchall()
        return [_row_hardware(row) for row in rows]

    # -- runs -------------------------------------------------------------
    def create_run(self, payload: RunCreate) -> Run | None:
        if self.get_scenario(payload.scenario_id) is None:
            return None
        run = Run(
            id=short_id(), scenario_id=payload.scenario_id, kind=payload.kind,
            params=dict(payload.params), seed=payload.seed, status=RunStatus.PENDING,
            created_at=utc_now_iso(),
        )
        with self._lock:
            self._conn.execute(
                "INSERT INTO runs (id, scenario_id, kind, params_json, seed, status, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    run.id, run.scenario_id, run.kind, json.dumps(run.params), run.seed,
                    run.status.value, run.created_at,
                ),
            )
            self._conn.commit()
        return run

    def get_run(self, run_id: str) -> Run | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        return _row_run(row) if row else None

    def set_run_status(self, run_id: str, status: RunStatus) -> Run | None:
        with self._lock:
            self._conn.execute("UPDATE runs SET status = ? WHERE id = ?", (status.value, run_id))
            self._conn.commit()
        return self.get_run(run_id)

    def counts(self) -> dict[str, int]:
        with self._lock:
            projects = self._conn.execute("SELECT COUNT(*) AS n FROM projects").fetchone()["n"]
            nodes = self._conn.execute("SELECT COUNT(*) AS n FROM nodes").fetchone()["n"]
        return {"projects": projects, "nodes": nodes}
