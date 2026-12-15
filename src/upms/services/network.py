from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine

from upms.db import commands, events
from upms.db.events import Event
from upms.db.schema import utcnow
from upms.db.settings import load_settings
from upms.db.status import LinkStatus, read_link_status, save_modem_status
from upms.hw.modem import ModemError, ModemInfo

SERVICE = "upms-network"
RESET_EVENT = "modem_reset"
RESET_COMMAND = "modem_reset"
STEPS = ("api_reboot", "usb_reset", "relay_cycle")

log = logging.getLogger(SERVICE)


@dataclass(frozen=True)
class RecoveryPolicy:
    offline_after_s: int = 600
    step_wait_s: int = 300
    ladder_retry_s: int = 7800
    max_resets_per_day: int = 36

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any]) -> RecoveryPolicy:
        defaults = cls()
        return cls(
            offline_after_s=int(settings.get("network.offline_after_s", defaults.offline_after_s)),
            step_wait_s=int(settings.get("network.step_wait_s", defaults.step_wait_s)),
            ladder_retry_s=int(settings.get("network.ladder_retry_s", defaults.ladder_retry_s)),
            max_resets_per_day=int(
                settings.get("network.max_resets_per_day", defaults.max_resets_per_day)
            ),
        )


def offline_since(link: LinkStatus | None, first_seen_offline: datetime) -> datetime | None:
    if link is None or link.online:
        return None
    return link.last_success_at or first_seen_offline


def next_step(
    now: datetime,
    since: datetime,
    episode_resets: list[Event],
    resets_last_day: int,
    policy: RecoveryPolicy,
) -> str | None:
    if now - since < timedelta(seconds=policy.offline_after_s):
        return None
    if resets_last_day >= policy.max_resets_per_day:
        return None
    if not episode_resets:
        return STEPS[0]
    last = episode_resets[-1]
    last_step = str(last.detail.get("step", STEPS[-1]))
    position = STEPS.index(last_step) if last_step in STEPS else len(STEPS) - 1
    if position < len(STEPS) - 1:
        step, wait_s = STEPS[position + 1], policy.step_wait_s
    else:
        step, wait_s = STEPS[0], policy.ladder_retry_s
    return step if now - last.ts >= timedelta(seconds=wait_s) else None


class NetworkService:
    name = SERVICE

    def __init__(
        self,
        engine: Engine,
        read_modem: Callable[[], ModemInfo],
        actions: Mapping[str, Callable[[], None]],
        *,
        interval_s: float = 30.0,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.interval_s = interval_s
        self._engine = engine
        self._read_modem = read_modem
        self._actions = actions
        self._now = now
        self._first_seen_offline: datetime | None = None

    def tick(self) -> None:
        self._run_commands()
        self._refresh_modem_status()
        self._recover()

    def _run_commands(self) -> None:
        while True:
            with self._engine.begin() as connection:
                command = commands.claim_next(connection, [RESET_COMMAND])
            if command is None:
                return
            step = str(command.args.get("step", "relay_cycle"))
            error = self._reset(step, reason=f"command {command.id} by {command.created_by}")
            with self._engine.begin() as connection:
                commands.finish(connection, command.id, error is None, self._now(), error or "")

    def _refresh_modem_status(self) -> None:
        try:
            info = self._read_modem()
        except ModemError as error:
            log.warning("modem unreachable: %s", error)
            with self._engine.begin() as connection:
                save_modem_status(connection, self._now(), "unreachable")
            return
        with self._engine.begin() as connection:
            save_modem_status(
                connection,
                self._now(),
                info.network_type or "no service",
                operator=info.operator,
                signal_dbm=info.rssi_dbm,
                data_used_bytes=info.month_data_used_bytes,
            )

    def _recover(self) -> None:
        now = self._now()
        with self._engine.connect() as connection:
            link = read_link_status(connection)
            if link is None or link.online:
                self._first_seen_offline = None
                return
            self._first_seen_offline = self._first_seen_offline or now
            since = offline_since(link, self._first_seen_offline)
            if since is None:
                return
            policy = RecoveryPolicy.from_settings(load_settings(connection))
            episode = events.events_since(connection, RESET_EVENT, since)
            last_day = events.events_since(connection, RESET_EVENT, now - timedelta(days=1))
        step = next_step(now, since, episode, len(last_day), policy)
        if step:
            self._reset(step, reason=f"offline since {since.isoformat()}")

    def _reset(self, step: str, reason: str) -> str | None:
        action = self._actions.get(step)
        error = None if action else f"unknown step {step}"
        if action:
            log.warning("modem %s: %s", step, reason)
            try:
                action()
            except Exception as failure:
                error = f"{type(failure).__name__}: {failure}"
                log.error("modem %s failed: %s", step, error)
        with self._engine.begin() as connection:
            events.log_event(
                connection,
                SERVICE,
                RESET_EVENT,
                self._now(),
                {"step": step, "reason": reason, "ok": error is None, "error": error},
            )
        return error
