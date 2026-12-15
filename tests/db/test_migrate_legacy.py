import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, delete, select

from tools.migrate_legacy import MigrationError, apply_plan, plan_migration, read_legacy
from upms.db.engine import create_db_engine
from upms.db.schema import alarm, device, latest_reading, reading, setting
from upms.db.settings import load_settings

LEGACY_URL = os.environ.get("UPMS_TEST_LEGACY_URL")

pytestmark = pytest.mark.skipif(LEGACY_URL is None, reason="UPMS_TEST_LEGACY_URL not set")


@pytest.fixture
def legacy() -> Iterator[Engine]:
    assert LEGACY_URL is not None
    engine = create_db_engine(LEGACY_URL)
    yield engine
    engine.dispose()


@pytest.fixture
def target(engine: Engine) -> Iterator[Engine]:
    with engine.begin() as connection:
        for table in (latest_reading, reading, alarm, device, setting):
            connection.execute(delete(table))
    yield engine


def test_upms_996_dump_migrates(legacy: Engine, target: Engine) -> None:
    with legacy.connect() as connection:
        plan = plan_migration(read_legacy(connection))
    with target.begin() as connection:
        apply_plan(connection, plan)

    with target.connect() as connection:
        settings = load_settings(connection)
        devices = connection.execute(
            select(device.c.kind, device.c.brand, device.c.address).order_by(device.c.id)
        ).all()
    assert settings["site.serial_number"] == "UPMS6M3B3DBBU19765"
    assert settings["nms.host_id"] == "PST-TEST001"
    assert [tuple(row) for row in devices] == [
        ("rectifier", "HUAWEI", None),
        ("bms", "ZTT", 1),
        ("bms", "ZTT", 2),
        ("bms", "ZTT", 3),
        ("sensor", "TH", 30),
        ("di", "GPIO", None),
    ]


def test_second_run_needs_replace(legacy: Engine, target: Engine) -> None:
    with legacy.connect() as connection:
        plan = plan_migration(read_legacy(connection))
    with target.begin() as connection:
        apply_plan(connection, plan)

    with pytest.raises(MigrationError, match="--replace"), target.begin() as connection:
        apply_plan(connection, plan)
    with target.begin() as connection:
        apply_plan(connection, plan, replace=True)
