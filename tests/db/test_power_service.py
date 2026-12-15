from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta

import pytest
from sqlalchemy import Engine, delete, select

from upms.db import commands
from upms.db.schema import command, event_log, power_status, setting
from upms.db.settings import save_setting
from upms.services.power import SAFE, PowerService, SystemPowerActions

T0 = datetime(2026, 12, 15, 8, 0)


class FakeActions:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def enter_safe_state(self) -> None:
        self.calls.append("enter")

    def leave_safe_state(self) -> None:
        self.calls.append("leave")

    def reboot(self) -> None:
        self.calls.append("reboot")


class Harness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.clock = 0.0
        self.dc_absent = False
        self.actions = FakeActions()
        self.service = PowerService(
            engine,
            lambda: self.dc_absent,
            self.actions,
            now=lambda: T0 + timedelta(seconds=self.clock),
            monotonic=lambda: self.clock,
        )

    def run_until(self, seconds: float) -> None:
        while self.clock < seconds:
            self.service.tick()
            self.clock += 1

    def events(self) -> list[str]:
        with self.engine.connect() as connection:
            return list(
                connection.execute(select(event_log.c.event).order_by(event_log.c.id)).scalars()
            )


@pytest.fixture
def harness(engine: Engine) -> Iterator[Harness]:
    with engine.begin() as connection:
        for table in (command, event_log, power_status, setting):
            connection.execute(delete(table))
        save_setting(connection, "power.safe_after_s", 60)
        save_setting(connection, "power.resume_after_s", 10)
    yield Harness(engine)


def test_short_outage_does_not_enter_safe_state(harness: Harness) -> None:
    harness.run_until(5)
    harness.dc_absent = True
    harness.run_until(50)
    harness.dc_absent = False
    harness.run_until(60)

    assert harness.actions.calls == []
    assert harness.events() == ["dc_absent", "dc_restored"]


def test_long_outage_enters_and_leaves_safe_state(harness: Harness) -> None:
    harness.run_until(5)
    harness.dc_absent = True
    harness.run_until(70)
    assert harness.service.state == SAFE
    assert harness.actions.calls == ["enter"]
    assert harness.events() == ["dc_absent", "safe_state_enter"]

    harness.dc_absent = False
    harness.run_until(75)
    assert harness.actions.calls == ["enter"]
    harness.run_until(90)

    assert harness.actions.calls == ["enter", "leave"]
    assert harness.events() == [
        "dc_absent",
        "safe_state_enter",
        "dc_restored",
        "safe_state_leave",
    ]
    with harness.engine.connect() as connection:
        row = connection.execute(select(power_status)).one()
    assert (row.state, row.dc_absent) == ("normal", False)


def test_disabled_safe_state(harness: Harness) -> None:
    with harness.engine.begin() as connection:
        save_setting(connection, "power.safe_state_enabled", False)
    harness.dc_absent = True

    harness.run_until(200)

    assert harness.actions.calls == []


def test_reboot_command(harness: Harness) -> None:
    with harness.engine.begin() as connection:
        commands.submit(connection, "reboot", "dmt")

    harness.run_until(2)

    assert harness.actions.calls == ["reboot"]
    with harness.engine.connect() as connection:
        assert connection.execute(select(command.c.status)).scalar_one() == "done"
    assert "reboot" in harness.events()


def test_system_actions_sequence() -> None:
    calls: list[list[str]] = []

    def runner(arguments: Sequence[str]) -> int:
        calls.append(list(arguments))
        return 0

    actions = SystemPowerActions(runner)
    actions.enter_safe_state()
    actions.leave_safe_state()

    assert calls[-6:] == [
        ["systemctl", "stop", "mariadb.service"],
        ["sync"],
        ["mount", "-o", "remount,ro", "/data"],
        ["mount", "-o", "remount,rw", "/data"],
        ["systemctl", "start", "mariadb.service"],
        ["systemctl", "start", "upms.target"],
    ]
