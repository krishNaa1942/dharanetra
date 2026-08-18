import subprocess

import pytest
from fastapi.testclient import TestClient

import app.services.mqtt_subscriber as mqtt_module
import app.services.verification as verification_module
from app.services.model_retrain import maybe_auto_retrain
from app.services.metrics import registry


def test_health_includes_ops_slices(client: TestClient) -> None:
    payload = client.get("/api/health").json()
    assert payload["status"] == "ok"
    assert payload["database"] is True
    assert payload["version"]
    assert payload["uptime_seconds"] >= 0
    assert payload["model_version"] is None or payload["model_version"].startswith("gradient_boosting")
    assert payload["retention"]["enabled"] is True
    assert "mqtt" in payload
    assert {"connected", "broker", "tls"} <= set(payload["mqtt"].keys())
    assert "auto_retrain" in payload


def test_metrics_exposition_format_and_counters(client: TestClient) -> None:
    health_key = (
        "dharanetra_http_requests_total",
        (("method", "GET"), ("route", "/api/facilities"), ("status", "2xx")),
    )
    before = registry._counters.get(health_key, 0)  # noqa: SLF001
    assert client.get("/api/facilities").status_code == 200
    response = client.get("/api/health/metrics")
    body = response.text
    assert response.headers["content-type"].startswith("text/plain")
    assert "# TYPE dharanetra_http_requests_total counter" in body
    assert 'dharanetra_http_requests_total{method="GET",route="/api/facilities",status="2xx"} ' in body
    assert "# TYPE dharanetra_uptime_seconds gauge" in body
    assert "dharanetra_uptime_seconds " in body
    after = registry._counters.get(health_key, 0)  # noqa: SLF001
    assert after == before + 1


def _make_ca(tmp_path) -> str:
    key = tmp_path / "ca.key"
    cert = tmp_path / "ca.pem"
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "rsa:2048",
            "-keyout", str(key), "-out", str(cert), "-days", "1",
            "-nodes", "-subj", "/CN=dharanetra-test-ca",
        ],
        check=True,
        capture_output=True,
    )
    return str(cert)


def test_mqtt_tls_context_built_from_ca(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    ca_file = _make_ca(tmp_path)

    class FakeSettings:
        mqtt_tls = True
        mqtt_ca_cert = ca_file
        mqtt_client_cert = ""
        mqtt_client_key = ""

    monkeypatch.setattr(mqtt_module, "settings", FakeSettings())
    context = mqtt_module._build_tls_context()
    assert context is not None
    assert context.verify_mode.name == "CERT_REQUIRED"


def test_mqtt_tls_missing_ca_raises(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSettings:
        mqtt_tls = True
        mqtt_ca_cert = ""

    monkeypatch.setattr(mqtt_module, "settings", FakeSettings())
    with pytest.raises(mqtt_module.MqttConfigError):
        mqtt_module._build_tls_context()


def test_mqtt_tls_disabled_returns_none(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    class FakeSettings:
        mqtt_tls = False

    monkeypatch.setattr(mqtt_module, "settings", FakeSettings())
    assert mqtt_module._build_tls_context() is None


def test_mqtt_watchdog_pauses_on_misconfig(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    calls = {"errors": 0, "sleeps": 0}

    async def fake_listen():
        raise mqtt_module.MqttConfigError("bad TLS")

    async def fake_sleep(seconds):
        calls["sleeps"] += 1
        raise asyncio.CancelledError

    monkeypatch.setattr(mqtt_module, "_listen_once", fake_listen)
    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(mqtt_module.mqtt_watchdog())
    assert calls["sleeps"] >= 1


def test_auto_retrain_skips_when_healthy(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.services.model_retrain as retrain_module

    calls = []

    def healthy(db, facility_id, hours=168, limit=500):
        return {"summary": {"water_demand": {"status": "OK"}, "cooling_load": {"status": "OK"}}}

    monkeypatch.setattr(verification_module, "forecast_accuracy", healthy)
    monkeypatch.setattr(retrain_module, "retrain", lambda db: calls.append("retrain"))

    from app.database import SessionLocal

    with SessionLocal() as db:
        result = maybe_auto_retrain(db)
    assert result is None
    assert calls == []


def test_auto_retrain_triggers_on_drift(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.services.model_retrain as retrain_module

    def drifted(db, facility_id, hours=168, limit=500):
        return {"summary": {"water_demand": {"status": "DRIFT"}, "cooling_load": {"status": "OK"}}}

    retrained = {"model_version": "gradient_boosting-v9", "promoted": True, "reason": "drift"}
    monkeypatch.setattr(verification_module, "forecast_accuracy", drifted)
    monkeypatch.setattr(retrain_module, "retrain", lambda db: retrained)
    monkeypatch.setattr(retrain_module, "_trained_within_hours", lambda db, hours: False)

    from app.database import SessionLocal

    with SessionLocal() as db:
        result = maybe_auto_retrain(db)
    assert result == retrained