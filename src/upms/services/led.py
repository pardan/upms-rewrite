from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from sqlalchemy import Engine, exc, func, select

from upms.db.schema import alarm
from upms.db.status import read_link_status
from upms.hw.lines import OutputLine

SERVICE = "upms-led"
STATUS_REFRESH_S = 5.0

log = logging.getLogger(SERVICE)


@dataclass(frozen=True)
class Pattern:
    period_ms: int
    on_ms: int

    def is_on(self, elapsed_ms: int) -> bool:
        return elapsed_ms % self.period_ms < self.on_ms


OFF = Pattern(1000, 0)
ON = Pattern(1000, 1000)
SLOW_BLINK = Pattern(2000, 1000)
NORMAL_BLINK = Pattern(1000, 500)
FAST_BLINK = Pattern(250, 125)


class SiteState(Enum):
    NORMAL = "normal"
    ALARM = "alarm"
    OFFLINE = "offline"
    DATABASE_DOWN = "database_down"


PATTERNS = {
    SiteState.NORMAL: (NORMAL_BLINK, OFF),
    SiteState.ALARM: (NORMAL_BLINK, SLOW_BLINK),
    SiteState.OFFLINE: (NORMAL_BLINK, ON),
    SiteState.DATABASE_DOWN: (FAST_BLINK, ON),
}


def read_site_state(engine: Engine) -> SiteState:
    try:
        with engine.connect() as connection:
            link = read_link_status(connection)
            active_alarms = connection.execute(
                select(func.count()).select_from(alarm).where(alarm.c.ended_at.is_(None))
            ).scalar_one()
    except exc.SQLAlchemyError as error:
        log.warning("database unreachable: %s", error)
        return SiteState.DATABASE_DOWN
    if link is None or not link.online:
        return SiteState.OFFLINE
    return SiteState.ALARM if active_alarms else SiteState.NORMAL


class LedService:
    name = SERVICE

    def __init__(
        self,
        read_state: Callable[[], SiteState],
        run_led: OutputLine,
        alarm_led: OutputLine,
        *,
        interval_s: float = 0.125,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval_s = interval_s
        self._read_state = read_state
        self._run_led = run_led
        self._alarm_led = alarm_led
        self._monotonic = monotonic
        self._started = monotonic()
        self._state = SiteState.NORMAL
        self._next_refresh = 0.0

    def tick(self) -> None:
        now = self._monotonic()
        if now >= self._next_refresh:
            self._state = self._read_state()
            self._next_refresh = now + STATUS_REFRESH_S
        elapsed_ms = int((now - self._started) * 1000)
        run_pattern, alarm_pattern = PATTERNS[self._state]
        self._run_led.set_active(run_pattern.is_on(elapsed_ms))
        self._alarm_led.set_active(alarm_pattern.is_on(elapsed_ms))
