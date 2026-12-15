from __future__ import annotations

import argparse
import secrets
import sys
from collections.abc import Mapping
from pathlib import Path

from sqlalchemy import Connection, text

from tools.migrate_legacy import write_private
from upms.db.engine import create_db_engine

PASSWORD_BYTES = 18
ALL_TABLES = (
    "alarm",
    "command",
    "device",
    "event_log",
    "latest_reading",
    "link_status",
    "modem_status",
    "outbox",
    "power_status",
    "reading",
    "setting",
    "user",
)
GRANTS: Mapping[str, Mapping[str, str]] = {
    "collector": {
        "device": "SELECT",
        "setting": "SELECT",
        "power_status": "SELECT",
        "reading": "SELECT, INSERT, DELETE",
        "latest_reading": "SELECT, INSERT, UPDATE",
        "alarm": "SELECT, INSERT, UPDATE",
        "outbox": "INSERT",
    },
    "sender": {
        "outbox": "SELECT, UPDATE, DELETE",
        "link_status": "SELECT, INSERT, UPDATE",
        "setting": "SELECT",
    },
    "network": {
        "link_status": "SELECT",
        "setting": "SELECT",
        "modem_status": "SELECT, INSERT, UPDATE",
        "event_log": "SELECT, INSERT",
        "command": "SELECT, UPDATE",
    },
    "power": {
        "setting": "SELECT",
        "power_status": "SELECT, INSERT, UPDATE",
        "event_log": "INSERT",
        "command": "SELECT, UPDATE",
    },
    "remote": {
        "command": "SELECT, INSERT, UPDATE",
        "event_log": "INSERT",
        "setting": "SELECT",
        "device": "SELECT",
        "latest_reading": "SELECT",
    },
    "led": {"link_status": "SELECT", "alarm": "SELECT"},
    "provision": {
        "setting": "SELECT, INSERT, UPDATE",
        "user": "SELECT, INSERT",
        "event_log": "INSERT",
    },
    "web": {
        **dict.fromkeys(ALL_TABLES, "SELECT"),
        "setting": "SELECT, INSERT, UPDATE",
        "device": "SELECT, INSERT, UPDATE, DELETE",
        "user": "SELECT, INSERT, UPDATE",
        "command": "SELECT, INSERT",
    },
}
MIGRATOR = "migrate"


def account(service: str) -> str:
    return f"upms_{service}"


def bootstrap(connection: Connection, database: str, host: str = "localhost") -> dict[str, str]:
    passwords: dict[str, str] = {}
    for service in (*GRANTS, MIGRATOR):
        name = account(service)
        password = secrets.token_urlsafe(PASSWORD_BYTES)
        passwords[service] = password
        connection.execute(text(f"DROP USER IF EXISTS '{name}'@'{host}'"))
        connection.execute(
            text(f"CREATE USER '{name}'@'{host}' IDENTIFIED BY :password"), {"password": password}
        )
        if service == MIGRATOR:
            connection.execute(text(f"GRANT ALL PRIVILEGES ON `{database}`.* TO '{name}'@'{host}'"))
            continue
        for table, privileges in GRANTS[service].items():
            connection.execute(
                text(f"GRANT {privileges} ON `{database}`.`{table}` TO '{name}'@'{host}'")
            )
    return passwords


def secrets_fragment(passwords: Mapping[str, str]) -> str:
    lines = []
    for service, password in passwords.items():
        lines += [
            f"[database.{service}]",
            f'user = "{account(service)}"',
            f'password = "{password}"',
            "",
        ]
    return "\n".join(lines)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="db_bootstrap")
    parser.add_argument("--admin-url", required=True)
    parser.add_argument("--database", default="upms")
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    engine = create_db_engine(args.admin_url)
    try:
        with engine.begin() as connection:
            passwords = bootstrap(connection, args.database, args.host)
    finally:
        engine.dispose()
    write_private(args.out, secrets_fragment(passwords))
    print(f"{len(passwords)} accounts, secrets in {args.out}")


if __name__ == "__main__":
    main(sys.argv[1:])
