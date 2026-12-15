from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, delete, func, insert, select, text

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.db.schema import device
from upms.db.settings import save_setting

RS485_PORT = "/dev/ttyS5"
POLL_INTERVAL_S = {"rectifier": 10, "bms": 4, "sensor": 10, "di": 2}
# MQTT account for the DMT server is hard-coded in legacy remotectl_sub (strings dump).
LEGACY_DMT_USER = "spms"
LEGACY_DMT_PASSWORD = "dmtspms@!"
LEGACY_DMT_PORT = 1883


class MigrationError(Exception):
    pass


Row = dict[str, Any]


@dataclass(frozen=True)
class LegacyConfig:
    site: Row
    network: Row
    remote: Row
    rectifier: Row | None
    bms: list[Row]
    environment: list[Row]
    digital_inputs: list[Row]


@dataclass(frozen=True)
class MigrationPlan:
    settings: dict[str, Any]
    devices: list[Row]
    config_toml: str
    secrets_toml: str


def read_legacy(connection: Connection) -> LegacyConfig:
    def rows(table: str) -> list[Row]:
        result = connection.execute(text(f"SELECT * FROM `{table}` ORDER BY 1"))
        return [dict(row._mapping) for row in result]

    def single(table: str) -> Row:
        found = rows(table)
        if not found:
            raise MigrationError(f"legacy table {table} is empty")
        return found[0]

    rectifiers = rows("config_com_rect")
    return LegacyConfig(
        site=single("site_info"),
        network=single("network"),
        remote=single("config_remote_server"),
        rectifier=rectifiers[0] if rectifiers else None,
        bms=rows("config_com_bms"),
        environment=rows("config_env"),
        digital_inputs=rows("config_di"),
    )


def plan_migration(legacy: LegacyConfig) -> MigrationPlan:
    return MigrationPlan(
        settings=_settings(legacy),
        devices=_devices(legacy),
        config_toml=_config_toml(legacy),
        secrets_toml=_secrets_toml(legacy),
    )


def _enabled(value: Any) -> bool:
    return str(value).lower() == "enable"


def _settings(legacy: LegacyConfig) -> dict[str, Any]:
    site, network = legacy.site, legacy.network
    settings: dict[str, Any] = {
        "site.serial_number": site["sn"].strip(),
        "site.id": site["site_id"],
        "site.name": site["name"].strip(),
        "site.address": site["address"].strip(),
        "site.model": site["model"],
        "site.phone": site["phone_number"],
        "site.latitude": site["latitude"],
        "site.longitude": site["longitude"],
        "nms.host_id": network["host_id"],
        "nms.topic": network["mqtt_data_topic"],
        "nms.interval_min": int(network["data_interval"]),
    }
    limits = {row["parameter"].lower(): row for row in legacy.environment}
    for name, prefix in (("temperature", "temp"), ("humidity", "hum")):
        if name in limits:
            settings[f"env.{prefix}_min"] = float(limits[name]["min"])
            settings[f"env.{prefix}_max"] = float(limits[name]["max"])
    return settings


def _devices(legacy: LegacyConfig) -> list[Row]:
    devices: list[Row] = []
    if legacy.rectifier:
        rect = legacy.rectifier
        devices.append(
            _device(
                "rectifier",
                rect["brand"],
                None,
                rect["ip"],
                _enabled(rect["state"]),
                {
                    "community": rect["community"],
                    "community_write": rect["community_wr"],
                    "bms_via_rectifier": _enabled(rect["bms_state"]),
                    "http_port": int(rect["http_port"]),
                },
            )
        )
    for pack in legacy.bms:
        devices.append(
            _device(
                "bms",
                pack["brand"],
                int(pack["addr"]),
                RS485_PORT,
                _enabled(pack["state"]),
                {"baudrate": int(pack["baudrate"])},
            )
        )
    if legacy.environment:
        first = legacy.environment[0]
        devices.append(
            _device(
                "sensor",
                "TH",
                int(first["addr"]),
                RS485_PORT,
                any(_enabled(row["state"]) for row in legacy.environment),
                {"zero": any(float(row["zero"]) for row in legacy.environment)},
            )
        )
    if legacy.digital_inputs:
        devices.append(
            _device(
                "di",
                "GPIO",
                None,
                None,
                True,
                {_di_key(row["parameter"]): _di_options(row) for row in legacy.digital_inputs},
            )
        )
    return devices


