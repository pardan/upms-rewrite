from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

DEFAULT_CONFIG_PATH = Path("/data/etc/upms.toml")
DEFAULT_SECRETS_PATH = Path("/data/etc/secrets.toml")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Secret:
    value: str

    def __repr__(self) -> str:
        return "Secret('***')"

    def __str__(self) -> str:
        return "***"


@dataclass(frozen=True)
class DatabaseConfig:
    host: str
    port: int
    name: str
    user: str
    password: Secret


@dataclass(frozen=True)
class SerialConfig:
    port: str
    baudrate: int
    timeout_s: float
    max_frame_bytes: int


@dataclass(frozen=True)
class MqttConfig:
    host: str
    port: int
    username: str
    password: Secret
    tls: bool


@dataclass(frozen=True)
class GpioConfig:
    chip: str
    led_run: int
    led_alarm: int
    modem_relay: int
    di_door: int
    di_battery: int
    di_mains: int


@dataclass(frozen=True)
class RemoteConfig:
    server_host: str
    server_port: int
    token: Secret


@dataclass(frozen=True)
class AppConfig:
    database: DatabaseConfig
    rs485: SerialConfig
    nms: MqttConfig
    dmt: MqttConfig
    gpio: GpioConfig
    remote: RemoteConfig
    web_secret: Secret | None = None
    initial_admin_password: str = "admin"


def load_config(
    config_path: Path = DEFAULT_CONFIG_PATH,
    secrets_path: Path = DEFAULT_SECRETS_PATH,
    service: str | None = None,
) -> AppConfig:
    config = _read_toml(config_path)
    secrets = _read_toml(secrets_path)
    database_secret = _section(secrets, "database")
    service_account = database_secret.get(service) if service else None
    if isinstance(service_account, dict):
        database_secret = service_account
    return AppConfig(
        database=_database(_section(config, "database"), database_secret),
        rs485=_serial(_section(config, "rs485")),
        nms=_mqtt(_section(config, "nms"), _section(secrets, "nms")),
        dmt=_mqtt(_section(config, "dmt"), _section(secrets, "dmt")),
        gpio=_gpio(_section(config, "gpio")),
        remote=_remote(_section(config, "remote"), _section(secrets, "remote")),
        web_secret=_web_secret(secrets),
        initial_admin_password=_get(config.get("web", {}), "initial_admin_password", str, "admin"),
    )


def _web_secret(secrets: dict[str, Any]) -> Secret | None:
    web = secrets.get("web")
    value = web.get("session_secret") if isinstance(web, dict) else None
    return Secret(value) if isinstance(value, str) and value else None


def _read_toml(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError as error:
        raise ConfigError(f"missing file: {path}") from error
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"invalid TOML in {path}: {error}") from error


def _section(data: dict[str, Any], name: str) -> dict[str, Any]:
    section = data.get(name)
    if not isinstance(section, dict):
        raise ConfigError(f"missing section [{name}]")
    return section


def _get(section: dict[str, Any], key: str, kind: type[T], default: T | None = None) -> T:
    value = section.get(key, default)
    if value is None:
        raise ConfigError(f"missing key: {key}")
    if kind is float and isinstance(value, int) and not isinstance(value, bool):
        value = float(value)
    if not isinstance(value, kind) or (kind is int and isinstance(value, bool)):
        raise ConfigError(f"{key} must be {kind.__name__}")
    return value


def _secret(section: dict[str, Any], key: str) -> Secret:
    return Secret(_get(section, key, str))


def _database(public: dict[str, Any], secret: dict[str, Any]) -> DatabaseConfig:
    return DatabaseConfig(
        host=_get(public, "host", str, "127.0.0.1"),
        port=_get(public, "port", int, 3306),
        name=_get(public, "name", str, "upms"),
        user=_get(secret, "user", str, _get(public, "user", str)),
        password=_secret(secret, "password"),
    )


def _serial(section: dict[str, Any]) -> SerialConfig:
    return SerialConfig(
        port=_get(section, "port", str),
        baudrate=_get(section, "baudrate", int, 9600),
        timeout_s=_get(section, "timeout_s", float, 1.0),
        max_frame_bytes=_get(section, "max_frame_bytes", int, 512),
    )


def _mqtt(public: dict[str, Any], secret: dict[str, Any]) -> MqttConfig:
    return MqttConfig(
        host=_get(public, "host", str),
        port=_get(public, "port", int, 8883),
        username=_get(secret, "username", str),
        password=_secret(secret, "password"),
        tls=_get(public, "tls", bool, True),
    )


def _gpio(section: dict[str, Any]) -> GpioConfig:
    return GpioConfig(
        chip=_get(section, "chip", str, "/dev/gpiochip0"),
        led_run=_get(section, "led_run", int),
        led_alarm=_get(section, "led_alarm", int),
        modem_relay=_get(section, "modem_relay", int),
        di_door=_get(section, "di_door", int),
        di_battery=_get(section, "di_battery", int),
        di_mains=_get(section, "di_mains", int),
    )


def _remote(public: dict[str, Any], secret: dict[str, Any]) -> RemoteConfig:
    return RemoteConfig(
        server_host=_get(public, "server_host", str),
        server_port=_get(public, "server_port", int),
        token=_secret(secret, "token"),
    )
