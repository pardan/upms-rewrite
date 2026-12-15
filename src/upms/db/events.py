from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, insert, select

from upms.db.schema import event_log


@dataclass(frozen=True)
class Event:
    ts: datetime
    detail: dict[str, Any]


def log_event(
    connection: Connection,
    service: str,
    event: str,
    ts: datetime,
    detail: dict[str, Any] | None = None,
) -> None:
    connection.execute(insert(event_log).values(ts=ts, service=service, event=event, detail=detail))


def events_since(connection: Connection, event: str, since: datetime) -> list[Event]:
    rows = connection.execute(
        select(event_log.c.ts, event_log.c.detail)
        .where(event_log.c.event == event, event_log.c.ts >= since)
        .order_by(event_log.c.ts, event_log.c.id)
    )
    return [Event(row.ts, row.detail or {}) for row in rows]
