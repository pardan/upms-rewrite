from typing import Any

from upms.db.alarms import AlarmKey
from upms.db.readings import DeviceRow
from upms.services.alarm import DeviceState, evaluate_alarms


def device(device_id: int, kind: str, enabled: bool = True) -> DeviceRow:
    return DeviceRow(device_id, kind, "X", 1, None, enabled, 10, {})


def state(
    device_id: int, kind: str, data: dict[str, Any] | None, enabled: bool = True
) -> DeviceState:
    return DeviceState(device(device_id, kind, enabled), data)


def test_rules() -> None:
    alarms = evaluate_alarms(
        [
            state(1, "sensor", {"temp_c": 55.0, "hum_pct": 30.0}),
            state(2, "di", {"door_alarm": 1, "batt_stolen_alarm": 0, "v48": 1}),
            state(3, "rectifier", {"status": {"ac_fail": 2, "lvd1": 0, "batt_chg_status": 1}}),
            state(4, "bms", None),
            state(5, "bms", None, enabled=False),
        ],
        {"env.temp_max": 50},
    )

    assert alarms == {
        AlarmKey(1, "temp_high"): "major",
        AlarmKey(1, "hum_low"): "minor",
        AlarmKey(2, "door_open"): "major",
        AlarmKey(2, "dc_absent"): "critical",
        AlarmKey(3, "ac_fail"): "critical",
        AlarmKey(4, "comm_lost"): "major",
    }


def test_limits_from_settings() -> None:
    sensor = [state(1, "sensor", {"temp_c": 45.0, "hum_pct": 50.0})]

    assert evaluate_alarms(sensor, {}) == {}
    assert evaluate_alarms(sensor, {"env.temp_max": 40}) == {AlarmKey(1, "temp_high"): "major"}
