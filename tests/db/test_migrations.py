import os
from collections.abc import Iterator
from datetime import datetime

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Engine, Table, exc, insert, inspect, select

from upms.db import schema
from upms.db.engine import create_db_engine
from upms.db.migrate import downgrade, upgrade
from upms.db.settings import load_settings, save_setting, settings_changed_at

DATABASE_URL = os.environ.get("UPMS_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(DATABASE_URL is None, reason="UPMS_TEST_DATABASE_URL not set")


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    assert DATABASE_URL is not None
    engine = create_db_engine(DATABASE_URL)
    downgrade(engine, "base")
    upgrade(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def device_id(engine: Engine) -> int:
    with engine.begin() as connection:
        result = connection.execute(
            insert(schema.device).values(kind="bms", brand="ZTT", address=1, port="/dev/ttyS5")
        )
        assert result.inserted_primary_key is not None
        return int(result.inserted_primary_key[0])


def test_migration_matches_schema(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_name": lambda name, kind, _: name != "alembic_version"},
        )
        assert compare_metadata(context, schema.metadata) == []


def test_downgrade_removes_all_tables(engine: Engine) -> None:
    downgrade(engine, "base")
    try:
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    finally:
        upgrade(engine)


def test_defaults_and_json_roundtrip(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(insert(schema.setting).values(key="nms", value={"interval_min": 2}))
        connection.execute(insert(schema.outbox).values(topic="zabbix/test", payload="{}"))
        value = connection.execute(
            select(schema.setting.c.value).where(schema.setting.c.key == "nms")
        ).scalar_one()
        outbox = connection.execute(select(schema.outbox)).one()

    assert value == {"interval_min": 2}
    assert outbox.attempts == 0
    assert outbox.sent_at is None
    assert isinstance(outbox.created_at, datetime)


def test_timestamps_keep_milliseconds(engine: Engine, device_id: int) -> None:
    ts = datetime(2026, 12, 15, 1, 2, 3, 456000)
    with engine.begin() as connection:
        connection.execute(insert(schema.reading).values(ts=ts, device_id=device_id, data={}))
        stored = connection.execute(
            select(schema.reading.c.ts).where(schema.reading.c.device_id == device_id)
        ).scalar_one()

    assert stored == ts


@pytest.mark.parametrize(
    ("table", "values"),
    [
        (schema.link_status, {"id": 2, "online": True}),
        (schema.device, {"kind": "modem", "brand": "x"}),
        (schema.user, {"username": "u", "password_hash": "h", "role": "root"}),
        (schema.command, {"kind": "reboot", "created_by": "web", "status": "lost"}),
        (schema.reading, {"ts": datetime(2026, 1, 1), "device_id": 999999, "data": {}}),
    ],
)
def test_constraints_reject_invalid_rows(
    engine: Engine, table: Table, values: dict[str, object]
) -> None:
    with pytest.raises((exc.IntegrityError, exc.OperationalError)), engine.begin() as connection:
        connection.execute(insert(table).values(**values))


def test_settings_upsert_and_change_marker(engine: Engine) -> None:
    with engine.begin() as connection:
        save_setting(connection, "retention_days", 30)
        first = settings_changed_at(connection)
        save_setting(connection, "retention_days", 60)
        settings = load_settings(connection)
        second = settings_changed_at(connection)

    assert settings["retention_days"] == 60
    assert first is not None
    assert second is not None
    assert second >= first
