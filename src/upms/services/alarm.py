from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from upms.db.alarms import AlarmKey
from upms.db.readings import DeviceRow

CRITICAL, MAJOR, MINOR = "critical", "major", "minor"
DEFAULT_LIMITS = {"temp_min": 20.0, "temp_max": 50.0, "hum_min": 40.0, "hum_max": 90.0}
RECTIFIER_ALARM_LEVELS = {
    "ac_fail": CRITICAL,
    "rect_fail": MAJOR,
    "rect_comlost": MAJOR,
    "overload_status": MAJOR,
    "load_fuse": MAJOR,
    "batt_fuse": MAJOR,
    "float_volt": MINOR,
    "load_volt": MAJOR,
    "lvd1": CRITICAL,
    "lvd2": CRITICAL,
}


@dataclass(frozen=True)
class DeviceState:
    device: DeviceRow
    data: dict[str, Any] | None


def evaluate_alarms(states: list[DeviceState], settings: Mapping[str, Any]) -> dict[AlarmKey, str]:
    alarms: dict[AlarmKey, str] = {}
    for state in states:
        if not state.device.enabled:
            continue
        found = _device_alarms(state, settings)
        alarms.update({AlarmKey(state.device.id, code): level for code, level in found})
    return alarms


def _device_alarms(state: DeviceState, settings: Mapping[str, Any]) -> list[tuple[str, str]]:
    if state.data is None:
        return [("comm_lost", MAJOR)]
    data = state.data
    kind = state.device.kind
    if kind == "sensor":
        return _sensor(data, settings)
    if kind == "di":
        return _digital_inputs(data)
    if kind == "rectifier":
        status = data.get("status", {})
        return [(key, level) for key, level in RECTIFIER_ALARM_LEVELS.items() if status.get(key)]
    return []


def _sensor(data: Mapping[str, Any], settings: Mapping[str, Any]) -> list[tuple[str, str]]:
    limits = {
        key: float(settings.get(f"env.{key}", value)) for key, value in DEFAULT_LIMITS.items()
    }
    found = []
    for name, value, level in (("temp", data["temp_c"], MAJOR), ("hum", data["hum_pct"], MINOR)):
        if value < limits[f"{name}_min"]:
            found.append((f"{name}_low", level))
        elif value > limits[f"{name}_max"]:
            found.append((f"{name}_high", level))
    return found


def _digital_inputs(data: Mapping[str, Any]) -> list[tuple[str, str]]:
    found = []
    if data.get("door_alarm"):
        found.append(("door_open", MAJOR))
    if data.get("batt_stolen_alarm"):
        found.append(("batt_stolen", CRITICAL))
    if data.get("v48"):
        found.append(("dc_absent", CRITICAL))
    return found
