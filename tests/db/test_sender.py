from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from sqlalchemy import Engine, delete, insert, select

from upms.db import outbox
from upms.db.schema import link_status
from upms.db.schema import outbox as outbox_table
from upms.db.settings import save_setting
from upms.mqtt import PublishError
from upms.services.sender import SenderService

NOW = datetime(2026, 12, 15, 8, 0, 0)


class FakePublisher:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.connect_error: str | None = None
        self.fail_on: set[str] = set()

    def ensure_connected(self) -> None:
        if self.connect_error:
            raise PublishError(self.connect_error)

    def publish(self, topic: str, payload: str) -> None:
        if payload in self.fail_on:
            raise PublishError("no PUBACK before timeout")
        self.sent.append(payload)

    def close(self) -> None:
        pass


@pytest.fixture
def clean(engine: Engine) -> Iterator[Engine]:
    with engine.begin() as connection:
        connection.execute(delete(outbox_table))
        connection.execute(delete(link_status))
    yield engine


def enqueue(engine: Engine, *payloads: str) -> None:
    with engine.begin() as connection:
        for payload in payloads:
            outbox.enqueue(connection, "zabbix/test", payload)


def rows(engine: Engine) -> list[tuple[str, int, datetime | None]]:
    with engine.connect() as connection:
        result = connection.execute(
            select(
                outbox_table.c.payload, outbox_table.c.attempts, outbox_table.c.sent_at
            ).order_by(outbox_table.c.id)
        )
        return [(row.payload, row.attempts, row.sent_at) for row in result]


def link(engine: Engine) -> tuple[bool, datetime | None, str | None]:
    with engine.connect() as connection:
        row = connection.execute(select(link_status)).one()
    return row.online, row.last_success_at, row.last_error


def make_sender(engine: Engine, publisher: FakePublisher) -> SenderService:
    return SenderService(engine, publisher, now=lambda: NOW, monotonic=lambda: 0.0)


def test_sends_in_order_and_marks_online(clean: Engine) -> None:
    publisher = FakePublisher()
    enqueue(clean, "a", "b", "c")

    make_sender(clean, publisher).tick()

    assert publisher.sent == ["a", "b", "c"]
    assert [sent_at for _, _, sent_at in rows(clean)] == [NOW, NOW, NOW]
    assert link(clean) == (True, NOW, None)


def test_failure_keeps_order_and_data(clean: Engine) -> None:
    publisher = FakePublisher()
    publisher.fail_on = {"b"}
    enqueue(clean, "a", "b", "c")
    sender = make_sender(clean, publisher)

    sender.tick()

    assert publisher.sent == ["a"]
    assert rows(clean) == [("a", 1, NOW), ("b", 1, None), ("c", 0, None)]
    assert link(clean) == (False, NOW, "no PUBACK before timeout")

    publisher.fail_on.clear()
    sender.tick()

    assert publisher.sent == ["a", "b", "c"]
    assert link(clean)[0] is True


def test_connect_failure_touches_no_message(clean: Engine) -> None:
    publisher = FakePublisher()
    publisher.connect_error = "connect failed: timed out"
    enqueue(clean, "a")

    make_sender(clean, publisher).tick()

    assert rows(clean) == [("a", 0, None)]
    assert link(clean) == (False, None, "connect failed: timed out")


def test_empty_outbox_still_reports_link(clean: Engine) -> None:
    make_sender(clean, FakePublisher()).tick()

    assert link(clean) == (True, NOW, None)


def test_purge_removes_only_old_sent(clean: Engine) -> None:
    old = NOW - timedelta(days=31)
    with clean.begin() as connection:
        save_setting(connection, "retention_days", 30)
        connection.execute(
            insert(outbox_table),
            [
                {"topic": "t", "payload": "old-sent", "created_at": old, "sent_at": old},
                {"topic": "t", "payload": "old-unsent", "created_at": old, "sent_at": None},
                {"topic": "t", "payload": "new-sent", "created_at": NOW, "sent_at": NOW},
            ],
        )
    publisher = FakePublisher()
    publisher.connect_error = "offline"

    make_sender(clean, publisher).tick()

    assert [payload for payload, _, _ in rows(clean)] == ["old-unsent", "new-sent"]
