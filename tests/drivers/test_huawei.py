import pytest

from upms.drivers.base import DriverError
from upms.drivers.rectifier.huawei import (
    BASE,
    INVALID,
    HuaweiRectifier,
    ac_input_status,
    alarm_statuses,
    module_status,
)
from upms.hw.snmp import SnmpValue


class FakeSnmp:
    def __init__(self, table: dict[str, list[SnmpValue]]) -> None:
        self.table = table
        self.walked: list[str] = []

    def walk(self, oid: str) -> list[SnmpValue]:
        self.walked.append(oid)
        return self.table.get(oid, [])


def snapshot() -> dict[str, list[SnmpValue]]:
    return {
        f"{BASE}.6.1.3.0": [534],
        f"{BASE}.6.1.4.0": [125],
        f"{BASE}.6.2.1.1.5": [100, 37],
        f"{BASE}.4.2.1.0": [0xFFF3],
        f"{BASE}.6.1.5.0": [735],
        f"{BASE}.6.1.9.0": [12345],
        f"{BASE}.5.2.1.1.4": [2301],
        f"{BASE}.5.2.1.1.5": [INVALID],
        f"{BASE}.5.2.1.1.6": [INVALID],
        f"{BASE}.5.2.1.1.7": [32],
        f"{BASE}.5.2.1.1.8": [INVALID],
        f"{BASE}.5.2.1.1.9": [INVALID],
        f"{BASE}.3.1.11.0": [INVALID],
        f"{BASE}.3.2.2.1.3": [535, 535],
        f"{BASE}.3.2.2.1.99": [1, 4],
        f"{BASE}.3.2.1.1.8": ["2102310ABC", "2102310XYZ"],
        f"{BASE}.1.2.99.1.2": ["Door Open Alarm", "LLVD Disconnected", "AC Phase L1 Failure"],
    }


def test_reading_from_snapshot() -> None:
    values = HuaweiRectifier(FakeSnmp(snapshot())).read().values

    assert values["bus_volt"] == 53.4
    assert values["rect_curr"] == 12.5
    assert values["load_curr"] == pytest.approx(13.7)
    assert values["batt_curr"] == -1.3
    assert values["dc_power"] == 735.0
    assert values["load_consumption"] == 12345.0
    assert values["ac_phases"] == [[230.1, 3.2]]
    assert values["ac_volt"] == 230.1
    assert values["ac_curr"] == 3.2
    assert values["ac_power"] == pytest.approx(736.32)
    assert values["modules"] == [
        {"slot": 1, "sn": "2102310ABC", "status": 0},
        {"slot": 2, "sn": "2102310XYZ", "status": 3},
    ]
    assert values["status"] == {
        "load_fuse": 0,
        "batt_fuse": 0,
        "load_volt": 0,
        "overload_status": 0,
        "float_volt": 0,
        "lvd1": 1,
        "lvd2": 0,
        "ac_fail": 2,
        "rect_fail": 1,
        "rect_comlost": 1,
        "batt_chg_status": 0,
    }
    assert values["smu_door_open"] == 1
    assert values["smu_batt_stolen"] == 0


def test_measured_ac_power_wins() -> None:
    table = snapshot()
    table[f"{BASE}.3.1.11.0"] = [800]

    assert HuaweiRectifier(FakeSnmp(table)).read().values["ac_power"] == 800.0


def test_no_bus_voltage_means_smu_lost() -> None:
    with pytest.raises(DriverError, match="bus voltage"):
        HuaweiRectifier(FakeSnmp({})).read()


@pytest.mark.parametrize(
    ("code", "expected"), [(1, 0), (2, 1), (7, 6), (8, 1), (9, 7), (10, 8), (0, 8)]
)
def test_module_status_codes(code: int, expected: int) -> None:
    assert module_status(code) == expected


@pytest.mark.parametrize(
    ("alarms", "expected"),
    [
        ([], 0),
        (["AC Overvoltage"], 4),
        (["AC Undervoltage", "AC Overvoltage"], 3),
        (["AC Phase L2 Undervoltage"], 3),
        (["AC Failure", "AC Phase L1 Failure"], 1),
    ],
)
def test_ac_input_priority(alarms: list[str], expected: int) -> None:
    assert ac_input_status(alarms) == expected


def test_alarm_text_rules() -> None:
    statuses = alarm_statuses(["Battery Fuse Broken", "DC Ultra Over", "Over Voltage"])

    assert statuses["batt_fuse"] == 1
    assert statuses["load_volt"] == 2
    assert statuses["float_volt"] == 2
