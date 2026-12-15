from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field

MISSING_ENVIRONMENT = -9999.0
STATUS_LOST = 3
MAX_SLOTS = 3

RECTIFIER_STATUS_KEYS = (
    "ac_fail",
    "rect_fail",
    "rect_comlost",
    "overload_status",
    "load_fuse",
    "batt_fuse",
    "float_volt",
    "load_volt",
    "lvd1",
    "lvd2",
    "batt_chg_status",
)

# Codes written by clear_rect_parameter in legacy upms_main.c:239-261 when the SMU is lost.
RECTIFIER_STATUS_UNAVAILABLE = dict(
    zip(RECTIFIER_STATUS_KEYS, (6, 3, 3, 3, 2, 2, 4, 3, 3, 3, 7), strict=True)
)

MONITOR_OK = 0
MONITOR_DC_ABSENT = 1
MONITOR_SMU_COMLOST = 2


@dataclass(frozen=True)
class BmsFormat:
    volt: str = ".2f"
    curr: str = ".2f"
    soc: str = ".0f"
    soh: str = ".0f"
    amb_temp: str = ".1f"
    mos_temp: str = ".1f"


# Per-driver printf formats from legacy upms_bms.c (docs/payload-nms.md section 6).
BMS_FORMATS = {
    "ZTT": BmsFormat(soc=".1f", soh=".1f"),
    "ZTT_V3": BmsFormat(curr=".1f"),
    "SACREDSUN": BmsFormat(soc=".1f", soh=".1f"),
}
DEFAULT_BMS_FORMAT = BmsFormat()


@dataclass(frozen=True)
class Environment:
    temp_c: float | None
    temp_status: int
    hum_pct: float | None
    hum_status: int


@dataclass(frozen=True)
class DigitalInputs:
    door: int = 0
    door_alarm: int = 0
    batt_stolen: int = 0
    batt_stolen_alarm: int = 0
    v48: int = 0


@dataclass(frozen=True)
class RectifierModule:
    slot: int
    sn: str
    status: int


@dataclass(frozen=True)
class Rectifier:
    bus_volt: float
    rect_curr: float
    batt_curr: float
    load_curr: float
    load_consumption: float
    ac_curr: float
    ac_volt: float
    ac_phases: tuple[tuple[float, float], ...]
    dc_power: float
    ac_power: float
    status: dict[str, int]
    modules: tuple[RectifierModule, ...] = ()


@dataclass(frozen=True)
class BmsPack:
    slot: int
    sn: str
    volt: float
    curr: float
    rem_capacity_mah: float
    capacity_mah: float
    soc: float
    soh: float
    amb_temp: float
    mos_temp: float
    protocol: str = ""


@dataclass(frozen=True)
class EmptyBmsPack:
    brand: str
    com: int


@dataclass(frozen=True)
class Snapshot:
    host: str
    ts_s: int
    environment: Environment
    inputs: DigitalInputs
    rectifier_brand: str
    rectifier: Rectifier | None
    bms_brand: str
    bms_packs: tuple[BmsPack, ...] = ()
    empty_bms: EmptyBmsPack = field(default_factory=lambda: EmptyBmsPack("-", 1))


def render(snapshot: Snapshot) -> str:
    entries = ",".join(
        f'{{"key": {_quote(key)}, "val": {_quote(value)}}}' for key, value in _entries(snapshot)
    )
    ts_ns = snapshot.ts_s * 1_000_000_000
    return f'{{ "ts": {ts_ns}, "host": {_quote(snapshot.host)}, "data": [ {entries} ] }}'


def _quote(text: str) -> str:
    return json.dumps(text, ensure_ascii=False)


def _entries(snapshot: Snapshot) -> Iterator[tuple[str, str]]:
    yield from _environment(snapshot.environment)
    yield from _inputs(snapshot.inputs)
    yield from _rectifier(snapshot)
    yield from _bms(snapshot)


def _environment(environment: Environment) -> Iterator[tuple[str, str]]:
    temp = MISSING_ENVIRONMENT if environment.temp_c is None else environment.temp_c
    hum = MISSING_ENVIRONMENT if environment.hum_pct is None else environment.hum_pct
    yield "environment.data.temp_rack", f"{temp:.1f}"
    yield "environment_alarm.data.temp_rack_status", str(environment.temp_status)
    yield "environment.data.hum_rack", f"{hum:.1f}"
    yield "environment_alarm.data.hum_rack_status", str(environment.hum_status)


def _inputs(inputs: DigitalInputs) -> Iterator[tuple[str, str]]:
    yield "digital_input.data.door_cabinet", str(inputs.door)
    yield "digital_input.data.door_cabinet_alarm", str(inputs.door_alarm)
    yield "digital_input.data.batt_stolen", str(inputs.batt_stolen)
    yield "digital_input.data.batt_stolen_alarm", str(inputs.batt_stolen_alarm)
    yield "digital_input.data.v48", str(inputs.v48)


