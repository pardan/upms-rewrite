from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)
from sqlalchemy.dialects.mysql import DATETIME

DEVICE_KINDS = ("bms", "rectifier", "sensor", "di")
USER_ROLES = ("admin", "operator", "viewer")
COMMAND_STATUSES = ("pending", "running", "done", "failed")

metadata = MetaData(
    naming_convention={
        "ix": "ix_%(table_name)s_%(column_0_N_name)s",
        "uq": "uq_%(table_name)s_%(column_0_N_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    }
)

Timestamp = DATETIME(fsp=3)


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _one_of(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({quoted})"


device = Table(
    "device",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("kind", String(16), nullable=False),
    Column("brand", String(32), nullable=False),
    Column("address", Integer),
    Column("port", String(64)),
    Column("enabled", Boolean, nullable=False, default=True),
    Column("poll_interval_s", Integer, nullable=False, default=10),
    Column("options", JSON),
    CheckConstraint(_one_of("kind", DEVICE_KINDS), name="kind"),
    CheckConstraint("poll_interval_s > 0", name="poll_interval_s"),
)

reading = Table(
    "reading",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("ts", Timestamp, nullable=False),
    Column("device_id", ForeignKey("device.id"), nullable=False),
    Column("data", JSON, nullable=False),
    Index(None, "device_id", "ts"),
    Index(None, "ts"),
)

latest_reading = Table(
    "latest_reading",
    metadata,
    Column("device_id", ForeignKey("device.id"), primary_key=True, autoincrement=False),
    Column("ts", Timestamp, nullable=False),
    Column("data", JSON, nullable=False),
)

alarm = Table(
    "alarm",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("device_id", ForeignKey("device.id"), nullable=False),
    Column("code", String(64), nullable=False),
    Column("level", String(16), nullable=False),
    Column("started_at", Timestamp, nullable=False),
    Column("ended_at", Timestamp),
    Index(None, "device_id", "code", "ended_at"),
    Index(None, "started_at"),
)

outbox = Table(
    "outbox",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("created_at", Timestamp, nullable=False, default=utcnow),
    Column("topic", String(255), nullable=False),
    Column("payload", Text, nullable=False),
    Column("attempts", Integer, nullable=False, default=0),
    Column("sent_at", Timestamp),
    Index(None, "sent_at", "id"),
)

link_status = Table(
    "link_status",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("online", Boolean, nullable=False),
    Column("last_success_at", Timestamp),
    Column("last_error", String(255)),
    CheckConstraint("id = 1", name="single_row"),
)

modem_status = Table(
    "modem_status",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("ts", Timestamp, nullable=False),
    Column("operator", String(64)),
    Column("signal_dbm", Integer),
    Column("data_used_bytes", BigInteger),
    Column("state", String(32), nullable=False),
    CheckConstraint("id = 1", name="single_row"),
)

power_status = Table(
    "power_status",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("ts", Timestamp, nullable=False),
    Column("dc_absent", Boolean, nullable=False),
    Column("state", String(16), nullable=False),
    CheckConstraint("id = 1", name="single_row"),
)

event_log = Table(
    "event_log",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("ts", Timestamp, nullable=False, default=utcnow),
    Column("service", String(32), nullable=False),
    Column("event", String(64), nullable=False),
    Column("detail", JSON),
    Index(None, "ts"),
    Index(None, "event", "ts"),
)

command = Table(
    "command",
    metadata,
    Column("id", BigInteger, primary_key=True),
    Column("created_at", Timestamp, nullable=False, default=utcnow),
    Column("kind", String(32), nullable=False),
    Column("args", JSON),
    Column("created_by", String(64), nullable=False),
    Column("status", String(16), nullable=False, default="pending"),
    Column("finished_at", Timestamp),
    Column("result", Text),
    CheckConstraint(_one_of("status", COMMAND_STATUSES), name="status"),
    Index(None, "status", "kind"),
)

setting = Table(
    "setting",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", JSON, nullable=False),
    Column("updated_at", Timestamp, nullable=False, default=utcnow, onupdate=utcnow),
)

user = Table(
    "user",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String(64), nullable=False, unique=True),
    Column("password_hash", String(255), nullable=False),
    Column("must_change_password", Boolean, nullable=False, default=False),
    Column("role", String(16), nullable=False),
    Column("enabled", Boolean, nullable=False, default=True),
    CheckConstraint(_one_of("role", USER_ROLES), name="role"),
)
