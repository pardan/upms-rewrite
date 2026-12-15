from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

Value = float | int | str | bool | None | list[Any] | dict[str, Any]


class DriverError(Exception):
    pass


class DeviceTimeoutError(DriverError):
    pass


class InvalidFrameError(DriverError):
    pass


@dataclass(frozen=True)
class Reading:
    values: dict[str, Value]
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))


class Driver(Protocol):
    kind: str
    brand: str

    def read(self) -> Reading: ...
