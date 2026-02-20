from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from .models import ChamberPowerStatus, ChamberRuntimeStatus, StageDecision


class StageDefinition(BaseModel):
    name: str
    target_temp_c: float
    duration_hours: float


class CycleStartRequest(BaseModel):
    stages: list[StageDefinition] = Field(
        default_factory=lambda: [
            StageDefinition(name="HEATING", target_temp_c=80, duration_hours=12),
            StageDefinition(name="VACUUM_HEATING", target_temp_c=90, duration_hours=24),
            StageDefinition(name="COOLING", target_temp_c=40, duration_hours=6),
        ]
    )


class ChamberActionResponse(BaseModel):
    chamber_id: int
    status: ChamberRuntimeStatus
    message: str


class TelemetryIngestPayload(BaseModel):
    chamber_id: int
    timestamp: datetime | None = None
    temperature_c: float
    power_status: Literal["ON", "OFF"]


class ChamberStatusResponse(BaseModel):
    chamber_id: int
    name: str
    runtime_status: ChamberRuntimeStatus
    power_status: ChamberPowerStatus
    temperature_c: float | None
    stage_name: str | None
    cycle_run_id: int | None
    cycle_started_at: datetime | None
    elapsed_seconds: int | None
    remaining_seconds: int | None
    outage_active: bool


class OutageResponse(BaseModel):
    id: int
    chamber_id: int
    outage_started_at: datetime
    outage_ended_at: datetime | None
    outage_duration_seconds: int | None
    temp_before_outage_c: float | None
    temp_after_restore_c: float | None
    temperature_drop_c: float | None
    stage_name: str | None
    elapsed_stage_seconds: int | None
    decision: StageDecision | None
    decision_reason: str | None
    extra_heating_seconds: int
    resolved: bool


class TelemetryLogResponse(BaseModel):
    timestamp: datetime
    chamber_id: int
    temperature_c: float
    power_status: ChamberPowerStatus
    stage_name: str | None
