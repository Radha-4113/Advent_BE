from datetime import datetime
from enum import Enum

from sqlalchemy import JSON, Boolean, DateTime, Enum as SqlEnum, Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class ChamberPowerStatus(str, Enum):
    ON = "ON"
    OFF = "OFF"


class ChamberRuntimeStatus(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    STOPPED = "STOPPED"
    RESTART_REQUIRED = "RESTART_REQUIRED"


class StageDecision(str, Enum):
    CONTINUE = "CONTINUE"
    EXTEND_HEATING = "EXTEND_HEATING"
    RESTART_REQUIRED = "RESTART_REQUIRED"


class Chamber(Base):
    __tablename__ = "chambers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    runtime_status: Mapped[ChamberRuntimeStatus] = mapped_column(SqlEnum(ChamberRuntimeStatus), default=ChamberRuntimeStatus.IDLE)
    power_status: Mapped[ChamberPowerStatus] = mapped_column(SqlEnum(ChamberPowerStatus), default=ChamberPowerStatus.ON)

    active_cycle_id: Mapped[int | None] = mapped_column(ForeignKey("cycle_runs.id"), nullable=True)
    last_temperature_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    active_cycle = relationship("CycleRun", foreign_keys=[active_cycle_id], post_update=True)


class CycleRun(Base):
    __tablename__ = "cycle_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    chamber_id: Mapped[int] = mapped_column(ForeignKey("chambers.id"), index=True)
    status: Mapped[ChamberRuntimeStatus] = mapped_column(SqlEnum(ChamberRuntimeStatus), default=ChamberRuntimeStatus.RUNNING)
    stage_name: Mapped[str] = mapped_column(String(50), default="HEATING")

    stage_started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    cycle_started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, default=0)
    remaining_seconds: Mapped[int] = mapped_column(Integer, default=0)
    added_compensation_seconds: Mapped[int] = mapped_column(Integer, default=0)

    stage_plan: Mapped[dict] = mapped_column(JSON)


class TelemetryLog(Base):
    __tablename__ = "telemetry_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chamber_id: Mapped[int] = mapped_column(ForeignKey("chambers.id"), index=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    temperature_c: Mapped[float] = mapped_column(Float)
    power_status: Mapped[ChamberPowerStatus] = mapped_column(SqlEnum(ChamberPowerStatus))
    stage_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    cycle_run_id: Mapped[int | None] = mapped_column(ForeignKey("cycle_runs.id"), nullable=True)


class OutageEvent(Base):
    __tablename__ = "outage_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    chamber_id: Mapped[int] = mapped_column(ForeignKey("chambers.id"), index=True)
    cycle_run_id: Mapped[int | None] = mapped_column(ForeignKey("cycle_runs.id"), nullable=True)
    outage_started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    outage_ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    outage_duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    temp_before_outage_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    temp_after_restore_c: Mapped[float | None] = mapped_column(Float, nullable=True)
    temperature_drop_c: Mapped[float | None] = mapped_column(Float, nullable=True)

    stage_name: Mapped[str | None] = mapped_column(String(50), nullable=True)
    elapsed_stage_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    decision: Mapped[StageDecision | None] = mapped_column(SqlEnum(StageDecision), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(String(250), nullable=True)
    extra_heating_seconds: Mapped[int] = mapped_column(Integer, default=0)

    resolved: Mapped[bool] = mapped_column(Boolean, default=False)
