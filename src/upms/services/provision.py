from __future__ import annotations

import logging
import os
import secrets
import subprocess
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import bcrypt
from sqlalchemy import Connection, Engine, insert, select

from upms.config import load_config
from upms.db import events
from upms.db.engine import create_db_engine, database_url
from upms.db.schema import user, utcnow
from upms.db.settings import load_settings, save_setting
from upms.remote.protocol import site_ports
from upms.service import configure_logging

SERVICE = "upms-provision"
ADMIN_USERNAME = "admin"
PASSWORD_BYTES = 12

log = logging.getLogger(SERVICE)


class ProvisionError(Exception):
    pass


@dataclass(frozen=True)
class ProvisionPaths:
    request: Path = Path("/data/etc/provision.toml")
    hostname: Path = Path("/data/etc/hostname")
    credentials: Path = Path("/data/etc/initial-credentials.txt")
    ssh_host_key: Path = Path("/data/etc/ssh/ssh_host_ed25519_key")


def run_command(arguments: Sequence[str]) -> None:
    subprocess.run(list(arguments), check=True, timeout=60, stdin=subprocess.DEVNULL)


def hostname_for(serial_number: str) -> str:
    return f"upms-{serial_number[-5:]}".lower()


class Provisioner:
    def __init__(
        self,
        engine: Engine,
        paths: ProvisionPaths | None = None,
        run: Callable[[Sequence[str]], None] = run_command,
        now: Callable[[], datetime] = utcnow,
        new_password: Callable[[], str] = lambda: secrets.token_urlsafe(PASSWORD_BYTES),
    ) -> None:
        self._engine = engine
        self._paths = paths or ProvisionPaths()
        self._run = run
        self._now = now
        self._new_password = new_password

    def provision(self) -> list[str]:
        done: list[str] = []
        with self._engine.begin() as connection:
            serial_number = self._serial_number(connection, done)
            if self._create_admin(connection):
                done.append("admin_password")
        self._apply_hostname(hostname_for(serial_number), done)
        if self._create_ssh_host_key():
            done.append("ssh_host_key")
        with self._engine.begin() as connection:
            save_setting(connection, "provision.completed_at", self._now().isoformat())
            if done:
                events.log_event(connection, SERVICE, "provision", self._now(), {"steps": done})
        return done

    def _serial_number(self, connection: Connection, done: list[str]) -> str:
        stored = load_settings(connection).get("site.serial_number")
        requested = self._requested_serial_number()
        if stored and requested and stored != requested:
            raise ProvisionError(f"serial number already set to {stored}, request has {requested}")
        serial_number = stored or requested
        if not serial_number:
            raise ProvisionError(f"no serial number in setting or {self._paths.request}")
        try:
            site_ports(serial_number)
        except ValueError as error:
            raise ProvisionError(str(error)) from error
        if not stored:
            save_setting(connection, "site.serial_number", serial_number)
            done.append("serial_number")
        return str(serial_number)

    def _requested_serial_number(self) -> str | None:
        try:
            with self._paths.request.open("rb") as file:
                value = tomllib.load(file).get("serial_number")
        except FileNotFoundError:
            return None
        except tomllib.TOMLDecodeError as error:
            raise ProvisionError(f"invalid {self._paths.request}: {error}") from error
        return str(value).strip() if value else None

    def _create_admin(self, connection: Connection) -> bool:
        exists = connection.execute(
            select(user.c.id).where(user.c.username == ADMIN_USERNAME)
        ).first()
        if exists:
            return False
        password = self._new_password()
        password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
        connection.execute(
            insert(user).values(
                username=ADMIN_USERNAME, password_hash=password_hash, role="admin", enabled=True
            )
        )
        _write_private(self._paths.credentials, f"{ADMIN_USERNAME} {password}\n")
        return True

    def _apply_hostname(self, hostname: str, done: list[str]) -> None:
        current = self._paths.hostname.read_text().strip() if self._paths.hostname.exists() else ""
        if current != hostname:
            self._paths.hostname.parent.mkdir(parents=True, exist_ok=True)
            self._paths.hostname.write_text(hostname + "\n")
            done.append("hostname")
        self._run(["hostname", hostname])

    def _create_ssh_host_key(self) -> bool:
        key = self._paths.ssh_host_key
        if key.exists():
            return False
        key.parent.mkdir(parents=True, exist_ok=True)
        self._run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)])
        return True


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


def main() -> None:
    configure_logging()
    engine = create_db_engine(database_url(load_config(service="provision").database))
    try:
        steps = Provisioner(engine).provision()
        log.info("provisioned: %s", ", ".join(steps) or "nothing to do")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
