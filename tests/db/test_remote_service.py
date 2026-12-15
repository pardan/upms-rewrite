import json
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from sqlalchemy import Engine, delete, select

from upms.db.schema import command, event_log
from upms.db.settings import save_setting
from upms.services.remote import RemoteService

T0 = datetime(2026, 12, 15, 8, 0)


class FakeTunnel:
    def __init__(self) -> None:
        self.running = False
        self.fail = False
        self.starts = 0

    def start(self) -> None:
        if self.fail:
            raise OSError("frpc missing")
        self.starts += 1
        self.running = True

    def stop(self) -> None:
        self.running = False


class Harness:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.now = T0
        self.inbox: list[bytes] = []
        self.reports: list[dict[str, object]] = []
        self.tunnel = FakeTunnel()
        self.service = RemoteService(
            engine,
            self.tunnel,
            self.take_inbox,
            lambda _topic, payload: self.reports.append(json.loads(payload)),
            19765,
            now=lambda: self.now,
        )

    def take_inbox(self) -> list[bytes]:
        messages, self.inbox = self.inbox, []
        return messages

    def tick_at(self, minutes: float) -> None:
        self.now = T0 + timedelta(minutes=minutes)
        self.service.tick()

    def commands(self) -> list[tuple[str, str, str]]:
        with self.engine.connect() as connection:
            rows = connection.execute(
                select(command.c.kind, command.c.status, command.c.created_by).order_by(
                    command.c.id
                )
            )
            return [(row.kind, row.status, row.created_by) for row in rows]

    def events(self) -> list[str]:
        with self.engine.connect() as connection:
            rows = connection.execute(select(event_log.c.event).order_by(event_log.c.id))
            return [row.event for row in rows]


@pytest.fixture
def harness(engine: Engine) -> Iterator[Harness]:
    with engine.begin() as connection:
        connection.execute(delete(command))
        connection.execute(delete(event_log))
    yield Harness(engine)


def test_remote_open_closes_after_duration(harness: Harness) -> None:
    harness.inbox.append(b'{"remote": "connect", "duration": 10}')

    harness.tick_at(0)
    assert harness.tunnel.running
    harness.tick_at(9)
    assert harness.tunnel.running
    harness.tick_at(10)

    assert not harness.tunnel.running
    assert harness.commands() == [("remote_open", "done", "dmt")]
    assert harness.events() == ["remote_open", "remote_close"]
    assert [r["status"] for r in harness.reports] == ["online", "offline"]
    assert harness.reports[0] == {
        "port": 19765,
        "remote": "connect",
        "duration": 10,
        "status": "online",
    }


def test_disconnect_command_stops_early(harness: Harness) -> None:
    harness.inbox.append(b'{"remote": "connect", "duration": 30}')
    harness.tick_at(0)
    harness.inbox.append(b'{"remote": "disconnect"}')
    harness.tick_at(1)

    assert not harness.tunnel.running
    assert harness.events() == ["remote_open", "remote_close"]


def test_reboot_is_queued_for_power_service(harness: Harness) -> None:
    harness.inbox.append(b'{"set": "reboot"}')

    harness.tick_at(0)

    assert harness.commands() == [("reboot", "pending", "dmt")]


def test_invalid_command_is_logged_not_queued(harness: Harness) -> None:
    harness.inbox.append(b'{"set": "shell"}')

    harness.tick_at(0)

    assert harness.commands() == []
    assert harness.events() == ["remote_rejected"]


def test_tunnel_start_failure_fails_command(harness: Harness) -> None:
    harness.tunnel.fail = True
    harness.inbox.append(b'{"remote": "connect", "duration": 5}')

    harness.tick_at(0)

    assert harness.commands() == [("remote_open", "failed", "dmt")]
    assert harness.reports[-1]["status"] == "offline"


def test_frpc_exit_is_detected(harness: Harness) -> None:
    harness.inbox.append(b'{"remote": "connect", "duration": 5}')
    harness.tick_at(0)
    harness.tunnel.running = False

    harness.tick_at(1)

    assert harness.events() == ["remote_open", "remote_failed"]
    harness.tick_at(2)
    assert harness.events() == ["remote_open", "remote_failed"]


def test_get_parameter_publishes_nms_payload(harness: Harness, engine: Engine) -> None:
    with engine.begin() as connection:
        save_setting(connection, "nms.host_id", "PST-TEST001")
    harness.inbox.append(b'{"get": "parameter", "host": "evil.example"}')

    harness.tick_at(0)

    assert harness.reports[-1]["host"] == "PST-TEST001"
    assert harness.events() == ["parameter_sent"]
    assert harness.commands() == []
