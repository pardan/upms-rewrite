from __future__ import annotations

from dataclasses import dataclass

from upms.drivers.base import DriverError, Reading, Value
from upms.hw.snmp import SnmpSource, SnmpValue

# OIDs, scaling and status rules from legacy get_huawei_rect_parameter
# (upms/upms_rect_huawei.c:183-913). Huawei SMU reports 0x7FFFFFFF for "no value".
BASE = "1.3.6.1.4.1.2011.6.164.1"
INVALID = 0x7FFFFFFF
MAX_MODULES = 6
MAX_PHASES = 3

BUS_VOLT = f"{BASE}.6.1.3.0"
TOTAL_DC_CURR = f"{BASE}.6.1.4.0"
LOAD_CURR = f"{BASE}.6.2.1.1.5"
BATT_CURR = f"{BASE}.4.2.1.0"
DC_POWER = f"{BASE}.6.1.5.0"
AC_PHASE_VOLT = f"{BASE}.5.2.1.1.{{}}"
AC_PHASE_CURR = f"{BASE}.5.2.1.1.{{}}"
AC_POWER = f"{BASE}.3.1.11.0"
MODULE_VOLT = f"{BASE}.3.2.2.1.3"
MODULE_STATUS = f"{BASE}.3.2.2.1.99"
MODULE_SN = f"{BASE}.3.2.1.1.8"
ACTIVE_ALARMS = f"{BASE}.1.2.99.1.2"
LOAD_ENERGY = f"{BASE}.6.1.9.0"

MODULE_NOT_AVAILABLE = 9
MODULE_COMM_FAIL_CODE = 4


@dataclass(frozen=True)
class AlarmRule:
    prefix: str
    status: str
    value: int
    contains: str = ""


# Alarm text prefixes checked in legacy upms_rect_huawei.c:745-822.
ALARM_RULES = (
    AlarmRule("Load Fuse", "load_fuse", 1),
    AlarmRule("Battery Fuse", "batt_fuse", 1),
    AlarmRule("DC Ultra Under", "load_volt", 1),
    AlarmRule("DC Ultra Over", "load_volt", 2),
    AlarmRule("Over Load", "overload_status", 1),
    AlarmRule("Over Voltage", "float_volt", 2),
    AlarmRule("Under Voltage", "float_volt", 1),
    AlarmRule("LLVD Disconnected", "lvd1", 1),
    AlarmRule("BLVD Disconnected", "lvd2", 1),
)
AC_ALARM_ORDER = (("failure", 1), ("phase", 2), ("under", 3), ("over", 4))


def _number(values: list[SnmpValue], index: int = 0) -> int | None:
    if len(values) <= index or not isinstance(values[index], int):
        return None
    value = int(values[index])
    return None if value == INVALID else value


def _tenths(value: int | None) -> float:
    return 0.0 if value is None else value / 10


def _signed16(value: int) -> int:
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def module_status(code: int) -> int:
    if code == 1:
        return 0
    if 2 <= code <= 7:
        return code - 1
    if code == 8:
        return 1
    if code == 9:
        return 7
    return 8


def ac_input_status(alarms: list[str]) -> int:
    seen = set()
    for text in alarms:
        if text.startswith("AC Failure"):
            seen.add("failure")
        if text.startswith("AC Undervoltage"):
            seen.add("under")
        if text.startswith("AC Overvoltage"):
            seen.add("over")
        if text.startswith("AC Phase"):
            seen.update(
                name
                for name, word in (
                    ("phase", "Failure"),
                    ("over", "Overvoltage"),
                    ("under", "Undervoltage"),
                )
                if word in text
            )
    return next((code for name, code in AC_ALARM_ORDER if name in seen), 0)


def alarm_statuses(alarms: list[str]) -> dict[str, int]:
    statuses = dict.fromkeys(
        ("load_fuse", "batt_fuse", "load_volt", "overload_status", "float_volt", "lvd1", "lvd2"),
        0,
    )
    for text in alarms:
        for rule in ALARM_RULES:
            if text.startswith(rule.prefix):
                statuses[rule.status] = rule.value
    statuses["ac_fail"] = ac_input_status(alarms)
    return statuses


