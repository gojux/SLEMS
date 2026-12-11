"""End-to-end test of the SLEMS setup against a fresh Home Assistant.

Onboards Home Assistant, then runs the config flows of SLEMS through the REST
API the frontend uses: a form is filled with its defaults and the values
given for its step; a missing required value fails the test. After each
entry the integration must be loaded and the log free of errors.
Only the standard library: runs in a plain Python image.
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import socket
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

URL = os.environ.get("HA_URL", "http://localhost:8123")
CLIENT = f"{URL}/"
START_TIMEOUT_S = 300
# Below the 300 s after which Home Assistant starts anyway with setups pending.
RUNNING_TIMEOUT_S = 120
LOAD_TIMEOUT_S = 60


class Failure(Exception):
    """The setup did not work as expected."""


def request(method: str, path: str, body: Any = None, token: str | None = None, form: bool = False) -> Any:
    headers = {}
    data = None
    if body is not None:
        if form:
            data = urllib.parse.urlencode(body).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{URL}{path}", data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            text = response.read().decode()
    except urllib.error.HTTPError as err:
        raise Failure(f"{method} {path}: HTTP {err.code} {err.read().decode()[:500]}") from None
    if not text:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


class WebSocket:
    """The Home Assistant websocket API (text frames), for what REST has not."""

    def __init__(self, token: str) -> None:
        parsed = urllib.parse.urlparse(URL)
        self._sock = socket.create_connection((parsed.hostname, parsed.port or 80), timeout=60)
        key = base64.b64encode(os.urandom(16)).decode()
        self._sock.sendall(
            (
                f"GET /api/websocket HTTP/1.1\r\nHost: {parsed.netloc}\r\nUpgrade: websocket\r\n"
                f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        response = b""
        while b"\r\n\r\n" not in response:
            response += self._sock.recv(1024)
        if b" 101 " not in response.split(b"\r\n", 1)[0]:
            raise Failure("websocket: no upgrade")
        self._buffer = response.split(b"\r\n\r\n", 1)[1]
        self._id = 0
        self._receive()  # auth_required
        self._send({"type": "auth", "access_token": token})
        if self._receive().get("type") != "auth_ok":
            raise Failure("websocket: authentication failed")

    def _send(self, message: dict) -> None:
        payload = json.dumps(message).encode()
        mask = os.urandom(4)
        length = len(payload)
        header = bytes([0x81])
        if length < 126:
            header += bytes([0x80 | length])
        elif length < 65536:
            header += bytes([0x80 | 126]) + struct.pack("!H", length)
        else:
            header += bytes([0x80 | 127]) + struct.pack("!Q", length)
        self._sock.sendall(header + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def _read(self, count: int) -> bytes:
        while len(self._buffer) < count:
            chunk = self._sock.recv(65536)
            if not chunk:
                raise Failure("websocket: closed")
            self._buffer += chunk
        data, self._buffer = self._buffer[:count], self._buffer[count:]
        return data

    def _receive(self) -> dict:
        message = b""
        while True:
            first, second = self._read(2)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read(8))[0]
            message += self._read(length)
            if first & 0x80:
                return json.loads(message)

    def call(self, message: dict) -> Any:
        """Result of a command; a failed one fails the test."""
        self._id += 1
        self._send({"id": self._id, **message})
        while True:
            reply = self._receive()
            if reply.get("id") == self._id and reply.get("type") == "result":
                if not reply.get("success"):
                    raise Failure(f"websocket {message['type']}: {reply.get('error')}")
                return reply.get("result")

    def close(self) -> None:
        self._sock.close()


def wait_for_home_assistant() -> None:
    deadline = time.monotonic() + START_TIMEOUT_S
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{URL}/api/onboarding", timeout=5):
                return
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            time.sleep(2)
    raise Failure("Home Assistant did not start")


def wait_running(token: str) -> None:
    """Onboarding works before the start is finished; automations (the feeds of
    the simulators) only run after it."""
    deadline = time.monotonic() + RUNNING_TIMEOUT_S
    state = None
    while time.monotonic() < deadline:
        state = request("GET", "/api/config", token=token).get("state")
        if state == "RUNNING":
            return
        time.sleep(2)
    raise Failure(f"Home Assistant is {state}, not RUNNING")


PASSWORD = "test-only-password"


def login() -> str:
    """Access token of the test user of an onboarded instance (a repeated run)."""
    flow = request("POST", "/auth/login_flow", {"client_id": CLIENT, "handler": ["homeassistant", None], "redirect_uri": CLIENT})
    result = request(
        "POST", f"/auth/login_flow/{flow['flow_id']}", {"client_id": CLIENT, "username": "test", "password": PASSWORD}
    )
    return request(
        "POST", "/auth/token", {"grant_type": "authorization_code", "code": result["result"], "client_id": CLIENT}, form=True
    )["access_token"]


def onboard() -> str:
    """Owner, location, analytics; returns an access token."""
    done = {step["step"] for step in request("GET", "/api/onboarding") if step["done"]}
    if "user" in done:
        return login()
    user = request(
        "POST",
        "/api/onboarding/users",
        {"client_id": CLIENT, "name": "Test", "username": "test", "password": PASSWORD, "language": "de"},
    )
    token = request(
        "POST",
        "/auth/token",
        {"grant_type": "authorization_code", "code": user["auth_code"], "client_id": CLIENT},
        form=True,
    )["access_token"]
    request("POST", "/api/onboarding/core_config", {}, token)
    request("POST", "/api/onboarding/analytics", {}, token)
    request("POST", "/api/onboarding/integration", {"client_id": CLIENT, "redirect_uri": CLIENT}, token)
    return token


def fill(step: dict, values: dict[str, Any]) -> dict[str, Any]:
    """Input for a form step as the frontend sends it: the given values, else
    the defaults and suggested values; every required field needs one. A
    value None leaves the field out, like a field cleared in the frontend."""
    data = {}
    for field in step.get("data_schema", []):
        name = field["name"]
        suggested = (field.get("description") or {}).get("suggested_value")
        if name in values:
            if values[name] is not None:
                data[name] = values[name]
        elif "default" in field:
            data[name] = field["default"]
        elif suggested is not None:
            # The frontend fills it in, as the value set before.
            data[name] = suggested
        elif field.get("required"):
            raise Failure(f"step {step['step_id']}: no value for required field {name}")
    unknown = set(values) - {field["name"] for field in step.get("data_schema", [])}
    if unknown:
        raise Failure(f"step {step['step_id']}: no fields {sorted(unknown)}")
    return data


def run_flow(token: str, path: str, start: dict, steps: dict[str, Any], label: str) -> dict:
    """A flow from ``start`` to its end. ``steps``: per step id the values of a
    form (or a function of the step returning them), or the option of a menu;
    a step may appear as a list for several visits."""
    visits: dict[str, int] = {}
    result = request("POST", path, start, token)
    while True:
        kind = result.get("type")
        if kind in ("create_entry", "abort"):
            print(f"  {label}: {kind} {result.get('reason') or result.get('title') or ''}".rstrip())
            return result
        step_id = result.get("step_id")
        if result.get("errors"):
            raise Failure(f"{label}: step {step_id} errors {result['errors']}")
        if step_id not in steps:
            fields = [
                f"{f['name']}{'*' if f.get('required') and 'default' not in f else ''}"
                for f in result.get("data_schema", [])
            ]
            raise Failure(f"{label}: unexpected step {step_id} ({kind}); fields (* required): {fields} "
                          f"menu: {result.get('menu_options')}")
        given = steps[step_id]
        if isinstance(given, list):
            index = visits.get(step_id, 0)
            visits[step_id] = index + 1
            given = given[min(index, len(given) - 1)]
        if callable(given):
            given = given(result)
        if kind == "menu":
            body = {"next_step_id": given}
        elif kind == "form":
            body = fill(result, given)
        else:
            raise Failure(f"{label}: step {step_id} of type {kind}")
        result = request("POST", f"{path}/{result['flow_id']}", body, token)


def slems_entry(token: str) -> dict:
    entries = [e for e in request("GET", "/api/config/config_entries/entry", token=token) if e["domain"] == "slems"]
    if len(entries) != 1:
        raise Failure(f"{len(entries)} SLEMS entries")
    return entries[0]


def wait_loaded(token: str, label: str) -> None:
    deadline = time.monotonic() + LOAD_TIMEOUT_S
    state = None
    while time.monotonic() < deadline:
        state = slems_entry(token)["state"]
        if state == "loaded":
            return
        time.sleep(1)
    raise Failure(f"{label}: SLEMS is {state}")


def errors_in_log(token: str) -> list[str]:
    log = request("GET", "/api/error_log", token=token) or ""
    lines = log.splitlines()
    found = []
    for index, line in enumerate(lines):
        if (" ERROR " in line or " CRITICAL " in line) and ("slems" in line.lower() or "Traceback" in "".join(lines[index:index + 3])):
            found.append("\n".join(lines[index:index + 12]))
    return found


def check(token: str, label: str) -> None:
    wait_loaded(token, label)
    errors = errors_in_log(token)
    if errors:
        raise Failure(f"{label}: errors in the log:\n" + "\n---\n".join(errors))


def remove_entries(token: str) -> None:
    """A fresh start for a repeated run against the same instance."""
    for entry in request("GET", "/api/config/config_entries/entry", token=token):
        if entry["domain"] == "slems":
            request("DELETE", f"/api/config/config_entries/entry/{entry['entry_id']}", token=token)


FLOW = "/api/config/config_entries/flow"
SUBENTRY_FLOW = "/api/config/config_entries/subentries/flow"


# Simulated PV forecasts (dev/sim_solar_forecast): the roof for the system,
# the balcony as the forecast of the plug-in battery's modules.
FORECASTS = {"Roof": 3000, "Balcony": 600}


def forecast_entry(token: str, name: str) -> str:
    for entry in request("GET", "/api/config/config_entries/entry", token=token):
        if entry["domain"] == "sim_solar_forecast" and entry["title"] == name:
            return entry["entry_id"]
    raise Failure(f"no simulated forecast {name}")


def forecasts(token: str) -> None:
    for name, peak in FORECASTS.items():
        run_flow(token, FLOW, {"handler": "sim_solar_forecast"}, {"user": {"name": name, "peak_w": peak}}, f"Forecast {name}")


def cleared(step: dict, **values: Any) -> dict[str, Any]:
    """The given values, every other field without a default cleared."""
    return {field["name"]: None for field in step.get("data_schema", []) if "default" not in field} | values


def setup_minimal(token: str) -> None:
    """Only a smart meter: no PV, forecast, weather, batteries, consumers or
    tariffs. Loaded, a clean log and answering dashboard commands; removed
    again for the full setup."""
    run_flow(
        token,
        FLOW,
        {"handler": "slems"},
        {
            "user": cleared,
            "system": lambda step: cleared(step, grid_power_entity="sensor.smart_meter_power"),
        },
        "minimal system",
    )
    check(token, "minimal system")
    socket_api = WebSocket(token)
    try:
        socket_api.call({"type": "slems/simulate"})
        socket_api.call({"type": "slems/tariff_comparison"})
        for day in ("today", "tomorrow"):
            socket_api.call({"type": "slems/price_chart", "day": day})
    finally:
        socket_api.close()
    states = request("GET", "/api/states", token=token)
    slems = [s for s in states if s["entity_id"].split(".", 1)[1].startswith("slems")]
    if not slems:
        raise Failure("minimal system: no SLEMS entities")
    unavailable = [s["entity_id"] for s in slems if s["state"] == "unavailable"]
    print(f"  {len(slems)} SLEMS entities, unavailable: {unavailable or 'none'}")
    check(token, "minimal system")
    remove_entries(token)


def setup_system(token: str) -> None:
    run_flow(
        token,
        FLOW,
        {"handler": "slems"},
        # The devices step is skipped while no device has a power sensor.
        {
            "user": {},
            "system": {
                "grid_power_entity": "sensor.smart_meter_power",
                "pv_power_entity": ["sensor.pv_power"],
                "pv_forecast_entries": [forecast_entry(token, "Roof")],
                # Only to set up the phase entities; the simulation has no phases to learn from.
                **{f"grid_power_{phase}_entity": "sensor.smart_meter_power" for phase in ("l1", "l2", "l3")},
            },
        },
        "system",
    )
    check(token, "system")


def subentry(token: str, kind: str, steps: dict[str, Any], label: str) -> dict:
    """A new subentry (battery, consumer, tariff) of the SLEMS entry."""
    entry_id = slems_entry(token)["entry_id"]
    result = run_flow(token, SUBENTRY_FLOW, {"handler": [entry_id, kind]}, steps, label)
    if result.get("type") != "create_entry":
        raise Failure(f"{label}: {result.get('type')} {result.get('reason')}")
    check(token, label)
    return result


def battery_modbus(token: str) -> None:
    for number in (1, 2):
        subentry(
            token,
            "battery",
            {
                "user": {"model": "marstek_venus_e3"},
                "search": {"host": "manual"},
                "marstek_venus_e3": {"name": f"Venus {number}", "host": f"venus-sim-{number}"},
            },
            f"Marstek Venus E 3.0 {number} (simulator)",
        )
    # The fourth through the Venus profile (offered with SLEMS_DEV_PROFILES, see the compose file).
    subentry(
        token,
        "battery",
        {
            "user": {"model": "modbus_profile"},
            "profile": {"profile": "marstek_venus_e3"},
            "profile_connection": {"host": "venus-sim-4"},
            "profile_read": "profile_limits",
            "profile_limits": {"name": "Venus 4"},
            "profile_preview": {"checked_unverified": True},
        },
        "Venus E 3.0 from the Modbus profile (simulator)",
    )


# The shipped Venus profile as an own one (mounted by the compose file), which
# needs the type of every write step.
OWN_PROFILE = (
    re.sub(
        r"(- \{address: \w+, )value",
        r"\1type: uint16, value",
        Path("/profiles/marstek_venus_e3.yaml").read_text(encoding="utf-8").replace("id: marstek_venus_e3", "id: own_venus"),
    )
    if Path("/profiles/marstek_venus_e3.yaml").exists()
    else ""
)


def step(token: str, flow_id: str, body: dict) -> dict:
    return request("POST", f"{SUBENTRY_FLOW}/{flow_id}", body, token)


def trial_sensor(token: str, name: str) -> dict:
    """The trial sensor of a battery once it is available (a battery that connects
    within the Venus' 0.5 s block after the setup read it waits 5 s first)."""
    deadline = time.monotonic() + 60
    while True:
        found = [
            state for state in request("GET", "/api/states", token=token)
            if state["entity_id"].startswith("sensor.") and state["entity_id"].endswith("_trial")
            and state["attributes"].get("friendly_name", "").startswith(name)
        ]
        if found and found[0]["state"] not in ("unavailable", "unknown"):
            return found[0]
        if time.monotonic() > deadline:
            raise Failure(f"no available trial sensor of {name}: {found}")
        time.sleep(2)


def battery_own_profile(token: str) -> None:
    """An own profile: errors with line and key, a shifted register blocks before
    anything is written, then Venus 5 from it in its trial; a changed profile
    begins the trial again."""
    entry_id = slems_entry(token)["entry_id"]
    result = request("POST", SUBENTRY_FLOW, {"handler": [entry_id, "battery"]}, token)
    result = step(token, result["flow_id"], {"model": "modbus_profile"})
    if not result.get("description_placeholders", {}).get("prompt_url", "").endswith((
        "/docs/battery-profile-prompt.md", "/docs/battery-profile-prompt.de.md"
    )):
        raise Failure(f"Profile: no link to the AI prompt: {result.get('step_id')} {result.get('description_placeholders')}")
    result = step(token, result["flow_id"], {"profile": "own"})
    flow_id = result["flow_id"]
    result = step(token, flow_id, {"profile_yaml": OWN_PROFILE.replace("  port: 502\n", "  port: 502\n  speed: 9600\n")})
    if result.get("errors") != {"base": "profile_unknown_key"} or "12" not in result["description_placeholders"]["where"]:
        raise Failure(f"Own profile: unknown key not shown with its line: {result.get('errors')} {result.get('description_placeholders')}")
    print("  Own profile: unknown key shown with its line")
    # 42020 shifted onto the battery voltage.
    shifted = OWN_PROFILE.replace(
        '{address: 42020, type: uint16, value: "{charge_w}"', '{address: 30100, type: uint16, value: "{charge_w}"'
    ).replace("- {address: 42020, type: uint16, value: 0}", "- {address: 30100, type: uint16, value: 0}")
    result = step(token, flow_id, {"profile_yaml": shifted})
    result = step(token, flow_id, {"host": "venus-sim-5", "port": 502, "unit_id": 1, "transport": "own"})
    if result.get("step_id") != "profile_read" or "profile_limits" in result.get("menu_options", []):
        raise Failure(f"Own profile: shifted register not blocked: {result.get('step_id')} {result.get('menu_options')}")
    print("  Own profile: shifted write register blocks saving")
    result = step(token, flow_id, {"next_step_id": "profile_yaml"})
    # The whole answer of an AI, with text around its code block.
    result = step(token, flow_id, {"profile_yaml": f"The profile:\n\n```yaml\n{OWN_PROFILE}```\n\nCheck it.\n"})
    result = step(token, flow_id, fill(result, {}))
    if "profile_limits" not in result.get("menu_options", []):
        raise Failure(f"Own profile: reading blocked: {result.get('step_id')} {result.get('errors')} {result.get('description_placeholders')}")
    result = step(token, flow_id, {"next_step_id": "profile_limits"})
    result = step(token, flow_id, fill(result, {"name": "Venus 5"}))
    result = step(token, flow_id, {"checked": False})
    if result.get("errors") != {"base": "not_checked"}:
        raise Failure(f"Own profile: saved without the manual checked: {result}")
    result = step(token, flow_id, {"checked": True})
    if result.get("type") != "create_entry":
        raise Failure(f"Own profile: {result}")
    print("  Own profile: Venus 5 created")
    check(token, "Venus 5")
    state = trial_sensor(token, "Venus 5")
    if state["state"] != "waiting" or state["attributes"].get("reason") != "new":
        raise Failure(f"Venus 5 not in its trial: {state['state']} {state['attributes'].get('reason')}")
    print("  Venus 5 in its trial")
    venus_5 = next(item for item in subentries(token) if item["title"] == "Venus 5")
    run_flow(
        token,
        SUBENTRY_FLOW,
        {"handler": [entry_id, "battery"], "subentry_id": venus_5["subentry_id"]},
        {
            "profile_reconfigure": "profile",
            "profile": {"profile": "own"},
            "profile_yaml": {"profile_yaml": OWN_PROFILE.replace("revision: 1", "revision: 2")},
            "profile_connection": {},
            "profile_read": "profile_limits",
            "profile_limits": {},
            "profile_preview": {"checked": True},
        },
        "Venus 5 with a changed profile",
    )
    check(token, "Venus 5 changed")
    state = trial_sensor(token, "Venus 5")
    if state["attributes"].get("reason") != "profile":
        raise Failure(f"Venus 5: changed profile did not begin the trial again: {state['attributes'].get('reason')}")
    print("  Venus 5: changed profile begins the trial again")


def battery_entities(token: str) -> None:
    # The third simulated Venus through the Modbus and template entities of dev/config.
    subentry(
        token,
        "battery",
        {
            "user": {"model": "ha_entities"},
            "ha_device": {},
            "ha_entities": {
                "name": "Venus 3",
                "soc_entity": "sensor.venus_3_state_of_charge",
                "power_entity": "sensor.venus_3_ac_power",
                # Register 30006 of the Venus reports charging negative.
                "power_inverted": True,
                "battery_control": "split",
            },
            "ha_split": {
                "charge_entity": "number.venus_3_charge_power",
                "discharge_entity": "number.venus_3_discharge_power",
                "mode_entity": "select.venus_3_force_mode",
                "remote_entity": "switch.venus_3_rs485_control",
            },
            "ha_options": {"mode_charge": "Charge", "mode_discharge": "Discharge", "mode_standby": "Stop"},
            "ha_limits": {},
        },
        "Battery from entities (Venus 3)",
    )


def battery_plug_in(token: str) -> None:
    # The simulated plug-in battery with own PV, input from the grid and AC mode.
    subentry(
        token,
        "battery",
        {
            "user": {"model": "ha_entities"},
            "ha_device": {},
            "ha_entities": {
                "name": "Plug-in battery",
                "soc_entity": "sensor.plug_in_battery_state_of_charge",
                "own_pv": True,
                "battery_control": "output",
            },
            "ha_own_pv": {
                "own_pv_entity": "sensor.plug_in_battery_pv_power",
                "output_entity": "sensor.plug_in_battery_output",
                "input_entity": "sensor.plug_in_battery_input",
                "passes_pv_through": False,
                "own_pv_forecast_entry": forecast_entry(token, "Balcony"),
            },
            "ha_output": {
                "output_setpoint_entity": "number.plug_in_battery_output_limit",
                "input_setpoint_entity": "number.plug_in_battery_input_limit",
                "mode_entity": "input_select.sim_plug_in_ac_mode",
            },
            "ha_options": {"mode_charge": "Input", "mode_discharge": "Output"},
            "ha_limits": {
                "capacity_wh": 2240,
                "max_charge_power_w": 1200,
                "max_discharge_power_w": 800,
                "release_state": "standby",
            },
        },
        "Battery with own PV (plug-in battery)",
    )


def consumers(token: str) -> None:
    def measured(name: str, kind: str, power: str, energy: str, control: str) -> dict:
        return {
            "user": {"consumer_type": kind},
            "consumer": {"name": name, "power_entity": power, "energy_entity": energy, "control_mode": control},
        }

    subentry(
        token,
        "consumer",
        measured("Heat pump", "heat_pump", "sensor.heat_pump_power", "sensor.heat_pump_energy", "none"),
        "Heat pump (measured only)",
    )
    subentry(
        token,
        "consumer",
        {
            **measured("Heating rod", "heating_rod", "sensor.heating_rod_power", "sensor.heating_rod_energy", "power"),
            "control": {"control_entity": "input_number.sim_heating_rod_setpoint", "max_power_w": 3000},
        },
        "Heating rod (power set point)",
    )
    subentry(
        token,
        "consumer",
        {
            **measured("Wallbox", "wallbox", "sensor.wallbox_power", "sensor.wallbox_energy", "current"),
            "control": {"control_entity": "input_number.sim_wallbox_current"},
        },
        "Wallbox (current)",
    )
    subentry(
        token,
        "consumer",
        {
            **measured("go-e", "wallbox", "sensor.go_e_flex_power", "sensor.go_e_flex_energy", "current"),
            "control": {
                "control_entity": "number.go_e_flex_requested_current",
                "max_current_a": 32,
                "phases_entity": "sensor.go_e_flex_active_phases",
                "start_entity": "select.go_e_flex_force_state",
                "vehicle_soc_entity": "input_number.sim_goe_car_soc",
                "vehicle_capacity_kwh": 77,
                "plugged_entity": "sensor.go_e_flex_car_state",
            },
            "start_options": {"start_on": "On", "start_off": "Off"},
            # The car state has no list of options: the states are typed in.
            "plugged_states": {"plugged_states": ["Charging", "Complete"]},
        },
        "Wallbox with the car (go-e)",
    )
    car_at_the_wallbox(token)
    subentry(
        token,
        "consumer",
        {
            **measured("Pump", "other", "sensor.heat_pump_power", "sensor.heat_pump_energy", "switch"),
            "control": {"control_entity": "input_boolean.sim_car_connected", "nominal_power_w": 400},
        },
        "Pump (switched)",
    )


def car_at_the_wallbox(token: str) -> None:
    """The go-e's car: its state of charge read, not plugged in (the simulated
    car is unplugged at the start), the daily target by state of charge
    offered, and charge now for both wallboxes."""
    states = request("GET", "/api/states", token=token)
    planned = [s for s in states if s["attributes"].get("vehicle_soc_pct") is not None]
    if len(planned) != 1 or planned[0]["attributes"].get("plugged") is not False:
        raise Failure(f"car at the wallbox: {[(s['entity_id'], s['attributes'].get('plugged')) for s in planned]}")
    kinds = [s for s in states if s["entity_id"].startswith("select.") and "soc" in (s["attributes"].get("options") or [])]
    if len(kinds) != 1:
        raise Failure(f"daily target by state of charge offered by {[s['entity_id'] for s in kinds]}")
    # Charge now: a switch per controlled wallbox (the Wallbox and the go-e), off.
    switches = [s for s in states if s["entity_id"].startswith("switch.") and s["entity_id"].endswith(("_charge_now", "_sofort_laden"))]
    if len(switches) != 2 or any(s["state"] != "off" for s in switches):
        raise Failure(f"charge now: {[(s['entity_id'], s['state']) for s in switches]}")
    print(f"  car: {planned[0]['attributes']['vehicle_soc_pct']} %, not plugged in, target {kinds[0]['entity_id']}")


def option(step: dict, field: str, *words: str) -> str:
    """The value of the first option of a select field whose label has all ``words``."""
    for item in step["data_schema"]:
        if item["name"] == field:
            for choice in item["selector"]["select"]["options"]:
                value, label = (choice, choice) if isinstance(choice, str) else (choice["value"], choice["label"])
                if all(word in label for word in words):
                    return value
            raise Failure(f"step {step['step_id']}: no option of {field} with {words}")
    raise Failure(f"step {step['step_id']}: no field {field}")


# A made-up tariff (no real prices), as a user pastes it.
TARIFF_YAML = """format: slems-tariff
version: 1
name: Example import
currency: EUR
vat_pct:
  import: {energy: 20, grid: 20, levies: 20}
  export: {energy: 0, grid: 20, levies: 20}
items:
  - {name: Energy, side: import, group: energy, unit: kwh, price: 12.5}
  - {name: Base fee, side: import, group: energy, unit: year, price: 30}
  - {name: Grid, side: import, group: grid, unit: kwh, price: 7}
  - {name: Grid, side: import, group: grid, unit: kwh, price: 3.5, months: [4, 5, 6, 7, 8, 9], time_from: '10:00', time_to: '16:00'}
  - {name: Feed-in, side: export, group: energy, unit: spot, price: -0.5}
"""


def tariffs(token: str) -> None:
    subentry(
        token,
        "tariff",
        {
            "user": "details",
            "details": {"name": "Manual tariff", "role": "comparison"},
            "items": ["add_item", "finish"],
            "item": {"name": "Energy", "side": "import", "group": "energy", "unit": "kwh", "price": 20},
        },
        "Tariff entered by hand",
    )
    subentry(
        token,
        "tariff",
        {"user": "import_yaml", "import_yaml": {"yaml": TARIFF_YAML}, "details": {"role": "comparison"}, "items": "finish"},
        "Tariff pasted as YAML",
    )
    subentry(
        token,
        "tariff",
        {
            "user": "template",
            "template": {"country": "AT"},
            "template_energy": lambda step: {"energy": option(step, "energy", "Wien Energie")},
            "template_rest": lambda step: {
                "grid": option(step, "grid", "Wien", "Netzebene 7"),
                "levies": option(step, "levies", "Haushalt"),
            },
            "template_options": {},
            "details": {"role": "current"},
            "items": "finish",
        },
        "Austrian tariff from templates",
    )
    subentry(
        token,
        "tariff",
        {
            "user": "template",
            "template": {"country": "DE"},
            "template_energy": lambda step: {"energy": option(step, "energy", "Dynamischer Tarif")},
            "template_rest": lambda step: {
                "grid": option(step, "grid", "Westnetz", "Modul 1 + 3"),
                "levies": option(step, "levies", "1,59"),
            },
            "template_options": lambda step: {"options": [option(step, "options", "bis 6.000 kWh"), option(step, "options", "Steuerbox")]},
            "details": {"role": "comparison"},
            "items": "finish",
        },
        "German dynamic tariff with grid and levies from templates",
    )
    subentry(
        token,
        "tariff",
        {
            "user": "template",
            "template": {"country": "DE"},
            "template_energy": lambda step: {"energy": option(step, "energy", "25.02.2025")},
            "details": {"role": "comparison"},
            "items": "finish",
        },
        "EEG feed-in from a template",
    )


def options(token: str) -> None:
    entry_id = slems_entry(token)["entry_id"]
    # The smart meter over Modbus (the simulated SunSpec meter) instead of the
    # entity; a clear import, so its sign is found by comparing both.
    request("POST", "/api/services/input_number/set_value",
            {"entity_id": "input_number.sim_house_load", "value": 4000}, token)
    time.sleep(10)
    run_flow(
        token,
        "/api/config/config_entries/options/flow",
        {"handler": entry_id},
        {
            "init": "devices",
            "devices": {},
            "system": {"grid_modbus": True},
            "grid_modbus": {"grid_modbus_host": "sunspec-meter"},
            "grid_meter": {},
        },
        "Options: smart meter over Modbus",
    )
    check(token, "Options")
    for group in ("grid", "pv", "consumption"):
        run_flow(
            token,
            "/api/config/config_entries/options/flow",
            {"handler": entry_id},
            {
                "init": group,
                group: {},
                "grid_modbus": {},
                "grid_meter": {},
            },
            f"Options: {group} saved unchanged",
        )
    check(token, "Options groups")
    # The output of the plug-in battery is no PV system (it would count twice).
    path = "/api/config/config_entries/options/flow"
    result = request("POST", path, {"handler": entry_id}, token)
    result = request("POST", f"{path}/{result['flow_id']}", {"next_step_id": "pv"}, token)
    result = request(
        "POST",
        f"{path}/{result['flow_id']}",
        fill(result, {"pv_power_entity": ["sensor.pv_power", "sensor.plug_in_battery_output"]}),
        token,
    )
    if result.get("errors") != {"pv_power_entity": "pv_is_own_pv"}:
        raise Failure(f"own PV as a PV system: {result.get('type')} {result.get('errors')}")
    request("DELETE", f"{path}/{result['flow_id']}", token=token)
    print("  own PV as a PV system: rejected")


def subentries(token: str) -> list[dict]:
    socket_api = WebSocket(token)
    try:
        return socket_api.call({"type": "config_entries/subentries/list", "entry_id": slems_entry(token)["entry_id"]})
    finally:
        socket_api.close()


def reconfigure(token: str) -> None:
    """Every subentry opened again and saved unchanged, as after editing."""
    entry_id = slems_entry(token)["entry_id"]
    for item in subentries(token):
        kind, label = item["subentry_type"], f"Reconfigure {item['subentry_type']} {item['title']}"
        steps: dict[str, Any] = {
            "battery": {
                "reconfigure": {},
                "marstek_venus_e3": {},
                "profile_reconfigure": "profile_settings",
                "profile_limits": {},
                "ha_device": {},
                "ha_entities": {},
                "ha_split": {},
                "ha_own_pv": {},
                "ha_output": {},
                "ha_options": {},
                "ha_limits": {},
            },
            "consumer": {"user": {}, "consumer": {}, "control": {}, "start_options": {}, "plugged_states": {}},
            "tariff": {"items": "finish", "details": {}},
        }[kind]
        result = run_flow(token, SUBENTRY_FLOW, {"handler": [entry_id, kind], "subentry_id": item["subentry_id"]}, steps, label)
        if result.get("reason") != "reconfigure_successful":
            raise Failure(f"{label}: {result.get('reason')}")
        check(token, label)


def dashboard(token: str) -> None:
    """The commands of the dashboard answer (simulation, tariff comparison, prices)."""
    socket_api = WebSocket(token)
    try:
        simulation = socket_api.call({"type": "slems/simulate"})
        comparison = socket_api.call({"type": "slems/tariff_comparison"})
        for day in ("today", "tomorrow"):
            socket_api.call({"type": "slems/price_chart", "day": day})
        history = {period: socket_api.call({"type": "slems/history", "period": period}) for period in ("7", "month")}
    finally:
        socket_api.close()
    if not comparison.get("tariffs"):
        raise Failure("tariff comparison without tariffs")
    # The control cycles of today are in the record of the history tab.
    for period, result in history.items():
        today = [row for row in result["days"] if row["running"]]
        if len(today) != 1 or not today[0]["observed_h"] >= 0:
            raise Failure(f"history ({period}) without today: {result['days']}")
    print(f"  history: {len(history['7']['days'])} day(s), tariff: {history['7']['has_tariff']}")
    print(f"  simulation: {len(simulation) if isinstance(simulation, (dict, list)) else simulation} parts, "
          f"tariff comparison: {len(comparison['tariffs'])} tariffs")
    states = request("GET", "/api/states", token=token)
    slems = [s for s in states if s["entity_id"].split(".", 1)[1].startswith("slems")]
    unavailable = [s["entity_id"] for s in slems if s["state"] == "unavailable"]
    print(f"  {len(slems)} SLEMS entities, unavailable: {unavailable or 'none'}")
    # Phase entities of the batteries and consumers (the setup has the power per phase).
    relearn = [s["entity_id"] for s in states if s["entity_id"].startswith("button.") and s["entity_id"].endswith("_learn_phase_again")]
    phase = [
        s["entity_id"] for s in states
        if s["entity_id"].startswith("sensor.") and s["entity_id"].endswith("_phase") and "balancing" not in s["entity_id"]
    ]
    if not relearn or len(relearn) != len(phase):
        raise Failure(f"phase entities: buttons {relearn}, sensors {phase}")
    print(f"  phase: {len(phase)} sensors and buttons")
    check(token, "Dashboard")


SCENARIOS = [
    ("Minimal setup", setup_minimal),
    ("Setup", setup_system),
    ("Batteries", battery_modbus),
    ("Battery from an own profile", battery_own_profile),
    ("Battery from entities", battery_entities),
    ("Battery with own PV", battery_plug_in),
    ("Consumers", consumers),
    ("Tariffs", tariffs),
    ("Options", options),
    ("Reconfigure", reconfigure),
    ("Dashboard", dashboard),
]


def main() -> int:
    print(f"Home Assistant at {URL}")
    wait_for_home_assistant()
    token = onboard()
    print("Onboarded")
    try:
        wait_running(token)
    except Failure as err:
        print(f"FAILED: {err}")
        return 1
    remove_entries(token)
    if not any(e["domain"] == "sim_solar_forecast" for e in request("GET", "/api/config/config_entries/entry", token=token)):
        forecasts(token)
    try:
        for label, scenario in SCENARIOS:
            print(label)
            scenario(token)
    except Failure as err:
        print(f"FAILED: {err}")
        return 1
    print("All setup scenarios passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
