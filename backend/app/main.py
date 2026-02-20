from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import Base, SessionLocal, engine, get_db
from .models import Chamber, ChamberRuntimeStatus, OutageEvent, TelemetryLog
from .mqtt_client import MqttIngestClient, process_ingest
from .schemas import (
    ChamberActionResponse,
    ChamberStatusResponse,
    CycleStartRequest,
    OutageResponse,
    TelemetryIngestPayload,
    TelemetryLogResponse,
)
from .services import (
    get_active_cycle,
    get_open_outage,
    pause_cycle,
    resume_cycle,
    seed_chambers,
    start_cycle,
    stop_cycle,
    update_cycle_timers,
)

app = FastAPI(title=settings.app_name)
mqtt_client = MqttIngestClient()


@app.on_event("startup")
def startup_event() -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_chambers(db, settings.configured_chambers)
    mqtt_client.start()


@app.on_event("shutdown")
def shutdown_event() -> None:
    mqtt_client.stop()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/telemetry", status_code=202)
def ingest_telemetry(payload: TelemetryIngestPayload, db: Session = Depends(get_db)) -> dict[str, str]:
    process_ingest(db, payload)
    return {"message": "accepted"}


@app.get("/api/chambers", response_model=list[ChamberStatusResponse])
def get_chambers(db: Session = Depends(get_db)) -> list[ChamberStatusResponse]:
    chambers = db.scalars(select(Chamber).order_by(Chamber.id)).all()
    response: list[ChamberStatusResponse] = []
    now = datetime.utcnow()
    for chamber in chambers:
        cycle = get_active_cycle(db, chamber)
        if cycle and chamber.runtime_status == ChamberRuntimeStatus.RUNNING:
            update_cycle_timers(cycle, now)
            db.commit()
        response.append(
            ChamberStatusResponse(
                chamber_id=chamber.id,
                name=chamber.name,
                runtime_status=chamber.runtime_status,
                power_status=chamber.power_status,
                temperature_c=chamber.last_temperature_c,
                stage_name=cycle.stage_name if cycle else None,
                cycle_run_id=cycle.id if cycle else None,
                cycle_started_at=cycle.cycle_started_at if cycle else None,
                elapsed_seconds=cycle.elapsed_seconds if cycle else None,
                remaining_seconds=cycle.remaining_seconds if cycle else None,
                outage_active=get_open_outage(db, chamber.id) is not None,
            )
        )
    return response


@app.post("/api/chambers/{chamber_id}/cycles/start", response_model=ChamberActionResponse)
def api_start_cycle(chamber_id: int, body: CycleStartRequest, db: Session = Depends(get_db)) -> ChamberActionResponse:
    chamber = db.get(Chamber, chamber_id)
    if not chamber:
        raise HTTPException(status_code=404, detail="Chamber not found")

    if chamber.active_cycle_id is not None:
        raise HTTPException(status_code=400, detail="Cycle already running")

    start_cycle(db, chamber, [stage.model_dump() for stage in body.stages])
    return ChamberActionResponse(chamber_id=chamber_id, status=chamber.runtime_status, message="Cycle started")


@app.post("/api/chambers/{chamber_id}/cycles/stop", response_model=ChamberActionResponse)
def api_stop_cycle(chamber_id: int, db: Session = Depends(get_db)) -> ChamberActionResponse:
    chamber = db.get(Chamber, chamber_id)
    if not chamber:
        raise HTTPException(status_code=404, detail="Chamber not found")

    stop_cycle(db, chamber)
    return ChamberActionResponse(chamber_id=chamber_id, status=chamber.runtime_status, message="Cycle stopped")


@app.post("/api/chambers/{chamber_id}/cycles/pause", response_model=ChamberActionResponse)
def api_pause_cycle(chamber_id: int, db: Session = Depends(get_db)) -> ChamberActionResponse:
    chamber = db.get(Chamber, chamber_id)
    if not chamber:
        raise HTTPException(status_code=404, detail="Chamber not found")

    pause_cycle(db, chamber)
    return ChamberActionResponse(chamber_id=chamber_id, status=chamber.runtime_status, message="Cycle paused")


@app.post("/api/chambers/{chamber_id}/cycles/resume", response_model=ChamberActionResponse)
def api_resume_cycle(chamber_id: int, db: Session = Depends(get_db)) -> ChamberActionResponse:
    chamber = db.get(Chamber, chamber_id)
    if not chamber:
        raise HTTPException(status_code=404, detail="Chamber not found")

    resume_cycle(db, chamber)
    return ChamberActionResponse(chamber_id=chamber_id, status=chamber.runtime_status, message="Cycle resumed")


@app.get("/api/chambers/{chamber_id}/logs", response_model=list[TelemetryLogResponse])
def get_logs(chamber_id: int, limit: int = Query(default=200, le=2000), db: Session = Depends(get_db)) -> list[TelemetryLogResponse]:
    rows = db.scalars(
        select(TelemetryLog)
        .where(TelemetryLog.chamber_id == chamber_id)
        .order_by(TelemetryLog.timestamp.desc())
        .limit(limit)
    ).all()
    return [
        TelemetryLogResponse(
            timestamp=row.timestamp,
            chamber_id=row.chamber_id,
            temperature_c=row.temperature_c,
            power_status=row.power_status,
            stage_name=row.stage_name,
        )
        for row in rows
    ]


@app.get("/api/chambers/{chamber_id}/outages", response_model=list[OutageResponse])
def get_outages(chamber_id: int, db: Session = Depends(get_db)) -> list[OutageResponse]:
    rows = db.scalars(
        select(OutageEvent).where(OutageEvent.chamber_id == chamber_id).order_by(OutageEvent.outage_started_at.desc())
    ).all()
    return [
        OutageResponse(
            id=row.id,
            chamber_id=row.chamber_id,
            outage_started_at=row.outage_started_at,
            outage_ended_at=row.outage_ended_at,
            outage_duration_seconds=row.outage_duration_seconds,
            temp_before_outage_c=row.temp_before_outage_c,
            temp_after_restore_c=row.temp_after_restore_c,
            temperature_drop_c=row.temperature_drop_c,
            stage_name=row.stage_name,
            elapsed_stage_seconds=row.elapsed_stage_seconds,
            decision=row.decision,
            decision_reason=row.decision_reason,
            extra_heating_seconds=row.extra_heating_seconds,
            resolved=row.resolved,
        )
        for row in rows
    ]