class HuaweiRectifier:
    kind = "rectifier"
    brand = "HUAWEI"

    def __init__(self, snmp: SnmpSource) -> None:
        self._snmp = snmp

    def read(self) -> Reading:
        bus = self._snmp.walk(BUS_VOLT)
        if not bus:
            raise DriverError("SMU did not answer bus voltage")
        values: dict[str, Value] = {"bus_volt": _tenths(_number(bus))}
        values["rect_curr"] = _tenths(_number(self._snmp.walk(TOTAL_DC_CURR)))
        values["load_curr"] = sum(_tenths(_number([v])) for v in self._snmp.walk(LOAD_CURR))
        batt = _number(self._snmp.walk(BATT_CURR))
        batt_curr = 0.0 if batt is None else _signed16(batt) / 10
        values["batt_curr"] = batt_curr
        values["dc_power"] = float(_number(self._snmp.walk(DC_POWER)) or 0)
        values["load_consumption"] = float(_number(self._snmp.walk(LOAD_ENERGY)) or 0)
        values.update(self._ac())
        modules, rect_fail, rect_comlost = self._modules()
        alarms = [str(text) for text in self._snmp.walk(ACTIVE_ALARMS)]
        status = alarm_statuses(alarms)
        status["rect_fail"] = rect_fail
        status["rect_comlost"] = rect_comlost
        status["batt_chg_status"] = 1 if batt_curr > 0 else 0
        reading: dict[str, Value] = {
            **values,
            "status": status,
            "modules": modules,
            "smu_door_open": int(any(a.startswith("Door Open Alarm") for a in alarms)),
            "smu_batt_stolen": int(any(a.startswith("BMU Missing") for a in alarms)),
            "active_alarms": alarms,
        }
        return Reading(reading)

    def _ac(self) -> dict[str, Value]:
        phases: list[tuple[float, float]] = []
        total_curr = 0.0
        for phase in range(MAX_PHASES):
            volt_values = self._snmp.walk(AC_PHASE_VOLT.format(phase + 4))
            curr = _tenths(_number(self._snmp.walk(AC_PHASE_CURR.format(phase + 7))))
            total_curr += curr
            volt = _number(volt_values)
            if volt_values and volt is not None:
                phases.append((volt / 10, curr))
        ac_volt = next((volt for volt, _ in reversed(phases) if volt > 0), 0.0)
        ac_power = sum(volt * curr for volt, curr in phases)
        if ac_power <= 0:
            ac_power = total_curr * ac_volt * 0.98
        measured = _number(self._snmp.walk(AC_POWER))
        if measured is not None and measured > 0:
            ac_power = float(measured)
        return {
            "ac_volt": ac_volt,
            "ac_curr": total_curr,
            "ac_power": ac_power,
            "ac_phases": [[volt, curr] for volt, curr in phases],
        }

    def _modules(self) -> tuple[list[dict[str, object]], int, int]:
        slots = self._snmp.walk(MODULE_VOLT)[:MAX_MODULES]
        codes = [c for c in self._snmp.walk(MODULE_STATUS)[:MAX_MODULES] if isinstance(c, int)]
        serials = [str(s) for s in self._snmp.walk(MODULE_SN)[:MAX_MODULES]]
        modules = []
        for index in range(len(slots)):
            code = codes[index] if index < len(codes) else None
            modules.append(
                {
                    "slot": index + 1,
                    "sn": serials[index] if index < len(serials) else "-",
                    "status": MODULE_NOT_AVAILABLE if code is None else module_status(code),
                }
            )
        failed = [code for code in codes if code != 1 and 2 <= code <= 9]
        comlost = [code for code in codes if code == MODULE_COMM_FAIL_CODE]
        return modules, int(bool(failed)), int(bool(comlost))
