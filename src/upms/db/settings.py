from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import Connection, func, select
from sqlalchemy.dialects.mysql import insert

from upms.db.schema import setting, utcnow


def load_settings(connection: Connection) -> dict[str, Any]:
    rows = connection.execute(select(setting.c.key, setting.c.value))
    return {row.key: row.value for row in rows}


def settings_changed_at(connection: Connection) -> datetime | None:
    changed_at: datetime | None = connection.execute(
        select(func.max(setting.c.updated_at))
    ).scalar_one()
    return changed_at


def save_setting(connection: Connection, key: str, value: Any) -> None:
    now = utcnow()
    statement = insert(setting).values(key=key, value=value, updated_at=now)
    connection.execute(
        statement.on_duplicate_key_update(value=statement.inserted.value, updated_at=now)
    )
