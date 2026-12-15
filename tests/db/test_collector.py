import json
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from sqlalchemy import Engine, delete, insert, select

from upms.db.readings import DeviceRow
from upms.db.schema import alarm, device, latest_reading, outbox, reading, setting
from upms.db.settings import save_setting
from upms.drivers.base import DriverError, Reading
from upms.services.collector import CollectorService

T0 = datetime(2026, 12, 15, 8, 0)


class FakeDriver:
    kind = "sensor"
    brand = "TH"

    def __init__(self) -> None:
        self.values = {"temp_c": 25.0, "hum_pct": 60.0}
        self.fail = False
        self.reads = 0

    def read(self) -> Reading:
        self.reads += 1
        if self.fail:
            raise DriverError("no reply")
        return Reading(dict(self.values))


class Harness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.clock = 0.0
        self.driver = FakeDriver()
        self.service = CollectorService(
            engine,
            self.build,
            now=lambda: T0 + timedelta(seconds=self.clock),
            monotonic=lambda: self.clock,
        )

    def build(self, row: DeviceRow) -> FakeDriver | None:
        return self.driver if row.kind == "sensor" else None

    def run_until(self, seconds: float, step: float = 1.0) -> None:
        while self.clock < seconds:
            self.service.tick()
            self.clock += step

    def alarms(self) -> list[tuple[str, bool]]:
        with self.engine.connect() as connection:
            rows = connection.execute(select(alarm.c.code, alarm.c.ended_at).order_by(alarm.c.id))
            return [(row.code, row.ended_at is None) for row in rows]

    def count(self, table: object) -> int:
        with self.engine.connect() as connection:
            return len(connection.execute(select(table)).all())  # type: ignore[call-overload]


@pytest.fixture
def harness(engine: Engine) -> Iterator[Harness]:
    with engine.begin() as connection:
        for table in (outbox, alarm, latest_reading, reading, device, setting):
            connection.execute(delete(table))
        connection.execute(
            insert(device).values(kind="sensor", brand="TH", address=30, poll_interval_s=10)
        )
        save_setting(connection, "nms.topic", "zabbix/test")
        save_setting(connection, "nms.host_id", "TEST")
        save_setting(connection, "nms.interval_min", 1)
    yield Harness(engine)


def test_polls_on_interval_and_stores_readings(harness: Harness) -> None:
    harness.run_until(25)

    assert harness.driver.reads == 3
    assert harness.count(reading) == 3
    assert harness.count(latest_reading) == 1


def test_threshold_alarm_opens_and_closes(harness: Harness) -> None:
    harness.driver.values["temp_c"] = 55.0
    harness.run_until(5)
    assert harness.alarms() == [("temp_high", True)]

    harness.driver.values["temp_c"] = 30.0
    harness.run_until(15)
    assert harness.alarms() == [("temp_high", False)]


def test_comm_lost_after_stale_window(harness: Harness) -> None:
    harness.run_until(5)
    harness.driver.fail = True

    harness.run_until(40)
    assert harness.alarms() == []
    harness.run_until(50)
    assert harness.alarms() == [("comm_lost", True)]


def test_payload_queued_on_alarm_and_interval(harness: Harness) -> None:
    harness.driver.values["temp_c"] = 55.0
    harness.run_until(5)
    assert harness.count(outbox) == 1

    harness.run_until(65)
    with harness.engine.connect() as connection:
        payloads = connection.execute(select(outbox.c.payload)).scalars().all()
    assert len(payloads) == 2
    data = {e["key"]: e["val"] for e in json.loads(payloads[-1])["data"]}
    assert data["environment.data.temp_rack"] == "55.0"
    assert data["environment_alarm.data.temp_rack_status"] == "2"
