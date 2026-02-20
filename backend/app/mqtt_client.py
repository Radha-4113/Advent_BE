from __future__ import annotations

import json
import logging
from datetime import datetime

import paho.mqtt.client as mqtt
from sqlalchemy.orm import Session

from .config import settings
from .database import SessionLocal
from .models import Chamber, ChamberPowerStatus, ChamberRuntimeStatus
from .schemas import TelemetryIngestPayload
from .services import create_telemetry_log, get_active_cycle, handle_power_transition, update_cycle_timers

logger = logging.getLogger(__name__)


class MqttIngestClient:
    def __init__(self) -> None:
        self.client = mqtt.Client(client_id=settings.mqtt_client_id, callback_api_version=mqtt.CallbackAPIVersion.VERSION2)
        self.client.on_connect = self._on_connect
        self.client.on_message = self._on_message

    def start(self) -> None:
        if not settings.mqtt_enabled:
            logger.info("MQTT disabled by configuration")
            return
        self.client.connect(settings.mqtt_host, settings.mqtt_port, keepalive=60)
        self.client.loop_start()
        logger.info("Connected to MQTT broker %s:%s", settings.mqtt_host, settings.mqtt_port)

    def stop(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

    def _on_connect(self, client: mqtt.Client, *_args) -> None:
        client.subscribe(settings.mqtt_topic_sensor)
        logger.info("Subscribed to topic %s", settings.mqtt_topic_sensor)

    def _on_message(self, _client: mqtt.Client, _userdata, msg: mqtt.MQTTMessage) -> None:
        try:
            payload = json.loads(msg.payload.decode())
            data = TelemetryIngestPayload(**payload)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Invalid MQTT message: %s", exc)
            return

        with SessionLocal() as db:
            process_ingest(db, data)


def process_ingest(db: Session, data: TelemetryIngestPayload) -> None:
    chamber = db.get(Chamber, data.chamber_id)
    if not chamber:
        logger.warning("Telemetry for unknown chamber id=%s", data.chamber_id)
        return

    now = data.timestamp or datetime.utcnow()
    chamber.last_temperature_c = data.temperature_c
    chamber.last_seen_at = now
    chamber.power_status = ChamberPowerStatus(data.power_status)

    cycle = get_active_cycle(db, chamber)
    if cycle and chamber.runtime_status == ChamberRuntimeStatus.RUNNING:
        update_cycle_timers(cycle, now)

    create_telemetry_log(db, chamber, now, data.temperature_c, chamber.power_status)
    handle_power_transition(db, chamber, now, data.temperature_c)
    db.commit()
