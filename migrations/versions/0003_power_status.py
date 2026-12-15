"""power status

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mysql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "power_status",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ts", mysql.DATETIME(fsp=3), nullable=False),
        sa.Column("dc_absent", sa.Boolean(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_power_status_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_power_status")),
    )


def downgrade() -> None:
    op.drop_table("power_status")
