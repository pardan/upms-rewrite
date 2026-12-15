from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, insert, select, update

from upms.db.schema import alarm


@dataclass(frozen=True)
class AlarmKey:
    device_id: int
    code: str


def active_alarms(connection: Connection) -> dict[AlarmKey, int]:
    rows = connection.execute(
        select(alarm.c.id, alarm.c.device_id, alarm.c.code).where(alarm.c.ended_at.is_(None))
    )
    return {AlarmKey(row.device_id, row.code): row.id for row in rows}


def sync_alarms(
    connection: Connection, wanted: dict[AlarmKey, str], now: datetime
) -> tuple[list[AlarmKey], list[AlarmKey]]:
    current = active_alarms(connection)
    started = [key for key in wanted if key not in current]
    ended = [key for key in current if key not in wanted]
    if started:
        connection.execute(
            insert(alarm),
            [
                {"device_id": k.device_id, "code": k.code, "level": wanted[k], "started_at": now}
                for k in started
            ],
        )
    if ended:
        connection.execute(
            update(alarm).where(alarm.c.id.in_([current[k] for k in ended])).values(ended_at=now)
        )
    return started, ended
