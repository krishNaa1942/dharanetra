import asyncio
import json
import logging
import ssl
from datetime import datetime, timezone

import aiomqtt

from app.config import settings
from app.database import SessionLocal
from app.services.mqtt_handlers import process_operations_message, process_sensor_message

logger = logging.getLogger("dharanetra.mqtt")

BASE_RETRY_SECONDS = 5.0
MAX_RETRY_SECONDS = 60.0
SENSORS_TOPIC = f"{settings.mqtt_topic_prefix}/+/sensors"
OPERATIONS_TOPIC = f"{settings.mqtt_topic_prefix}/+/operations"

_status = {
    "connected": False,
    "broker": f"{settings.mqtt_broker}:{settings.mqtt_port}",
    "tls": settings.mqtt_tls,
    "last_connected": None,
    "last_disconnected": None,
    "messages_seen": 0,
}


class MqttConfigError(Exception):
    pass


def mqtt_status() -> dict:
    return dict(_status)


def _build_tls_context() -> ssl.SSLContext | None:
    if not settings.mqtt_tls:
        return None
    if not settings.mqtt_ca_cert:
        raise MqttConfigError(
            "MQTT TLS is enabled but mqtt_ca_cert is not set. "
            "Point it at the broker CA (PEM) or disable mqtt_tls."
        )
    context = ssl.create_default_context(cafile=settings.mqtt_ca_cert)
    if settings.mqtt_client_cert and settings.mqtt_client_key:
        context.load_cert_chain(settings.mqtt_client_cert, settings.mqtt_client_key)
    elif settings.mqtt_client_cert or settings.mqtt_client_key:
        raise MqttConfigError("Provide both mqtt_client_cert and mqtt_client_key (or neither).")
    logger.info("MQTT TLS enabled (CA: %s)", settings.mqtt_ca_cert)
    return context


def _facility_name_from_topic(topic: str) -> str:
    return topic.split("/")[1]


def _client_kwargs() -> dict:
    kwargs: dict = {
        "hostname": settings.mqtt_broker,
        "port": settings.mqtt_port,
        "keepalive": settings.mqtt_keepalive,
        "tls_context": _build_tls_context(),
    }
    if settings.mqtt_username:
        kwargs["username"] = settings.mqtt_username
        kwargs["password"] = settings.mqtt_password
    return kwargs


def _handle_message(topic: str, payload: bytes) -> None:
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("Skipping unparseable MQTT message on %s: %s", topic, exc)
        return
    with SessionLocal() as db:
        if topic.endswith("/sensors"):
            process_sensor_message(db, _facility_name_from_topic(topic), parsed)
        elif topic.endswith("/operations"):
            process_operations_message(db, _facility_name_from_topic(topic), parsed)


async def _listen_once() -> None:
    _status["connected"] = False
    _status["last_disconnected"] = datetime.now(timezone.utc).isoformat()
    async with aiomqtt.Client(**_client_kwargs()) as client:
        _status["connected"] = True
        _status["last_connected"] = datetime.now(timezone.utc).isoformat()
        logger.info(
            "MQTT connected to %s:%s%s",
            settings.mqtt_broker,
            settings.mqtt_port,
            " (TLS)" if settings.mqtt_tls else "",
        )
        await client.subscribe(SENSORS_TOPIC)
        await client.subscribe(OPERATIONS_TOPIC)
        async for message in client.messages:
            topic = str(message.topic)
            if not topic.startswith(f"{settings.mqtt_topic_prefix}/"):
                continue
            _status["messages_seen"] += 1
            _handle_message(topic, message.payload)


async def mqtt_watchdog() -> None:
    retry = BASE_RETRY_SECONDS
    while True:
        try:
            await _listen_once()
            retry = BASE_RETRY_SECONDS
        except asyncio.CancelledError:
            raise
        except MqttConfigError as exc:
            logger.error("MQTT misconfigured: %s (watchdog paused)", exc)
            await asyncio.sleep(MAX_RETRY_SECONDS)
        except Exception:
            logger.warning(
                "MQTT connection to %s:%s lost or unavailable; retrying in %.0fs",
                settings.mqtt_broker,
                settings.mqtt_port,
                retry,
                exc_info=True,
            )
            await asyncio.sleep(retry)
            retry = min(retry * 2, MAX_RETRY_SECONDS)