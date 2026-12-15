from collections.abc import Callable, Iterator
from datetime import datetime, timedelta

import pytest
from sqlalchemy import Engine, delete, insert, select

from upms.db import commands
from upms.db.schema import alarm, command, device, event_log, link_status, modem_status, setting
from upms.hw.modem import ModemError, ModemInfo
from upms.services.led import SiteState, read_site_state
from upms.services.network import NetworkService

T0 = datetime(2026, 12, 15, 0, 0)
INFO = ModemInfo("TSEL", "LTE (4G)", 4, -71, -95, -11.0, 8.0, 500, 1500)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def advance(self, minutes: float) -> None:
        self.now += timedelta(minutes=minutes)


class Harness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.clock = Clock()
        self.done: list[str] = []
        self.failing: set[str] = set()
        self.modem_down = False
        self.service = NetworkService(
            engine,
            self.read_modem,
            {step: self.action(step) for step in ("api_reboot", "usb_reset", "relay_cycle")},
            now=lambda: self.clock.now,
        )

    def read_modem(self) -> ModemInfo:
        if self.modem_down:
            raise ModemError("timed out")
        return INFO

    def action(self, step: str) -> Callable[[], None]:
        def run() -> None:
            if step in self.failing:
                raise OSError("device busy")
            self.done.append(step)

        return run

    def set_link(self, online: bool, last_success_at: datetime | None) -> None:
        with self.engine.begin() as connection:
            connection.execute(delete(link_status))
            connection.execute(
                insert(link_status).values(id=1, online=online, last_success_at=last_success_at)
            )

    def events(self) -> list[dict[str, object]]:
        with self.engine.connect() as connection:
            return [
                row.detail
                for row in connection.execute(select(event_log.c.detail).order_by(event_log.c.id))
            ]


@pytest.fixture
def harness(engine: Engine) -> Iterator[Harness]:
    with engine.begin() as connection:
        for table in (command, event_log, link_status, modem_status, setting):
            connection.execute(delete(table))
    yield Harness(engine)


def test_offline_walks_the_ladder(harness: Harness) -> None:
    harness.set_link(False, T0)

    for minutes in (5, 5, 1, 4, 5, 60):
        harness.clock.advance(minutes)
        harness.service.tick()

    assert harness.done == ["api_reboot", "usb_reset", "relay_cycle"]
    assert [event["step"] for event in harness.events()] == harness.done


def test_online_link_never_resets(harness: Harness) -> None:
    harness.set_link(True, T0)
    harness.clock.advance(120)

    harness.service.tick()

    assert harness.done == []


def test_missing_link_status_never_resets(harness: Harness) -> None:
    harness.clock.advance(120)

    harness.service.tick()

    assert harness.done == []


def test_failed_step_is_logged_and_ladder_continues(harness: Harness) -> None:
    harness.failing = {"api_reboot"}
    harness.set_link(False, T0)

    harness.clock.advance(10)
    harness.service.tick()
    harness.clock.advance(5)
    harness.service.tick()

    first, second = harness.events()
    assert first["ok"] is False
    assert first["error"] == "OSError: device busy"
    assert second["step"] == "usb_reset"


def test_reset_command_runs_and_finishes(harness: Harness) -> None:
    with harness.engine.begin() as connection:
        ok_id = commands.submit(connection, "modem_reset", "web:admin")
        bad_id = commands.submit(connection, "modem_reset", "web:admin", {"step": "usb_reset"})
    harness.failing = {"usb_reset"}

    harness.service.tick()

    with harness.engine.connect() as connection:
        rows = {
            row.id: (row.status, row.result)
            for row in connection.execute(select(command.c.id, command.c.status, command.c.result))
        }
    assert harness.done == ["relay_cycle"]
    assert rows[ok_id] == ("done", "")
    assert rows[bad_id] == ("failed", "OSError: device busy")


def test_modem_status_is_saved(harness: Harness) -> None:
    harness.service.tick()
    harness.modem_down = True
    harness.clock.advance(1)
    harness.service.tick()

    with harness.engine.connect() as connection:
        row = connection.execute(select(modem_status)).one()
    assert row.state == "unreachable"
    assert row.ts == T0 + timedelta(minutes=1)


def test_modem_status_values(harness: Harness) -> None:
    harness.service.tick()

    with harness.engine.connect() as connection:
        row = connection.execute(select(modem_status)).one()
    assert (row.state, row.operator, row.signal_dbm, row.data_used_bytes) == (
        "LTE (4G)",
        "TSEL",
        -71,
        2000,
    )


def test_led_state_follows_link_and_alarms(harness: Harness) -> None:
    assert read_site_state(harness.engine) is SiteState.OFFLINE
    harness.set_link(True, T0)
    assert read_site_state(harness.engine) is SiteState.NORMAL
    with harness.engine.begin() as connection:
        connection.execute(delete(alarm))
        result = connection.execute(
            insert(device).values(kind="sensor", brand="TH", poll_interval_s=10)
        )
        assert result.inserted_primary_key is not None
        device_id = result.inserted_primary_key[0]
        connection.execute(
            insert(alarm).values(
                device_id=device_id, code="temp_high", level="major", started_at=T0
            )
        )
    assert read_site_state(harness.engine) is SiteState.ALARM
    with harness.engine.begin() as connection:
        connection.execute(delete(alarm))
