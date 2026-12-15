from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, delete, insert, select, update

from upms.db.schema import link_status, outbox


@dataclass(frozen=True)
class OutboxMessage:
    id: int
    topic: str
    payload: str


def enqueue(connection: Connection, topic: str, payload: str) -> None:
    connection.execute(insert(outbox).values(topic=topic, payload=payload))


def pending_messages(connection: Connection, limit: int) -> list[OutboxMessage]:
    rows = connection.execute(
        select(outbox.c.id, outbox.c.topic, outbox.c.payload)
        .where(outbox.c.sent_at.is_(None))
        .order_by(outbox.c.id)
        .limit(limit)
    )
    return [OutboxMessage(row.id, row.topic, row.payload) for row in rows]


def mark_sent(connection: Connection, message_id: int, sent_at: datetime) -> None:
    connection.execute(
        update(outbox)
        .where(outbox.c.id == message_id)
        .values(sent_at=sent_at, attempts=outbox.c.attempts + 1)
    )


def record_failed_attempt(connection: Connection, message_id: int) -> None:
    connection.execute(
        update(outbox).where(outbox.c.id == message_id).values(attempts=outbox.c.attempts + 1)
    )


def purge_sent_before(connection: Connection, cutoff: datetime) -> int:
    result = connection.execute(
        delete(outbox).where(outbox.c.sent_at.is_not(None), outbox.c.sent_at < cutoff)
    )
    return result.rowcount


def set_link_online(connection: Connection, at: datetime) -> None:
    _upsert_link(connection, online=True, last_success_at=at, last_error=None)


def set_link_offline(connection: Connection, error: str) -> None:
    _upsert_link(connection, online=False, last_error=error[:255])


def _upsert_link(connection: Connection, **values: object) -> None:
    updated = connection.execute(update(link_status).where(link_status.c.id == 1).values(**values))
    if updated.rowcount == 0:
        connection.execute(insert(link_status).values(id=1, **values))
