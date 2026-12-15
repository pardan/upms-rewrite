import json
from datetime import UTC, datetime
from pathlib import Path

from upms.payload.nms import (
    BmsPack,
    DigitalInputs,
    EmptyBmsPack,
    Environment,
    Rectifier,
    RectifierModule,
    Snapshot,
    render,
)

FIXTURES = Path(__file__).parent / "fixtures" / "nms"
TS = int(datetime(2026, 12, 15, tzinfo=UTC).timestamp())
ALL_OK = dict.fromkeys(
    (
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
    ),
    0,
)


def lost_snapshot() -> Snapshot:
    return Snapshot(
        host="PST-TEST001",
        ts_s=TS,
        environment=Environment(None, 3, None, 3),
        inputs=DigitalInputs(),
        rectifier_brand="HUAWEI",
        rectifier=None,
        bms_brand="ZTT",
        empty_bms=EmptyBmsPack("ZTT", 1),
    )


def entries(payload: str) -> dict[str, str]:
    return {item["key"]: item["val"] for item in json.loads(payload)["data"]}


def test_matches_legacy_payload_byte_for_byte() -> None:
    expected = (FIXTURES / "legacy-all-lost.json").read_text().strip()

    assert render(lost_snapshot()) == expected


def test_dc_absent_when_48v_present_and_smu_lost() -> None:
    snapshot = lost_snapshot()
    snapshot = Snapshot(**{**snapshot.__dict__, "inputs": DigitalInputs(v48=1)})

    assert entries(render(snapshot))["rectifier_alarm.data.monitor_system"] == "1"


def test_live_values_and_formats() -> None:
    snapshot = Snapshot(
        host="CMH-001",
        ts_s=TS,
        environment=Environment(27.35, 0, 61.0, 0),
        inputs=DigitalInputs(door=1, door_alarm=1, v48=1),
        rectifier_brand="huawei",
        rectifier=Rectifier(
            bus_volt=53.456,
            rect_curr=12.5,
            batt_curr=-1.25,
            load_curr=13.75,
            load_consumption=1234.5,
            ac_curr=3.21,
            ac_volt=229.96,
            ac_phases=((229.96, 3.21),),
            dc_power=735.0,
            ac_power=760.4,
            status=ALL_OK,
            modules=(RectifierModule(2, "2102310ABC", 0), RectifierModule(1, "2102310XYZ", 0)),
        ),
        bms_brand="ZTT",
        bms_packs=(
            BmsPack(2, "ZTT2", 53.4, -1.234, 95000, 100000, 95.04, 99.0, 28.25, 30.0),
            BmsPack(1, "ZTT1", 53.41, 0.5, 96000, 100000, 96.0, 98.5, 28.0, 31.0, "v3"),
        ),
    )

    payload = render(snapshot)
    values = entries(payload)

    assert payload.startswith(f'{{ "ts": {TS}000000000, "host": "CMH-001", "data": [ ')
    assert values["environment.data.temp_rack"] == "27.4"
    assert values["rectifier.data.bus_volt"] == "53.46"
    assert values["rectifier.data.batt_curr"] == "-1.25"
    assert values["rectifier.data.ac_volt_l1"] == "230.0"
    assert "rectifier.data.ac_volt_l2" not in values
    assert values["rectifier.data.brand_rect"] == "HUAWEI"
    assert values["rectifier_alarm.data.monitor_system"] == "0"
    assert values["rectifier_alarm.data.smu_comlost"] == "0"
    assert values["battery_bank.data.curr_bms1"] == "0.5"
    assert values["battery_bank.data.soc_bms1"] == "96"
    assert values["battery_bank.data.soc_bms2"] == "95.0"
    assert values["battery_bank.data.curr_bms2"] == "-1.23"
    keys = list(values)
    assert keys.index("rectifier_module.data.sn_rect1") < keys.index(
        "rectifier_module.data.sn_rect2"
    )
    assert keys.index("battery_bank.data.com_bms1") < keys.index("battery_bank.data.com_bms2")


def test_strings_are_escaped() -> None:
    snapshot = Snapshot(**{**lost_snapshot().__dict__, "host": 'A"B'})

    assert json.loads(render(snapshot))["host"] == 'A"B'
