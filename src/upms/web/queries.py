from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Connection, and_, func, select, true

from upms.db.schema import (
    alarm,
    device,
    event_log,
    latest_reading,
    link_status,
    modem_status,
    outbox,
    power_status,
    reading,
    user,
)
from upms.db.settings import load_settings

STALE_AFTER_POLLS = 3
REMOTE_EVENTS = ("remote_open", "remote_close", "remote_failed")
DEVICE_KIND_LABELS = {"bms": "BMS", "rectifier": "Rectifier", "sensor": "Sensor", "di": "DI"}


@dataclass(frozen=True)
class DeviceView:
    id: int
    kind: str
    brand: str
    address: int | None
    port: str | None
    enabled: bool
    poll_interval_s: int
    options: dict[str, Any]
    ts: datetime | None
    data: dict[str, Any]
    stale: bool

    @property
    def label(self) -> str:
        name = f"{DEVICE_KIND_LABELS.get(self.kind, self.kind)} {self.brand}"
        return f"{name} {self.address}" if self.kind == "bms" and self.address else name

    @property
    def responding(self) -> bool:
        return self.ts is not None and not self.stale


@dataclass(frozen=True)
class AlarmView:
    id: int
    device_label: str
    code: str
    level: str
    started_at: datetime
    ended_at: datetime | None


@dataclass(frozen=True)
class Header:
    site_name: str
    serial_number: str
    online: bool | None
    last_success_at: datetime | None
    active_alarms: int
    remote_until: datetime | None
    now: datetime


@dataclass
class Dashboard:
    alarms: list[AlarmView]
    devices: list[DeviceView]
    modem: dict[str, Any] | None
    last_sent_at: datetime | None
    dc_absent: bool | None
    power_state: str | None
    readouts: dict[str, Any] = field(default_factory=dict)


def devices(connection: Connection, now: datetime, kind: str | None = None) -> list[DeviceView]:
    query = (
        select(device, latest_reading.c.ts, latest_reading.c.data)
        .select_from(device.outerjoin(latest_reading))
        .order_by(device.c.kind, device.c.address, device.c.id)
    )
    if kind:
        query = query.where(device.c.kind == kind)
    views = []
    for row in connection.execute(query):
        stale_after = timedelta(seconds=row.poll_interval_s * STALE_AFTER_POLLS)
        views.append(
            DeviceView(
                row.id,
                row.kind,
                row.brand,
                row.address,
                row.port,
                bool(row.enabled),
                row.poll_interval_s,
                row.options or {},
                row.ts,
                row.data or {},
                row.ts is None or now - row.ts > stale_after,
            )
        )
    return views


def remote_until(connection: Connection, now: datetime) -> datetime | None:
    row = connection.execute(
        select(event_log.c.ts, event_log.c.event, event_log.c.detail)
        .where(event_log.c.event.in_(REMOTE_EVENTS))
        .order_by(event_log.c.ts.desc(), event_log.c.id.desc())
        .limit(1)
    ).first()
    if row is None or row.event != "remote_open":
        return None
    until: datetime = row.ts + timedelta(minutes=int((row.detail or {}).get("duration_min", 0)))
    return until if until > now else None


def header(connection: Connection, now: datetime) -> Header:
    settings = load_settings(connection)
    link = connection.execute(select(link_status)).first()
    active = connection.execute(
        select(func.count()).select_from(alarm).where(alarm.c.ended_at.is_(None))
    ).scalar_one()
    return Header(
        site_name=str(settings.get("site.name") or settings.get("site.id") or ""),
        serial_number=str(settings.get("site.serial_number", "")),
        online=None if link is None else bool(link.online),
        last_success_at=None if link is None else link.last_success_at,
        active_alarms=int(active),
        remote_until=remote_until(connection, now),
        now=now,
    )


def alarms(
    connection: Connection,
    active_only: bool,
    since: datetime | None = None,
    until: datetime | None = None,
    device_id: int | None = None,
    limit: int = 500,
) -> list[AlarmView]:
    conditions: list[ColumnElement[bool]] = []
    if active_only:
        conditions.append(alarm.c.ended_at.is_(None))
    if since:
        conditions.append(alarm.c.started_at >= since)
    if until:
        conditions.append(alarm.c.started_at < until)
    if device_id:
        conditions.append(alarm.c.device_id == device_id)
    rows = connection.execute(
        select(alarm, device.c.kind, device.c.brand, device.c.address)
        .join(device)
        .where(and_(true(), *conditions))
        .order_by(alarm.c.started_at.desc())
        .limit(limit)
    )
    result = []
    for row in rows:
        name = f"{DEVICE_KIND_LABELS.get(row.kind, row.kind)} {row.brand}"
        if row.kind == "bms" and row.address:
            name = f"{name} {row.address}"
        result.append(AlarmView(row.id, name, row.code, row.level, row.started_at, row.ended_at))
    return result


def dashboard(connection: Connection, now: datetime) -> Dashboard:
    modem = connection.execute(select(modem_status)).first()
    power = connection.execute(select(power_status)).first()
    last_sent = connection.execute(select(func.max(outbox.c.sent_at))).scalar_one()
    return Dashboard(
        alarms=alarms(connection, active_only=True, limit=50),
        devices=devices(connection, now),
        modem=None if modem is None else dict(modem._mapping),
        last_sent_at=last_sent,
        dc_absent=None if power is None else bool(power.dc_absent),
        power_state=None if power is None else power.state,
    )


def events(
    connection: Connection,
    event: str | None = None,
    since: datetime | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    query = select(event_log).order_by(event_log.c.ts.desc(), event_log.c.id.desc()).limit(limit)
    if event:
        query = query.where(event_log.c.event == event)
    if since:
        query = query.where(event_log.c.ts >= since)
    return [dict(row._mapping) for row in connection.execute(query)]


def event_names(connection: Connection) -> list[str]:
    return list(
        connection.execute(
            select(event_log.c.event).distinct().order_by(event_log.c.event)
        ).scalars()
    )


def history(
    connection: Connection, device_id: int, since: datetime, until: datetime, limit: int = 5000
) -> list[tuple[datetime, dict[str, Any]]]:
    rows = connection.execute(
        select(reading.c.ts, reading.c.data)
        .where(reading.c.device_id == device_id, reading.c.ts >= since, reading.c.ts < until)
        .order_by(reading.c.ts)
        .limit(limit)
    )
    return [(row.ts, row.data or {}) for row in rows]


def users(connection: Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        select(user.c.id, user.c.username, user.c.role, user.c.enabled).order_by(user.c.username)
    )
    return [dict(row._mapping) for row in rows]
