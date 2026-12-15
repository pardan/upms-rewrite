import os
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from upms.db.accounts import SERVICES, account
from upms.db.engine import create_db_engine
from upms.db.init import initialize

ADMIN_URL = os.environ.get("UPMS_TEST_ADMIN_URL")
DATABASE_URL = os.environ.get("UPMS_TEST_DATABASE_URL")
DATABASE = "upms_init_test"

pytestmark = pytest.mark.skipif(ADMIN_URL is None, reason="UPMS_TEST_ADMIN_URL not set")


@pytest.fixture
def admin() -> Iterator[Engine]:
    assert ADMIN_URL is not None
    engine = create_db_engine(ADMIN_URL)
    with engine.begin() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS `{DATABASE}`"))
    yield engine
    with engine.begin() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS `{DATABASE}`"))
    engine.dispose()


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path]:
    assert DATABASE_URL is not None
    url = make_url(DATABASE_URL)
    config = tmp_path / "upms.toml"
    config.write_text(f'[database]\nhost = "{url.host}"\nport = {url.port}\nname = "{DATABASE}"\n')
    secrets = tmp_path / "secrets.toml"
    secrets.write_text('[nms]\nusername = "nms"\npassword = "nms-pass"\n')
    return config, secrets


def database_passwords(secrets: Path) -> dict[str, str]:
    with secrets.open("rb") as file:
        accounts = tomllib.load(file)["database"]
    return {service: accounts[service]["password"] for service in accounts}


def test_creates_database_accounts_and_schema(admin: Engine, paths: tuple[Path, Path]) -> None:
    config, secrets = paths

    created = initialize(admin, config, secrets, host="%")

    assert set(created) == set(SERVICES)
    with secrets.open("rb") as file:
        stored = tomllib.load(file)
    assert stored["nms"]["password"] == "nms-pass"
    assert stored["web"]["session_secret"]
    assert DATABASE_URL is not None
    web = create_db_engine(
        make_url(DATABASE_URL).set(
            database=DATABASE,
            username=account("web"),
            password=stored["database"]["web"]["password"],
        )
    )
    with web.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM user")).scalar_one() == 0
    web.dispose()


def test_second_run_keeps_passwords(admin: Engine, paths: tuple[Path, Path]) -> None:
    config, secrets = paths
    initialize(admin, config, secrets, host="%")
    first = database_passwords(secrets)

    created = initialize(admin, config, secrets, host="%")

    assert created == []
    assert database_passwords(secrets) == first
