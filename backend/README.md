# Transformer Drying Chamber Backend (Demo)

Python backend for a **smart monitoring and cycle management** demo.

## What this demo supports
- Real-time telemetry ingest from ESP32 (`temperature_c`, `power_status`, `chamber_id`) via:
  - REST: `POST /api/telemetry`
  - MQTT: subscribe to `advent/demo/chamber/+/telemetry`
- Chamber cycle controls:
  - Start / Pause / Resume / Stop
- Stage-aware cycle progression (Heating, Vacuum Heating, Cooling)
- Power outage tracking + prediction decision after restoration:
  - `CONTINUE`
  - `EXTEND_HEATING`
  - `RESTART_REQUIRED`
- Local persistence using SQLite
- Dashboard-friendly APIs for chamber status, logs, and outage reports

## Tech
- FastAPI
- SQLAlchemy ORM
- SQLite (demo local DB)
- Paho MQTT client

## Quick start
```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

## Telemetry payload format
### REST
`POST /api/telemetry`
```json
{
  "chamber_id": 1,
  "temperature_c": 82.4,
  "power_status": "ON",
  "timestamp": "2026-02-20T10:12:00Z"
}
```

### MQTT
Topic: `advent/demo/chamber/1/telemetry`
Payload (same JSON as above)

## Core API routes
- `GET /api/chambers` → current state for all configured chambers
- `POST /api/chambers/{chamber_id}/cycles/start`
- `POST /api/chambers/{chamber_id}/cycles/pause`
- `POST /api/chambers/{chamber_id}/cycles/resume`
- `POST /api/chambers/{chamber_id}/cycles/stop`
- `GET /api/chambers/{chamber_id}/logs`
- `GET /api/chambers/{chamber_id}/outages`

## Prediction logic (simple + explainable)
When power returns:
1. Calculate outage duration.
2. Calculate temperature drop (`temp_before_outage - temp_after_restore`).
3. Check stage tolerance (`HEATING`, `VACUUM_HEATING`, `COOLING`).
4. Decide:
   - Small drop + short outage -> `CONTINUE`
   - Moderate drop -> `EXTEND_HEATING` (adds compensation seconds)
   - Large drop -> `RESTART_REQUIRED`

This is intentionally deterministic for a factory demo and can later be replaced by a data-driven ML model.

## Scaling from 1 chamber (demo) to 4 chambers (production)
- Set `CONFIGURED_CHAMBERS=4`
- Keep same API contracts
- Keep single backend instance, each chamber independent by `chamber_id`
- For real deployment, move DB from SQLite to PostgreSQL by only changing `DATABASE_URL`
- Continue using MQTT topics with chamber identifiers from both ESP32 units

## Suggested ESP32 mapping (future-ready)
- ESP32-A publishes chamber 1 and 2 topics
- ESP32-B publishes chamber 3 and 4 topics
- Example topic format: `advent/site1/chamber/{chamber_id}/telemetry`
