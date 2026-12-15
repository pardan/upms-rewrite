from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from sqlalchemy import Engine, exc

from upms.db import commands, events
from upms.db.schema import utcnow
from upms.db.settings import load_settings
from upms.db.status import save_power_status

SERVICE = "upms-power"
NORMAL, SAFE = "normal", "safe"
SETTINGS_REFRESH_S = 30.0
WRITER_UNITS = (
    "upms-collector.service",
    "upms-sender.service",
    "upms-remote.service",
    "upms-network.service",
    "upms-web.service",
    "mariadb.service",
)
DATA_MOUNT = "/data"

log = logging.getLogger(SERVICE)


class PowerActions(Protocol):
    def enter_safe_state(self) -> None: ...
    def leave_safe_state(self) -> None: ...
    def reboot(self) -> None: ...


Runner = Callable[[Sequence[str]], int]


def run(arguments: Sequence[str]) -> int:
    return subprocess.run(list(arguments), timeout=120, check=False).returncode


class SystemPowerActions:
    def __init__(self, runner: Runner = run) -> None:
        self._run = runner

    def enter_safe_state(self) -> None:
        for unit in WRITER_UNITS:
            if self._run(["systemctl", "stop", unit]) != 0:
                log.warning("could not stop %s", unit)
        self._run(["sync"])
        if self._run(["mount", "-o", "remount,ro", DATA_MOUNT]) != 0:
            raise OSError(f"remount {DATA_MOUNT} read-only failed")

    def leave_safe_state(self) -> None:
        if self._run(["mount", "-o", "remount,rw", DATA_MOUNT]) != 0:
            raise OSError(f"remount {DATA_MOUNT} read-write failed")
        self._run(["systemctl", "start", "mariadb.service"])
        self._run(["systemctl", "start", "upms.target"])

    def reboot(self) -> None:
        self._run(["sync"])
        self._run(["systemctl", "reboot"])


@dataclass(frozen=True)
class PowerPolicy:
    enabled: bool = True
    safe_after_s: float = 300.0
    resume_after_s: float = 30.0

    @classmethod
    def from_settings(cls, settings: dict[str, Any]) -> PowerPolicy:
        defaults = cls()
        return cls(
            enabled=bool(settings.get("power.safe_state_enabled", defaults.enabled)),
            safe_after_s=float(settings.get("power.safe_after_s", defaults.safe_after_s)),
            resume_after_s=float(settings.get("power.resume_after_s", defaults.resume_after_s)),
        )


@dataclass
class PendingEvent:
    event: str
    ts: datetime
    detail: dict[str, Any] = field(default_factory=dict)


class PowerService:
    name = SERVICE

    def __init__(
        self,
        engine: Engine,
        read_dc_absent: Callable[[], bool],
        actions: PowerActions,
        *,
        interval_s: float = 1.0,
        now: Callable[[], datetime] = utcnow,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval_s = interval_s
        self._engine = engine
        self._read_dc_absent = read_dc_absent
        self._actions = actions
        self._now = now
        self._monotonic = monotonic
        self.state = NORMAL
        self._dc_absent = False
        self._level_since = monotonic()
        self._policy = PowerPolicy()
        self._next_settings = 0.0
        self._pending: list[PendingEvent] = []

    def tick(self) -> None:
        clock = self._monotonic()
        dc_absent = self._read_dc_absent()
        if dc_absent != self._dc_absent:
            self._dc_absent = dc_absent
            self._level_since = clock
            self._pending.append(
                PendingEvent("dc_absent" if dc_absent else "dc_restored", self._now())
            )
        steady_s = clock - self._level_since
        if self.state == NORMAL:
            self._refresh_policy(clock)
            if self._policy.enabled and dc_absent and steady_s >= self._policy.safe_after_s:
                self._enter_safe_state()
                return
            self._flush()
            self._run_reboot_command()
        elif not dc_absent and steady_s >= self._policy.resume_after_s:
            self._leave_safe_state()

    def _enter_safe_state(self) -> None:
        log.warning("48 V absent; entering safe state")
        self._pending.append(PendingEvent("safe_state_enter", self._now()))
        self._flush()
        self.state = SAFE
        self._actions.enter_safe_state()

    def _leave_safe_state(self) -> None:
        log.info("48 V back; leaving safe state")
        self._actions.leave_safe_state()
        self.state = NORMAL
        self._pending.append(PendingEvent("safe_state_leave", self._now()))

    def _refresh_policy(self, clock: float) -> None:
        if clock < self._next_settings:
            return
        try:
            with self._engine.connect() as connection:
                self._policy = PowerPolicy.from_settings(load_settings(connection))
            self._next_settings = clock + SETTINGS_REFRESH_S
        except exc.SQLAlchemyError as error:
            log.warning("settings unavailable: %s", error)

    def _flush(self) -> None:
        try:
            with self._engine.begin() as connection:
                for pending in self._pending:
                    events.log_event(connection, SERVICE, pending.event, pending.ts, pending.detail)
                save_power_status(connection, self._now(), self._dc_absent, self.state)
            self._pending.clear()
        except exc.SQLAlchemyError as error:
            log.warning("power status not saved: %s", error)

    def _run_reboot_command(self) -> None:
        try:
            with self._engine.begin() as connection:
                command = commands.claim_next(connection, ["reboot"])
                if command is None:
                    return
                commands.finish(connection, command.id, True, self._now(), "rebooting")
                events.log_event(
                    connection, SERVICE, "reboot", self._now(), {"by": command.created_by}
                )
        except exc.SQLAlchemyError as error:
            log.warning("reboot command not read: %s", error)
            return
        log.warning("reboot requested")
        self._actions.reboot()