def _rectifier(snapshot: Snapshot) -> Iterator[tuple[str, str]]:
    rectifier = snapshot.rectifier or _lost_rectifier()
    prefix = "rectifier.data."
    yield prefix + "bus_volt", f"{rectifier.bus_volt:.2f}"
    yield prefix + "rect_curr", f"{rectifier.rect_curr:.2f}"
    yield prefix + "batt_curr", f"{rectifier.batt_curr:.2f}"
    yield prefix + "load_curr", f"{rectifier.load_curr:.2f}"
    yield prefix + "load_consumption", f"{rectifier.load_consumption:.2f}"
    yield prefix + "ac_curr", f"{rectifier.ac_curr:.1f}"
    yield prefix + "ac_volt", f"{rectifier.ac_volt:.1f}"
    for phase, (volt, curr) in enumerate(rectifier.ac_phases[:MAX_SLOTS], start=1):
        yield f"{prefix}ac_volt_l{phase}", f"{volt:.1f}"
        yield f"{prefix}ac_curr_l{phase}", f"{curr:.1f}"
    yield prefix + "dc_power", f"{rectifier.dc_power:.1f}"
    yield prefix + "ac_power", f"{rectifier.ac_power:.1f}"
    yield prefix + "brand_rect", snapshot.rectifier_brand.upper()
    for key in RECTIFIER_STATUS_KEYS:
        yield f"rectifier_alarm.data.{key}", str(rectifier.status[key])
    yield "rectifier_alarm.data.monitor_system", str(_monitor_system(snapshot))
    yield "rectifier_alarm.data.smu_comlost", "0" if snapshot.rectifier else "1"
    for module in sorted(rectifier.modules, key=lambda item: item.slot):
        if 1 <= module.slot <= MAX_SLOTS:
            yield f"rectifier_module.data.sn_rect{module.slot}", module.sn
            yield f"rectifier_module.data.status_rect{module.slot}", str(module.status)


def _lost_rectifier() -> Rectifier:
    return Rectifier(
        bus_volt=0,
        rect_curr=0,
        batt_curr=0,
        load_curr=0,
        load_consumption=0,
        ac_curr=0,
        ac_volt=0,
        ac_phases=((0, 0),) * MAX_SLOTS,
        dc_power=0,
        ac_power=0,
        status=RECTIFIER_STATUS_UNAVAILABLE,
    )


def _monitor_system(snapshot: Snapshot) -> int:
    if snapshot.rectifier:
        return MONITOR_OK
    return MONITOR_DC_ABSENT if snapshot.inputs.v48 == 1 else MONITOR_SMU_COMLOST


def _bms(snapshot: Snapshot) -> Iterator[tuple[str, str]]:
    packs = [pack for pack in snapshot.bms_packs if 1 <= pack.slot <= MAX_SLOTS]
    if not packs:
        yield from _empty_pack(snapshot.empty_bms)
        return
    for pack in sorted(packs, key=lambda item: item.slot):
        yield from _pack(pack, snapshot.bms_brand)


def _pack(pack: BmsPack, brand: str) -> Iterator[tuple[str, str]]:
    fmt = BMS_FORMATS.get(f"{brand}_{pack.protocol}".upper(), BMS_FORMATS.get(brand.upper()))
    fmt = fmt or DEFAULT_BMS_FORMAT
    prefix = "battery_bank.data."
    n = pack.slot
    yield f"{prefix}com_bms{n}", "0"
    yield f"{prefix}sn_bms{n}", pack.sn
    yield f"{prefix}brand_bms{n}", brand
    yield f"{prefix}volt_bms{n}", format(pack.volt, fmt.volt)
    yield f"{prefix}curr_bms{n}", format(pack.curr, fmt.curr)
    yield f"{prefix}rem_capacity_bms{n}", f"{pack.rem_capacity_mah:.0f}"
    yield f"{prefix}capacity_bms{n}", f"{pack.capacity_mah:.0f}"
    yield f"{prefix}soc_bms{n}", format(pack.soc, fmt.soc)
    yield f"{prefix}soh_bms{n}", format(pack.soh, fmt.soh)
    yield f"{prefix}amb_temp_bms{n}", format(pack.amb_temp, fmt.amb_temp)
    yield f"{prefix}mos_temp_bms{n}", format(pack.mos_temp, fmt.mos_temp)


def _empty_pack(empty: EmptyBmsPack) -> Iterator[tuple[str, str]]:
    prefix = "battery_bank.data."
    yield f"{prefix}com_bms1", str(empty.com)
    yield f"{prefix}sn_bms1", "-"
    yield f"{prefix}brand_bms1", empty.brand
    for name in (
        "volt",
        "curr",
        "rem_capacity",
        "capacity",
        "soc",
        "soh",
        "amb_temp",
        "mos_temp",
    ):
        yield f"{prefix}{name}_bms1", "0"
