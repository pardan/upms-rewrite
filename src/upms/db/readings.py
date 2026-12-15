from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, delete, insert, select
from sqlalchemy.dialects.mysql import insert as mysql_insert

from upms.db.schema import device, latest_reading, reading


@dataclass(frozen=True)
class DeviceRow:
    id: int
    kind: str
    brand: str
    address: int | None
    port: str | None
    enabled: bool
    poll_interval_s: int
    options: dict[str, Any]


@dataclass(frozen=True)
class DeviceReading:
    device_id: int
    ts: datetime
    data: dict[str, Any]


def load_devices(connection: Connection) -> list[DeviceRow]:
    rows = connection.execute(select(device).order_by(device.c.id))
    return [
        DeviceRow(
            row.id,
            row.kind,
            row.brand,
            row.address,
            row.port,
            bool(row.enabled),
            row.poll_interval_s,
            row.options or {},
        )
        for row in rows
    ]


def save_readings(connection: Connection, readings: list[DeviceReading]) -> None:
    if not readings:
        return
    rows = [{"device_id": r.device_id, "ts": r.ts, "data": r.data} for r in readings]
    connection.execute(insert(reading), rows)
    statement = mysql_insert(latest_reading).values(rows)
    connection.execute(
        statement.on_duplicate_key_update(ts=statement.inserted.ts, data=statement.inserted.data)
    )


def purge_readings_before(connection: Connection, cutoff: datetime) -> int:
    return connection.execute(delete(reading).where(reading.c.ts < cutoff)).rowcount
