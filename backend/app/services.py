from __future__ import annotations

from datetime import datetime

from sqlalchemy import and_, desc, select
from sqlalchemy.orm import Session

from .models import (
    Chamber,
    ChamberPowerStatus,
    ChamberRuntimeStatus,
    CycleRun,
    OutageEvent,
    StageDecision,
    TelemetryLog,
)

STAGE_TOLERANCE_C = {
    "HEATING": 12.0,
    "VACUUM_HEATING": 8.0,
    "COOLING": 15.0,
}


def seed_chambers(db: Session, total_chambers: int) -> None:
    existing = db.scalar(select(Chamber.id).limit(1))
    if existing:
        return
    for idx in range(1, total_chambers + 1):
        db.add(Chamber(name=f"Chamber {idx}"))
    db.commit()


def get_active_cycle(db: Session, chamber: Chamber) -> CycleRun | None:
    if not chamber.active_cycle_id:
        return None
    return db.get(CycleRun, chamber.active_cycle_id)


def stage_elapsed_seconds(cycle: CycleRun, now: datetime) -> int:
    return max(int((now - cycle.stage_started_at).total_seconds()), 0)


def update_cycle_timers(cycle: CycleRun, now: datetime) -> None:
    total_elapsed = int((now - cycle.cycle_started_at).total_seconds()) + cycle.added_compensation_seconds
    cycle.elapsed_seconds = max(total_elapsed, 0)

    total_duration = int(sum(stage["duration_hours"] * 3600 for stage in cycle.stage_plan))
    cycle.remaining_seconds = max(total_duration - cycle.elapsed_seconds, 0)

    walk = 0
    for stage in cycle.stage_plan:
        stage_end = walk + int(stage["duration_hours"] * 3600)
        if cycle.elapsed_seconds < stage_end:
            if cycle.stage_name != stage["name"]:
                cycle.stage_name = stage["name"]
                cycle.stage_started_at = now
            break
        walk = stage_end


def start_cycle(db: Session, chamber: Chamber, stage_plan: list[dict]) -> CycleRun:
    cycle = CycleRun(
        chamber_id=chamber.id,
        stage_plan=stage_plan,
        cycle_started_at=datetime.utcnow(),
        stage_started_at=datetime.utcnow(),
        status=ChamberRuntimeStatus.RUNNING,
        stage_name=stage_plan[0]["name"],
        remaining_seconds=int(sum(stage["duration_hours"] * 3600 for stage in stage_plan)),
    )
    db.add(cycle)
    db.flush()

    chamber.active_cycle_id = cycle.id
    chamber.runtime_status = ChamberRuntimeStatus.RUNNING
    db.commit()
    db.refresh(cycle)
    return cycle


def stop_cycle(db: Session, chamber: Chamber) -> None:
    cycle = get_active_cycle(db, chamber)
    if cycle:
        cycle.status = ChamberRuntimeStatus.STOPPED
    chamber.active_cycle_id = None
    chamber.runtime_status = ChamberRuntimeStatus.STOPPED
    db.commit()


def pause_cycle(db: Session, chamber: Chamber) -> None:
    cycle = get_active_cycle(db, chamber)
    if cycle:
        cycle.status = ChamberRuntimeStatus.PAUSED
    chamber.runtime_status = ChamberRuntimeStatus.PAUSED
    db.commit()


def resume_cycle(db: Session, chamber: Chamber) -> None:
    cycle = get_active_cycle(db, chamber)
    if cycle:
        cycle.status = ChamberRuntimeStatus.RUNNING
    chamber.runtime_status = ChamberRuntimeStatus.RUNNING
    db.commit()


def create_telemetry_log(
    db: Session,
    chamber: Chamber,
    ts: datetime,
    temp_c: float,
    power_status: ChamberPowerStatus,
) -> TelemetryLog:
    cycle = get_active_cycle(db, chamber)
    stage = cycle.stage_name if cycle else None
    log = TelemetryLog(
        chamber_id=chamber.id,
        timestamp=ts,
        temperature_c=temp_c,
        power_status=power_status,
        stage_name=stage,
        cycle_run_id=cycle.id if cycle else None,
    )
    db.add(log)
    return log


