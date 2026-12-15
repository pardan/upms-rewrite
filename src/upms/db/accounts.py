from __future__ import annotations

import secrets
from collections.abc import Mapping

from sqlalchemy import Connection, text

PASSWORD_BYTES = 18
MIGRATOR = "migrate"
DEFAULT_HOST = "127.0.0.1"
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
SERVICES = (*GRANTS, MIGRATOR)


def account(service: str) -> str:
    return f"upms_{service}"


def new_password() -> str:
    return secrets.token_urlsafe(PASSWORD_BYTES)


def ensure_account(
    connection: Connection, database: str, service: str, password: str, host: str = DEFAULT_HOST
) -> None:
    name = account(service)
    connection.execute(
        text(f"CREATE USER IF NOT EXISTS '{name}'@'{host}' IDENTIFIED BY :password"),
        {"password": password},
    )
    connection.execute(
        text(f"ALTER USER '{name}'@'{host}' IDENTIFIED BY :password"), {"password": password}
    )
    if service == MIGRATOR:
        connection.execute(text(f"GRANT ALL PRIVILEGES ON `{database}`.* TO '{name}'@'{host}'"))
        return
    for table, privileges in GRANTS[service].items():
        connection.execute(
            text(f"GRANT {privileges} ON `{database}`.`{table}` TO '{name}'@'{host}'")
        )


def bootstrap(connection: Connection, database: str, host: str = DEFAULT_HOST) -> dict[str, str]:
    passwords = {service: new_password() for service in SERVICES}
    for service, password in passwords.items():
        ensure_account(connection, database, service, password, host)
    return passwords
