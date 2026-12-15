from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path

import bcrypt
import pytest
from sqlalchemy import Engine, delete, select

from upms.db.schema import event_log, setting, user
from upms.db.settings import load_settings, save_setting
from upms.services.provision import Provisioner, ProvisionError, ProvisionPaths

NOW = datetime(2026, 12, 15, 9, 0)
SN = "UPMS6M3B3DBBU19765"


class Commands:
    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, arguments: Sequence[str]) -> None:
        self.calls.append(list(arguments))
        if arguments[0] == "ssh-keygen":
            Path(arguments[-1]).write_text("key")


@pytest.fixture
def db(engine: Engine) -> Iterator[Engine]:
    with engine.begin() as connection:
        for table in (user, setting, event_log):
            connection.execute(delete(table))
    yield engine


@pytest.fixture
def paths(tmp_path: Path) -> ProvisionPaths:
    return ProvisionPaths(
        request=tmp_path / "provision.toml",
        hostname=tmp_path / "hostname",
        credentials=tmp_path / "initial-credentials.txt",
        ssh_host_key=tmp_path / "ssh" / "ssh_host_ed25519_key",
    )


def provisioner(engine: Engine, paths: ProvisionPaths, commands: Commands) -> Provisioner:
    return Provisioner(engine, paths, commands, lambda: NOW, lambda: "fixed-password")


def test_first_run_provisions_everything(db: Engine, paths: ProvisionPaths) -> None:
    paths.request.write_text(f'serial_number = "{SN}"\n')
    commands = Commands()

    steps = provisioner(db, paths, commands).provision()

    assert steps == ["serial_number", "admin_password", "hostname", "ssh_host_key"]
    assert paths.hostname.read_text() == "upms-19765\n"
    assert paths.credentials.read_text() == "admin fixed-password\n"
    assert ["hostname", "upms-19765"] in commands.calls
    with db.connect() as connection:
        settings = load_settings(connection)
        admin = connection.execute(select(user)).one()
    assert settings["site.serial_number"] == SN
    assert settings["provision.completed_at"] == NOW.isoformat()
    assert admin.role == "admin"
    assert bcrypt.checkpw(b"fixed-password", admin.password_hash.encode())


def test_second_run_changes_nothing(db: Engine, paths: ProvisionPaths) -> None:
    paths.request.write_text(f'serial_number = "{SN}"\n')
    provisioner(db, paths, Commands()).provision()
    paths.credentials.unlink()
    commands = Commands()

    steps = provisioner(db, paths, commands).provision()

    assert steps == []
    assert not paths.credentials.exists()
    assert commands.calls == [["hostname", "upms-19765"]]


def test_conflicting_serial_number_is_refused(db: Engine, paths: ProvisionPaths) -> None:
    with db.begin() as connection:
        save_setting(connection, "site.serial_number", SN)
    paths.request.write_text('serial_number = "UPMS6M3B3DBBU19001"\n')

    with pytest.raises(ProvisionError, match="already set"):
        provisioner(db, paths, Commands()).provision()


@pytest.mark.parametrize("content", [None, 'serial_number = "NOT-A-SERIAL"\n'])
def test_missing_or_invalid_serial_number(
    db: Engine, paths: ProvisionPaths, content: str | None
) -> None:
    if content:
        paths.request.write_text(content)

    with pytest.raises(ProvisionError):
        provisioner(db, paths, Commands()).provision()

    with db.connect() as connection:
        assert connection.execute(select(user)).first() is None
