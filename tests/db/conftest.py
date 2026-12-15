import os
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine

from upms.db.engine import create_db_engine
from upms.db.migrate import downgrade, upgrade

DATABASE_URL = os.environ.get("UPMS_TEST_DATABASE_URL")


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if DATABASE_URL is None:
        skip = pytest.mark.skip(reason="UPMS_TEST_DATABASE_URL not set")
        for item in items:
            if "tests/db/" in item.nodeid:
                item.add_marker(skip)


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    assert DATABASE_URL is not None
    engine = create_db_engine(DATABASE_URL)
    downgrade(engine, "base")
    upgrade(engine)
    yield engine
    engine.dispose()
