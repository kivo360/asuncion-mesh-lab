"""Pydantic v2 domain models and create/update payloads."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

DEFAULT_NODE_PARAMS: dict[str, float] = {
    # Documented defaults for a rooftop 5 GHz mesh relay.
    "frequencyMHz": 5800.0,  # 5.8 GHz ISM band
    "txPowerDbm": 24.0,  # typical regulatory EIRP headroom for 802.11ac
    "antennaGainDbi": 20.0,  # typical 5 GHz dish/sector gain
    "azimuthDeg": 0.0,
    "beamwidthDeg": 360.0,  # omni until configured
    "rxSensitivityDbm": -75.0,  # receiver sensitivity at target MCS
    "channelBandwidthMHz": 20.0,
    "powerWatts": 8.0,  # average draw incl. router + radio
    "batteryWh": 0.0,
    "solarWatts": 0.0,
    "hardwareFailureProb": 0.01,  # rough annualized hardware failure estimate
    "costUsd": 150.0,  # rough equipment cost estimate
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class NodeType(StrEnum):
    ROOFTOP_RELAY = "rooftop_relay"
    FREESTANDING_TOWER = "freestanding_tower"
    WIFI_AP = "wifi_ap"
    LORA_GATEWAY = "lora_gateway"
    INTERNET_GATEWAY = "internet_gateway"
    SOLAR_REPEATER = "solar_repeater"
    BATTERY_ROUTER = "battery_router"

    @classmethod
    def _missing_(cls, value: object) -> NodeType | None:
        # web client uses kebab-case ('rooftop-relay'); accept it at the boundary
        if isinstance(value, str):
            normalized = value.replace("-", "_")
            if normalized != value:
                return cls(normalized)
        return None


class Project(BaseModel):
    id: str
    name: str
    note: str = ""
    created_at: str
    updated_at: str
    config: dict[str, Any] = Field(default_factory=dict)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    note: str = ""
    config: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    note: str | None = None
    config: dict[str, Any] | None = None


class NodeParams(BaseModel):
    frequencyMHz: float = Field(default=DEFAULT_NODE_PARAMS["frequencyMHz"], gt=0.1, le=100000.0)
    txPowerDbm: float = Field(default=DEFAULT_NODE_PARAMS["txPowerDbm"], ge=-10.0, le=60.0)
    antennaGainDbi: float = DEFAULT_NODE_PARAMS["antennaGainDbi"]
    azimuthDeg: float = DEFAULT_NODE_PARAMS["azimuthDeg"]
    beamwidthDeg: float = Field(default=DEFAULT_NODE_PARAMS["beamwidthDeg"], gt=0.0, le=360.0)
    rxSensitivityDbm: float = DEFAULT_NODE_PARAMS["rxSensitivityDbm"]
    channelBandwidthMHz: float = Field(default=DEFAULT_NODE_PARAMS["channelBandwidthMHz"], gt=0.0)
    powerWatts: float = Field(default=DEFAULT_NODE_PARAMS["powerWatts"], ge=0.0)
    batteryWh: float = Field(default=DEFAULT_NODE_PARAMS["batteryWh"], ge=0.0)
    solarWatts: float = Field(default=DEFAULT_NODE_PARAMS["solarWatts"], ge=0.0)
    hardwareFailureProb: float = Field(
        default=DEFAULT_NODE_PARAMS["hardwareFailureProb"], ge=0.0, le=1.0
    )
    costUsd: float = Field(default=DEFAULT_NODE_PARAMS["costUsd"], ge=0.0)


class Node(BaseModel):
    id: str
    project_id: str
    name: str
    type: NodeType
    lat: float
    lon: float
    elevation_m: float | None = None
    mast_height_m: float | None = None
    params: NodeParams
    created_at: str
    updated_at: str


class NodeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    type: NodeType
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    elevation_m: float | None = None
    mast_height_m: float | None = None
    params: NodeParams = Field(default_factory=NodeParams)


class NodeUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    elevation_m: float | None = None
    mast_height_m: float | None = None
    params: NodeParams | None = None


class ScenarioKind(StrEnum):
    NORMAL = "normal"
    RELAY_FAILURE = "relay_failure"
    RANDOM_FAILURES = "random_failures"
    POWER_OUTAGE = "power_outage"
    GATEWAY_FAILURE = "gateway_failure"
    WEATHER_DEGRADED = "weather_degraded"


class Scenario(BaseModel):
    id: str
    project_id: str
    name: str
    kind: ScenarioKind
    config: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None
    results: dict[str, Any] | None = None
    created_at: str


class ScenarioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: ScenarioKind
    config: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None


class ScenarioUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    kind: ScenarioKind | None = None
    config: dict[str, Any] | None = None
    seed: int | None = None
    results: dict[str, Any] | None = None


class HardwareProfile(BaseModel):
    id: str
    name: str
    category: str
    vendor: str = ""
    source_url: str = ""
    verified: bool = False
    specs: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float | None = None
    created_at: str


class HardwareProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    category: str
    vendor: str = ""
    source_url: str = ""
    specs: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float | None = Field(default=None, ge=0.0)
    verified: bool = False


class RunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class Run(BaseModel):
    id: str
    scenario_id: str
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None
    status: RunStatus
    created_at: str


class RunCreate(BaseModel):
    scenario_id: str
    kind: str
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None



