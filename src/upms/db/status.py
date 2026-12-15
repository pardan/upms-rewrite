from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Connection, insert, select, update

from upms.db.schema import link_status, modem_status


@dataclass(frozen=True)
class LinkStatus:
    online: bool
    last_success_at: datetime | None


def read_link_status(connection: Connection) -> LinkStatus | None:
    row = connection.execute(
        select(link_status.c.online, link_status.c.last_success_at).where(link_status.c.id == 1)
    ).first()
    return LinkStatus(bool(row.online), row.last_success_at) if row else None


def save_modem_status(
    connection: Connection,
    ts: datetime,
    state: str,
    operator: str | None = None,
    signal_dbm: int | None = None,
    data_used_bytes: int | None = None,
) -> None:
    values = {
        "ts": ts,
        "state": state,
        "operator": operator,
        "signal_dbm": signal_dbm,
        "data_used_bytes": data_used_bytes,
    }
    updated = connection.execute(update(modem_status).where(modem_status.c.id == 1).values(values))
    if updated.rowcount == 0:
        connection.execute(insert(modem_status).values(id=1, **values))
