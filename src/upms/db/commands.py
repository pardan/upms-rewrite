from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, insert, select, update

from upms.db.schema import command


@dataclass(frozen=True)
class Command:
    id: int
    kind: str
    args: dict[str, Any]
    created_by: str


def submit(
    connection: Connection, kind: str, created_by: str, args: dict[str, Any] | None = None
) -> int:
    result = connection.execute(insert(command).values(kind=kind, args=args, created_by=created_by))
    if result.inserted_primary_key is None:
        raise RuntimeError("command insert returned no id")
    return int(result.inserted_primary_key[0])


def claim_next(connection: Connection, kinds: Iterable[str]) -> Command | None:
    row = connection.execute(
        select(command.c.id, command.c.kind, command.c.args, command.c.created_by)
        .where(command.c.status == "pending", command.c.kind.in_(list(kinds)))
        .order_by(command.c.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).first()
    if row is None:
        return None
    connection.execute(update(command).where(command.c.id == row.id).values(status="running"))
    return Command(row.id, row.kind, row.args or {}, row.created_by)


def finish(
    connection: Connection, command_id: int, ok: bool, finished_at: datetime, result: str = ""
) -> None:
    connection.execute(
        update(command)
        .where(command.c.id == command_id)
        .values(status="done" if ok else "failed", finished_at=finished_at, result=result)
    )