def get_open_outage(db: Session, chamber_id: int) -> OutageEvent | None:
    stmt = (
        select(OutageEvent)
        .where(and_(OutageEvent.chamber_id == chamber_id, OutageEvent.resolved.is_(False)))
        .order_by(desc(OutageEvent.outage_started_at))
        .limit(1)
    )
    return db.scalar(stmt)


def handle_power_transition(db: Session, chamber: Chamber, timestamp: datetime, temperature_c: float) -> OutageEvent | None:
    cycle = get_active_cycle(db, chamber)
    open_outage = get_open_outage(db, chamber.id)

    if chamber.power_status == ChamberPowerStatus.ON and open_outage is None:
        return None

    if chamber.power_status == ChamberPowerStatus.OFF and open_outage:
        return open_outage

    if chamber.power_status == ChamberPowerStatus.OFF and open_outage is None:
        outage = OutageEvent(
            chamber_id=chamber.id,
            cycle_run_id=cycle.id if cycle else None,
            outage_started_at=timestamp,
            temp_before_outage_c=temperature_c,
            stage_name=cycle.stage_name if cycle else None,
            elapsed_stage_seconds=stage_elapsed_seconds(cycle, timestamp) if cycle else None,
            resolved=False,
        )
        db.add(outage)
        if cycle:
            cycle.status = ChamberRuntimeStatus.PAUSED
            chamber.runtime_status = ChamberRuntimeStatus.PAUSED
        db.commit()
        return outage

    if chamber.power_status == ChamberPowerStatus.ON and open_outage:
        open_outage.outage_ended_at = timestamp
        open_outage.outage_duration_seconds = int((timestamp - open_outage.outage_started_at).total_seconds())
        open_outage.temp_after_restore_c = temperature_c
        if open_outage.temp_before_outage_c is not None:
            open_outage.temperature_drop_c = max(open_outage.temp_before_outage_c - temperature_c, 0)

        decision, reason, extra_secs = evaluate_outage_decision(open_outage)
        open_outage.decision = decision
        open_outage.decision_reason = reason
        open_outage.extra_heating_seconds = extra_secs
        open_outage.resolved = True

        if cycle:
            if decision == StageDecision.RESTART_REQUIRED:
                cycle.status = ChamberRuntimeStatus.RESTART_REQUIRED
                chamber.runtime_status = ChamberRuntimeStatus.RESTART_REQUIRED
            else:
                cycle.added_compensation_seconds += extra_secs
                cycle.status = ChamberRuntimeStatus.RUNNING
                chamber.runtime_status = ChamberRuntimeStatus.RUNNING

        db.commit()
        return open_outage

    return None


def evaluate_outage_decision(outage: OutageEvent) -> tuple[StageDecision, str, int]:
    drop = outage.temperature_drop_c or 0
    stage = outage.stage_name or "HEATING"
    tolerance = STAGE_TOLERANCE_C.get(stage, 10.0)
    outage_secs = outage.outage_duration_seconds or 0

    if drop <= tolerance:
        if outage_secs <= 15 * 60:
            return StageDecision.CONTINUE, "Temperature drop within tolerance and outage short", 0

        extra = int((drop / max(tolerance, 1)) * 1800)
        return StageDecision.EXTEND_HEATING, "Within tolerance but outage duration requires compensation", extra

    if drop <= tolerance * 1.5 and stage in {"HEATING", "VACUUM_HEATING"}:
        extra = int((drop / max(tolerance, 1)) * 3600)
        return StageDecision.EXTEND_HEATING, "Temperature drop exceeded tolerance; extra heating required", extra

    return StageDecision.RESTART_REQUIRED, "Temperature drop too large for safe continuation", 0