def _device(
    kind: str,
    brand: str,
    address: int | None,
    port: str | None,
    enabled: bool,
    options: dict[str, Any],
) -> Row:
    return {
        "kind": kind,
        "brand": brand,
        "address": address,
        "port": port,
        "enabled": enabled,
        "poll_interval_s": POLL_INTERVAL_S[kind],
        "options": options,
    }


def _di_key(parameter: str) -> str:
    known = {"door cabinet": "door", "battery stolen": "batt_stolen"}
    return known.get(parameter.strip().lower(), parameter.strip().lower().replace(" ", "_"))


def _di_options(row: Row) -> dict[str, Any]:
    return {
        "enabled": _enabled(row["state"]),
        "alarm_when": str(row["triger"]).lower(),
        "invert": str(row["invert"]).lower() == "yes",
        "source": "smu" if row["source"] == "SMU RECTI" else "upms",
        "pin": row["pin"],
    }


def _toml(value: Any) -> str:
    return json.dumps(value)


def _config_toml(legacy: LegacyConfig) -> str:
    network, remote = legacy.network, legacy.remote
    return "\n".join(
        [
            "[nms]",
            f"host = {_toml(network['ip_server'])}",
            f"port = {int(network['mqtt_port'])}",
            "# Legacy mosquitto_pub sent without TLS; confirm (docs/payload-nms.md).",
            "tls = false",
            "",
            "[dmt]",
            f"host = {_toml(remote['ip_server'])}",
            f"port = {LEGACY_DMT_PORT}",
            "tls = false",
            "",
            "[remote]",
            f"server_host = {_toml(remote['ip_server'])}",
            f"server_port = {int(remote['port_server'])}",
            "",
        ]
    )


def _secrets_toml(legacy: LegacyConfig) -> str:
    network = legacy.network
    return "\n".join(
        [
            "[nms]",
            f"username = {_toml(network['mqtt_user'])}",
            f"password = {_toml(network['mqtt_password'])}",
            "",
            "[dmt]",
            f"username = {_toml(LEGACY_DMT_USER)}",
            f"password = {_toml(LEGACY_DMT_PASSWORD)}",
            "",
            "# The legacy frp server had no token; set the token of the new frps.",
            "[remote]",
            'token = ""',
            "",
        ]
    )


def apply_plan(connection: Connection, plan: MigrationPlan, replace: bool = False) -> None:
    existing = connection.execute(select(func.count()).select_from(device)).scalar_one()
    if existing and not replace:
        raise MigrationError(f"target already has {existing} devices; use --replace")
    if existing:
        connection.execute(delete(device))
    for key, value in plan.settings.items():
        save_setting(connection, key, value)
    if plan.devices:
        connection.execute(insert(device), plan.devices)


def write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(content)


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="migrate_legacy")
    parser.add_argument("--legacy-url", required=True)
    parser.add_argument("--config", type=Path, default=Path("/data/etc/upms.toml"))
    parser.add_argument("--secrets", type=Path, default=Path("/data/etc/secrets.toml"))
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args(argv)

    legacy_engine = create_db_engine(args.legacy_url)
    target_engine = create_db_engine(database_url(load_config(args.config, args.secrets).database))
    try:
        with legacy_engine.connect() as connection:
            plan = plan_migration(read_legacy(connection))
        with target_engine.begin() as connection:
            apply_plan(connection, plan, args.replace)
        write_private(args.out_dir / "legacy-upms.toml", plan.config_toml)
        write_private(args.out_dir / "legacy-secrets.toml", plan.secrets_toml)
    finally:
        legacy_engine.dispose()
        target_engine.dispose()
    print(f"settings: {len(plan.settings)}, devices: {len(plan.devices)}, files: {args.out_dir}")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except MigrationError as error:
        sys.exit(f"migration failed: {error}")
