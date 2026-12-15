import json
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, delete, insert, select

from upms.db.schema import alarm, device, latest_reading, outbox, reading, setting
from upms.db.settings import save_setting
from upms.payload.snapshot import PayloadConfigError, enqueue_nms_payload

NOW = datetime(2026, 12, 15)
FIXTURES = Path(__file__).parents[1] / "fixtures" / "nms"


@pytest.fixture
def db(engine: Engine) -> Iterator[Engine]:
    with engine.begin() as connection:
        for table in (outbox, latest_reading, reading, alarm, device, setting):
            connection.execute(delete(table))
        save_setting(connection, "nms.topic", "zabbix/hariff")
        save_setting(connection, "nms.host_id", "PST-TEST001")
    yield engine


def add_device(engine: Engine, kind: str, brand: str, address: int | None = None) -> int:
    with engine.begin() as connection:
        result = connection.execute(
            insert(device).values(kind=kind, brand=brand, address=address, poll_interval_s=10)
        )
    assert result.inserted_primary_key is not None
    return int(result.inserted_primary_key[0])


def add_reading(engine: Engine, device_id: int, data: dict[str, Any], age_s: int = 0) -> None:
    with engine.begin() as connection:
        connection.execute(
            insert(latest_reading).values(
                device_id=device_id, ts=NOW - timedelta(seconds=age_s), data=data
            )
        )


def queued(engine: Engine) -> tuple[str, str]:
    with engine.connect() as connection:
        row = connection.execute(select(outbox.c.topic, outbox.c.payload)).one()
    return row.topic, row.payload


def values(payload: str) -> dict[str, str]:
    return {item["key"]: item["val"] for item in json.loads(payload)["data"]}


def test_bench_without_devices_matches_legacy(db: Engine) -> None:
    add_device(db, "rectifier", "HUAWEI")
    add_device(db, "sensor", "TH", 30)
    add_device(db, "di", "GPIO")
    for address in (1, 2, 3):
        add_device(db, "bms", "ZTT", address)

    with db.begin() as connection:
        enqueue_nms_payload(connection, NOW)

    topic, payload = queued(db)
    assert topic == "zabbix/hariff"
    assert payload == (FIXTURES / "legacy-all-lost.json").read_text().strip()


def test_fresh_readings_are_used_and_stale_ignored(db: Engine) -> None:
    sensor = add_device(db, "sensor", "TH", 30)
    di = add_device(db, "di", "GPIO")
    pack1 = add_device(db, "bms", "ZTT", 1)
    pack2 = add_device(db, "bms", "ZTT", 2)
    add_reading(db, sensor, {"temp_c": 55.0, "hum_pct": 60.0})
    add_reading(
        db,
        di,
        {"door": 1, "door_alarm": 1, "batt_stolen": 0, "batt_stolen_alarm": 0, "v48": 1},
    )
    pack_data = {
        "sn": "ZTT-A",
        "volt": 53.2,
        "curr": 1.5,
        "rem_capacity_mah": 90000,
        "capacity_mah": 100000,
        "soc": 90,
        "soh": 99,
        "amb_temp": 27,
        "mos_temp": 29,
    }
    add_reading(db, pack1, pack_data, age_s=39)
    add_reading(db, pack2, {**pack_data, "sn": "ZTT-B"}, age_s=41)

    with db.begin() as connection:
        enqueue_nms_payload(connection, NOW)

    data = values(queued(db)[1])
    assert data["environment.data.temp_rack"] == "55.0"
    assert data["environment_alarm.data.temp_rack_status"] == "2"
    assert data["digital_input.data.door_cabinet_alarm"] == "1"
    assert data["rectifier_alarm.data.monitor_system"] == "1"
    assert data["battery_bank.data.sn_bms1"] == "ZTT-A"
    assert "battery_bank.data.sn_bms2" not in data


def test_missing_topic_is_rejected(db: Engine) -> None:
    with db.begin() as connection:
        save_setting(connection, "nms.topic", "")
        with pytest.raises(PayloadConfigError):
            enqueue_nms_payload(connection, NOW)
