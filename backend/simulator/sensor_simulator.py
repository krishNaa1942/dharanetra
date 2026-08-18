import argparse
import json
import sys
import time

import httpx
import paho.mqtt.client as mqtt

from simulator.generator import Generator
from simulator.scenarios import SCENARIOS

DEFAULT_FACILITY = "DC-HYD-01"
DEFAULT_LOCATION = "Hyderabad"
TOPIC_PREFIX = "dharanetra"


def _rest_client(
    api_url: str, name: str = DEFAULT_FACILITY, location: str = DEFAULT_LOCATION
) -> tuple[httpx.Client | None, int | None]:
    if not api_url:
        return None, None
    client = httpx.Client(base_url=api_url)
    response = client.post(
        "/api/facilities",
        json={"name": name, "location": location, "cooling_capacity_mw": 100.0},
    )
    response.raise_for_status()
    facility_id = response.json()["id"]
    return client, facility_id


def _control_client(control_url: str, facility_id: int) -> httpx.Client | None:
    if not control_url:
        return None
    client = httpx.Client(base_url=control_url)
    client.post("/api/simulator/control", json={"facility_id": facility_id, "scenario": "NORMAL"})
    return client


def _rest_post(rest_client: httpx.Client, path: str, payload: dict, retries: int = 3) -> None:
    """POST with short retries; a down API must not kill the feed loop."""
    for attempt in range(retries):
        try:
            response = rest_client.post(path, json=payload)
            if response.status_code < 500:
                response.raise_for_status()
                return
        except httpx.HTTPError:
            pass
        time.sleep(1.5 * (attempt + 1))
    print(json.dumps({"rest_retry_exhausted": {"path": path}}), flush=True)


def _rest_get_json(rest_client: httpx.Client, path: str, retries: int = 3) -> dict | None:
    """GET with short retries; returns None when the API stays unreachable."""
    for attempt in range(retries):
        try:
            response = rest_client.get(path)
            if response.status_code < 500:
                response.raise_for_status()
                return response.json()
        except httpx.HTTPError:
            pass
        time.sleep(1.5 * (attempt + 1))
    return None


def _mqtt_client(broker: str, port: int) -> mqtt.Client:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    try:
        client.connect(broker, port)
    except Exception as exc:
        raise SystemExit(
            f"Could not reach MQTT broker at {broker}:{port} ({exc}). "
            "Start it with `docker compose -f infrastructure/docker-compose.yml up -d` "
            "or use `--transport rest`."
        ) from exc
    client.loop_start()
    return client


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Dharanetra simulated sensor feed")
    parser.add_argument("--scenario", choices=sorted(SCENARIOS), default="NORMAL")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--steps", type=int, default=0, help="steps to emit; 0 = run until interrupted")
    parser.add_argument("--facility", default=DEFAULT_FACILITY)
    parser.add_argument(
        "--facility-location",
        default=DEFAULT_LOCATION,
        help="location label registered with the API (name = --facility)",
    )
    parser.add_argument("--transport", choices=["rest", "mqtt"], default="rest")
    parser.add_argument("--api-url", default=None, help="FastAPI base URL for --transport rest")
    parser.add_argument("--broker", default="localhost", help="MQTT broker host for --transport mqtt")
    parser.add_argument("--port", type=int, default=1883, help="MQTT broker port for --transport mqtt")
    parser.add_argument(
        "--control-url",
        default=None,
        help="FastAPI base URL whose /api/simulator/control scenario is followed live",
    )
    args = parser.parse_args(argv)

    generator = Generator(SCENARIOS[args.scenario])
    rest_client, facility_id = _rest_client(args.api_url, args.facility, args.facility_location)
    control_client = _control_client(args.control_url, facility_id or 1)
    mqtt_client = _mqtt_client(args.broker, args.port) if args.transport == "mqtt" else None
    sensor_topic = f"{TOPIC_PREFIX}/{args.facility}/sensors"
    operations_topic = f"{TOPIC_PREFIX}/{args.facility}/operations"
    active_scenario = args.scenario

    published = 0
    try:
        while args.steps == 0 or published < args.steps:
            if control_client is not None:
                control = _rest_get_json(
                    control_client, f"/api/simulator/control?facility_id={facility_id or 1}"
                )
                if control is not None and control["scenario"] != active_scenario:
                    active_scenario = control["scenario"]
                    generator.scenario = SCENARIOS[control["scenario"]]
                    print(json.dumps({"control": {"scenario_changed_to": control["scenario"]}}), flush=True)
            step = generator.step()
            sensor = dict(step["sensor"], facility_id=facility_id)
            operations = dict(
                step["operations"],
                facility_id=facility_id,
                ambient_temperature=step["context"]["ambient_temperature"],
                humidity=step["context"]["humidity"],
            )
            if mqtt_client is not None:
                mqtt_client.publish(sensor_topic, json.dumps(step["sensor"]))
                mqtt_client.publish(operations_topic, json.dumps(step["operations"]))
            elif rest_client is not None:
                _rest_post(rest_client, "/api/sensors", sensor)
                _rest_post(rest_client, "/api/operations", operations)
            print(
                json.dumps(
                    {"sensor": sensor, "operations": operations, "scenario": step["scenario"]},
                    default=str,
                ),
                flush=True,
            )
            published += 1
            if args.steps == 0 or published < args.steps:
                time.sleep(max(0.1, args.interval))
    except KeyboardInterrupt:
        pass
    finally:
        if mqtt_client is not None:
            mqtt_client.loop_stop()
            mqtt_client.disconnect()
        if rest_client is not None:
            rest_client.close()
        if control_client is not None:
            control_client.close()

    print(
        json.dumps(
            {
                "published_steps": published,
                "scenario": active_scenario,
                "facility": args.facility,
                "transport": args.transport,
            }
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())