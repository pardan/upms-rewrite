from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

Value = float | int | str | bool | None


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
