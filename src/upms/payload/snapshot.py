from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, select

from upms.db import outbox
from upms.db.schema import device, latest_reading
from upms.db.settings import load_settings
from upms.payload.nms import (
    STATUS_LOST,
    BmsPack,
    DigitalInputs,
    EmptyBmsPack,
    Environment,
    Rectifier,
    RectifierModule,
    Snapshot,
    render,
)

STALE_AFTER_POLLS = 4
STATUS_NORMAL = 0
STATUS_BELOW_MIN = 1
STATUS_ABOVE_MAX = 2
DEFAULT_LIMITS = {"temp_min": 20.0, "temp_max": 50.0, "hum_min": 40.0, "hum_max": 90.0}


class PayloadConfigError(Exception):
    pass


@dataclass(frozen=True)
class DeviceState:
    kind: str
    brand: str
    address: int | None
    enabled: bool
    data: dict[str, Any] | None


def enqueue_nms_payload(connection: Connection, now: datetime) -> None:
    settings = load_settings(connection)
    topic = settings.get("nms.topic")
    if not topic:
        raise PayloadConfigError("setting nms.topic is empty")
    payload = render(build_snapshot(load_device_states(connection, now), settings, now))
    outbox.enqueue(connection, topic, payload)


def load_device_states(connection: Connection, now: datetime) -> list[DeviceState]:
    rows = connection.execute(
        select(
            device.c.kind,
            device.c.brand,
            device.c.address,
            device.c.enabled,
            device.c.poll_interval_s,
            latest_reading.c.ts,
            latest_reading.c.data,
        )
        .select_from(device.outerjoin(latest_reading))
        .order_by(device.c.id)
    )
    states = []
    for row in rows:
        fresh = (
            row.enabled
            and row.ts is not None
            and now - row.ts <= timedelta(seconds=row.poll_interval_s * STALE_AFTER_POLLS)
        )
        states.append(
            DeviceState(row.kind, row.brand, row.address, row.enabled, row.data if fresh else None)
        )
    return states


def build_snapshot(states: list[DeviceState], settings: dict[str, Any], now: datetime) -> Snapshot:
    rectifier = _first(states, "rectifier")
    bms_devices = [state for state in states if state.kind == "bms"]
    return Snapshot(
        host=str(settings.get("nms.host_id", "")),
        ts_s=int(now.replace(tzinfo=UTC).timestamp()),
        environment=_environment(_first(states, "sensor"), settings),
        inputs=_inputs(_first(states, "di")),
        rectifier_brand=rectifier.brand if rectifier else "-",
        rectifier=_rectifier(rectifier.data) if rectifier and rectifier.data else None,
        bms_brand=bms_devices[0].brand if bms_devices else "-",
        bms_packs=tuple(
            _pack(state.address, state.data)
            for state in bms_devices
            if state.data and state.address
        ),
        empty_bms=_empty_bms(bms_devices),
    )


def _first(states: list[DeviceState], kind: str) -> DeviceState | None:
    return next((state for state in states if state.kind == kind), None)


def _environment(sensor: DeviceState | None, settings: dict[str, Any]) -> Environment:
    data = sensor.data if sensor else None
    if not data:
        return Environment(None, STATUS_LOST, None, STATUS_LOST)
    limits = {
        key: float(settings.get(f"env.{key}", value)) for key, value in DEFAULT_LIMITS.items()
    }
    temp = float(data["temp_c"])
    hum = float(data["hum_pct"])
    return Environment(
        temp,
        _limit_status(temp, limits["temp_min"], limits["temp_max"]),
        hum,
        _limit_status(hum, limits["hum_min"], limits["hum_max"]),
    )


def _limit_status(value: float, low: float, high: float) -> int:
    if value < low:
        return STATUS_BELOW_MIN
    if value > high:
        return STATUS_ABOVE_MAX
    return STATUS_NORMAL


def _inputs(di: DeviceState | None) -> DigitalInputs:
    if not di or not di.data:
        return DigitalInputs()
    data = di.data
    return DigitalInputs(
        door=int(data["door"]),
        door_alarm=int(data["door_alarm"]),
        batt_stolen=int(data["batt_stolen"]),
        batt_stolen_alarm=int(data["batt_stolen_alarm"]),
        v48=int(data["v48"]),
    )


def _rectifier(data: dict[str, Any]) -> Rectifier:
    return Rectifier(
        bus_volt=float(data["bus_volt"]),
        rect_curr=float(data["rect_curr"]),
        batt_curr=float(data["batt_curr"]),
        load_curr=float(data["load_curr"]),
        load_consumption=float(data["load_consumption"]),
        ac_curr=float(data["ac_curr"]),
        ac_volt=float(data["ac_volt"]),
        ac_phases=tuple((float(volt), float(curr)) for volt, curr in data["ac_phases"]),
        dc_power=float(data["dc_power"]),
        ac_power=float(data["ac_power"]),
        status={key: int(value) for key, value in data["status"].items()},
        modules=tuple(
            RectifierModule(int(module["slot"]), str(module["sn"]), int(module["status"]))
            for module in data.get("modules", [])
        ),
    )


def _pack(slot: int, data: dict[str, Any]) -> BmsPack:
    return BmsPack(
        slot=slot,
        sn=str(data["sn"]),
        volt=float(data["volt"]),
        curr=float(data["curr"]),
        rem_capacity_mah=float(data["rem_capacity_mah"]),
        capacity_mah=float(data["capacity_mah"]),
        soc=float(data["soc"]),
        soh=float(data["soh"]),
        amb_temp=float(data["amb_temp"]),
        mos_temp=float(data["mos_temp"]),
        protocol=str(data.get("protocol", "")),
    )


def _empty_bms(bms_devices: list[DeviceState]) -> EmptyBmsPack:
    if not bms_devices:
        return EmptyBmsPack("-", 0)
    first = bms_devices[0]
    return EmptyBmsPack(first.brand, 1 if first.enabled else 0)
