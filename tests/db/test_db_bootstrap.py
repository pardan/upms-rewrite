import os
from collections.abc import Iterator
from datetime import datetime

import pytest
from sqlalchemy import Engine, exc, insert, select, text
from sqlalchemy.engine import make_url

from tools.db_bootstrap import GRANTS, account, bootstrap
from upms.db.engine import create_db_engine
from upms.db.schema import device, reading, user
from upms.mqtt import PublishError
from upms.services.led import SiteState, read_site_state
from upms.services.sender import SenderService

ADMIN_URL = os.environ.get("UPMS_TEST_ADMIN_URL")
DATABASE_URL = os.environ.get("UPMS_TEST_DATABASE_URL")

pytestmark = pytest.mark.skipif(ADMIN_URL is None, reason="UPMS_TEST_ADMIN_URL not set")


@pytest.fixture(scope="module")
def passwords(engine: Engine) -> dict[str, str]:
    assert ADMIN_URL is not None and DATABASE_URL is not None
    admin = create_db_engine(ADMIN_URL)
    database = make_url(DATABASE_URL).database
    assert database is not None
    with admin.begin() as connection:
        created = bootstrap(connection, database, host="%")
    admin.dispose()
    return created


def service_engine(service: str, passwords: dict[str, str]) -> Iterator[Engine]:
    assert DATABASE_URL is not None
    url = make_url(DATABASE_URL).set(username=account(service), password=passwords[service])
    engine = create_db_engine(url)
    yield engine
    engine.dispose()


@pytest.fixture
def collector(passwords: dict[str, str]) -> Iterator[Engine]:
    yield from service_engine("collector", passwords)


@pytest.fixture
def sender(passwords: dict[str, str]) -> Iterator[Engine]:
    yield from service_engine("sender", passwords)


@pytest.fixture
def led(passwords: dict[str, str]) -> Iterator[Engine]:
    yield from service_engine("led", passwords)


def test_every_service_has_an_account(passwords: dict[str, str]) -> None:
    assert set(passwords) == {*GRANTS, "migrate"}


def test_collector_can_write_readings_but_not_users(engine: Engine, collector: Engine) -> None:
    with engine.begin() as connection:
        device_id = connection.execute(
            insert(device).values(kind="sensor", brand="TH", poll_interval_s=10)
        ).inserted_primary_key
    assert device_id is not None
    with collector.begin() as connection:
        connection.execute(
            insert(reading).values(ts=datetime(2026, 12, 15), device_id=device_id[0], data={})
        )
    with pytest.raises(exc.DBAPIError), collector.connect() as connection:
        connection.execute(select(user))


def test_sender_tick_runs_with_its_grants(sender: Engine) -> None:
    class Offline:
        def ensure_connected(self) -> None:
            raise PublishError("offline")

        def publish(self, topic: str, payload: str) -> None:
            pass

        def close(self) -> None:
            pass

    SenderService(sender, Offline()).tick()

    with pytest.raises(exc.DBAPIError), sender.begin() as connection:
        connection.execute(text("DELETE FROM device"))


def test_led_reads_state(led: Engine) -> None:
    assert read_site_state(led) in set(SiteState)
