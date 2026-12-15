"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "command",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("args", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("finished_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("result", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'running', 'done', 'failed')", name=op.f("ck_command_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_command")),
    )
    op.create_index(op.f("ix_command_status_kind"), "command", ["status", "kind"], unique=False)
    op.create_table(
        "device",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("brand", sa.String(length=32), nullable=False),
        sa.Column("address", sa.Integer(), nullable=True),
        sa.Column("port", sa.String(length=64), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("poll_interval_s", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('bms', 'rectifier', 'sensor', 'di')", name=op.f("ck_device_kind")
        ),
        sa.CheckConstraint("poll_interval_s > 0", name=op.f("ck_device_poll_interval_s")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device")),
    )
    op.create_table(
        "event_log",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("ts", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("service", sa.String(length=32), nullable=False),
        sa.Column("event", sa.String(length=64), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_event_log")),
    )
    op.create_index(op.f("ix_event_log_event_ts"), "event_log", ["event", "ts"], unique=False)
    op.create_index(op.f("ix_event_log_ts"), "event_log", ["ts"], unique=False)
    op.create_table(
        "link_status",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("online", sa.Boolean(), nullable=False),
        sa.Column("last_success_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.Column("last_error", sa.String(length=255), nullable=True),
        sa.CheckConstraint("id = 1", name=op.f("ck_link_status_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_link_status")),
    )
    op.create_table(
        "modem_status",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ts", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("operator", sa.String(length=64), nullable=True),
        sa.Column("signal_dbm", sa.Integer(), nullable=True),
        sa.Column("data_used_bytes", sa.BigInteger(), nullable=True),
        sa.Column("state", sa.String(length=32), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_modem_status_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_modem_status")),
    )
    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("sent_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox")),
    )
    op.create_index(op.f("ix_outbox_sent_at_id"), "outbox", ["sent_at", "id"], unique=False)
    op.create_table(
        "setting",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("updated_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.PrimaryKeyConstraint("key", name=op.f("pk_setting")),
    )
    op.create_table(
        "user",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.CheckConstraint("role IN ('admin', 'operator', 'viewer')", name=op.f("ck_user_role")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user")),
        sa.UniqueConstraint("username", name=op.f("uq_user_username")),
    )
    op.create_table(
        "alarm",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("level", sa.String(length=16), nullable=False),
        sa.Column("started_at", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("ended_at", mysql.DATETIME(fsp=3), nullable=True),
        sa.ForeignKeyConstraint(
            ["device_id"], ["device.id"], name=op.f("fk_alarm_device_id_device")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_alarm")),
    )
    op.create_index(
        op.f("ix_alarm_device_id_code_ended_at"),
        "alarm",
        ["device_id", "code", "ended_at"],
        unique=False,
    )
    op.create_index(op.f("ix_alarm_started_at"), "alarm", ["started_at"], unique=False)
    op.create_table(
        "latest_reading",
        sa.Column("device_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ts", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["device.id"], name=op.f("fk_latest_reading_device_id_device")
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_latest_reading")),
    )
    op.create_table(
        "reading",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("ts", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["device.id"], name=op.f("fk_reading_device_id_device")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_reading")),
    )
    op.create_index(op.f("ix_reading_device_id_ts"), "reading", ["device_id", "ts"], unique=False)
    op.create_index(op.f("ix_reading_ts"), "reading", ["ts"], unique=False)


def downgrade() -> None:
    op.drop_table("reading")
    op.drop_table("latest_reading")
    op.drop_table("alarm")
    op.drop_table("user")
    op.drop_table("setting")
    op.drop_table("outbox")
    op.drop_table("modem_status")
    op.drop_table("link_status")
    op.drop_table("event_log")
    op.drop_table("device")
    op.drop_table("command")
