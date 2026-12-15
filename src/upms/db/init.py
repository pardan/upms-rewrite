from __future__ import annotations

import argparse
import contextlib
import os
import secrets
import shutil
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import URL, Engine, text

from upms.config import DEFAULT_CONFIG_PATH, DEFAULT_SECRETS_PATH
from upms.db.accounts import DEFAULT_HOST, MIGRATOR, SERVICES, account, ensure_account, new_password
from upms.db.engine import create_db_engine
from upms.db.migrate import upgrade

ROOT_SOCKET = "/run/mysqld/mysqld.sock"
SECRETS_OWNER = "upms"
SESSION_SECRET_BYTES = 48


def root_url(socket: str = ROOT_SOCKET) -> URL:
    return URL.create("mysql+pymysql", username="root", query={"unix_socket": socket})


def read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError:
        return {}


def database_section(config: Mapping[str, Any]) -> Mapping[str, Any]:
    section = config.get("database")
    return section if isinstance(section, dict) else {}


def stored_passwords(secret: Mapping[str, Any]) -> dict[str, str]:
    accounts = database_section(secret)
    found: dict[str, str] = {}
    for service in SERVICES:
        entry = accounts.get(service)
        if isinstance(entry, dict) and isinstance(entry.get("password"), str):
            found[service] = entry["password"]
    return found


def missing_sections(secret: Mapping[str, Any], passwords: Mapping[str, str]) -> str:
    present = stored_passwords(secret)
    lines: list[str] = []
    for service, password in passwords.items():
        if service in present:
            continue
        lines += [f"[database.{service}]", f'user = "{account(service)}"']
        lines += [f'password = "{password}"', ""]
    if "web" not in secret:
        session_secret = secrets.token_urlsafe(SESSION_SECRET_BYTES)
        lines += ["[web]", f'session_secret = "{session_secret}"', ""]
    return "\n".join(lines)


def append_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as file:
        if file.tell() > 0:
            file.write("\n")
        file.write(content)
    os.chmod(path, 0o600)
    with contextlib.suppress(LookupError):
        shutil.chown(path, SECRETS_OWNER, SECRETS_OWNER)


def migrator_url(config: Mapping[str, Any], password: str) -> URL:
    database = database_section(config)
    return URL.create(
        "mysql+pymysql",
        username=account(MIGRATOR),
        password=password,
        host=database.get("host", DEFAULT_HOST),
        port=database.get("port", 3306),
        database=database.get("name", "upms"),
        query={"charset": "utf8mb4"},
    )


def initialize(
    admin: Engine, config_path: Path, secrets_path: Path, host: str = DEFAULT_HOST
) -> list[str]:
    config = read_toml(config_path)
    secret = read_toml(secrets_path)
    name = database_section(config).get("name", "upms")
    passwords = stored_passwords(secret)
    created = [service for service in SERVICES if service not in passwords]
    for service in created:
        passwords[service] = new_password()
    fragment = missing_sections(secret, passwords)
    if fragment:
        append_private(secrets_path, fragment)

    with admin.begin() as connection:
        connection.execute(
            text(
                f"CREATE DATABASE IF NOT EXISTS `{name}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        )
        ensure_account(connection, name, MIGRATOR, passwords[MIGRATOR], host)

    migrator = create_db_engine(migrator_url(config, passwords[MIGRATOR]))
    try:
        upgrade(migrator)
    finally:
        migrator.dispose()

    with admin.begin() as connection:
        for service in SERVICES:
            if service != MIGRATOR:
                ensure_account(connection, name, service, passwords[service], host)
    return created


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="upms-db-init")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument("--secrets", type=Path, default=DEFAULT_SECRETS_PATH)
    parser.add_argument("--socket", default=ROOT_SOCKET)
    parser.add_argument("--host", default=DEFAULT_HOST)
    args = parser.parse_args(argv)
    admin = create_db_engine(root_url(args.socket))
    try:
        created = initialize(admin, args.config, args.secrets, args.host)
    finally:
        admin.dispose()
    print(f"database ready, new accounts: {', '.join(created) or 'none'}")


def cli() -> None:
    main(sys.argv[1:])


if __name__ == "__main__":
    cli()
