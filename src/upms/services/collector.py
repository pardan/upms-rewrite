from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Engine

from upms.db.alarms import sync_alarms
from upms.db.readings import (
    DeviceReading,
    DeviceRow,
    load_devices,
    purge_readings_before,
    save_readings,
)
from upms.db.schema import utcnow
from upms.db.settings import load_settings
from upms.drivers.base import Driver
from upms.payload.snapshot import PayloadConfigError, enqueue_nms_payload
from upms.services.alarm import DeviceState, evaluate_alarms

SERVICE = "upms-collector"
STALE_AFTER_POLLS = 4
DEVICE_RELOAD_S = 60.0
PURGE_INTERVAL_S = 3600.0
DEFAULT_INTERVAL_MIN = 2
DEFAULT_RETENTION_DAYS = 30
MIN_ALARM_PAYLOAD_GAP_S = 10.0

log = logging.getLogger(SERVICE)

DriverFactory = Callable[[DeviceRow], Driver | None]


@dataclass
class Tracked:
    device: DeviceRow
    driver: Driver | None
    next_due: float
    first_due: float
    last_success: float | None = None
    data: dict[str, Any] | None = None
    failures: int = 0
    last_error: str = field(default="")

    def stale_after_s(self) -> float:
        return self.device.poll_interval_s * STALE_AFTER_POLLS


class CollectorService:
    name = SERVICE

    def __init__(
        self,
        engine: Engine,
        build_driver: DriverFactory,
        *,
        interval_s: float = 1.0,
        now: Callable[[], datetime] = utcnow,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval_s = interval_s
        self._engine = engine
        self._build_driver = build_driver
        self._now = now
        self._monotonic = monotonic
        self._tracked: dict[int, Tracked] = {}
        self._next_reload = 0.0
        self._next_payload: float | None = None
        self._last_alarm_payload = float("-inf")
        self._next_purge = 0.0

    def tick(self) -> None:
        clock = self._monotonic()
        with self._engine.connect() as connection:
            settings = load_settings(connection)
            if clock >= self._next_reload:
                self._reload(load_devices(connection), clock)
        self._poll_due(clock)
        alarms_changed = self._update_alarms(clock, settings)
        self._send_payload(clock, settings, alarms_changed)
        if clock >= self._next_purge:
            self._purge(settings)
            self._next_purge = clock + PURGE_INTERVAL_S

    def _reload(self, devices: list[DeviceRow], clock: float) -> None:
        self._next_reload = clock + DEVICE_RELOAD_S
        fresh: dict[int, Tracked] = {}
        for device in devices:
            known = self._tracked.get(device.id)
            if known and known.device == device:
                fresh[device.id] = known
                continue
            driver = self._build_driver(device) if device.enabled else None
            if device.enabled and driver is None:
                log.warning("no driver for %s %s (device %d)", device.kind, device.brand, device.id)
            fresh[device.id] = Tracked(device, driver, next_due=clock, first_due=clock)
        self._tracked = fresh

    def _poll_due(self, clock: float) -> None:
        collected = []
        for tracked in self._tracked.values():
            if tracked.driver is None or clock < tracked.next_due:
                continue
            tracked.next_due = clock + tracked.device.poll_interval_s
            try:
                reading = tracked.driver.read()
            except Exception as error:
                tracked.failures += 1
                tracked.last_error = f"{type(error).__name__}: {error}"
                log.warning("device %d read failed: %s", tracked.device.id, tracked.last_error)
                continue
            tracked.failures = 0
            tracked.last_success = clock
            tracked.data = dict(reading.values)
            collected.append(DeviceReading(tracked.device.id, self._now(), tracked.data))
        if collected:
            with self._engine.begin() as connection:
                save_readings(connection, collected)

    def _states(self, clock: float) -> list[DeviceState]:
        states = []
        for tracked in self._tracked.values():
            fresh = (
                tracked.last_success is not None
                and clock - tracked.last_success <= tracked.stale_after_s()
            )
            still_starting = (
                tracked.last_success is None and clock - tracked.first_due < tracked.stale_after_s()
            )
            if tracked.driver is None or still_starting:
                continue
            states.append(DeviceState(tracked.device, tracked.data if fresh else None))
        return states

    def _update_alarms(self, clock: float, settings: dict[str, Any]) -> bool:
        wanted = evaluate_alarms(self._states(clock), settings)
        with self._engine.begin() as connection:
            started, ended = sync_alarms(connection, wanted, self._now())
        for key in started:
            log.warning("alarm %s on device %d", key.code, key.device_id)
        return bool(started or ended)

    def _send_payload(self, clock: float, settings: dict[str, Any], alarms_changed: bool) -> None:
        interval_s = 60 * int(settings.get("nms.interval_min", DEFAULT_INTERVAL_MIN))
        if self._next_payload is None:
            self._next_payload = clock + interval_s
        due = clock >= self._next_payload
        alarm_due = alarms_changed and clock - self._last_alarm_payload >= MIN_ALARM_PAYLOAD_GAP_S
        if not (due or alarm_due):
            return
        if due:
            self._next_payload = clock + interval_s
        if alarm_due:
            self._last_alarm_payload = clock
        try:
            with self._engine.begin() as connection:
                enqueue_nms_payload(connection, self._now())
        except PayloadConfigError as error:
            log.warning("payload not queued: %s", error)

    def _purge(self, settings: dict[str, Any]) -> None:
        days = int(settings.get("retention_days", DEFAULT_RETENTION_DAYS))
        with self._engine.begin() as connection:
            removed = purge_readings_before(connection, self._now() - timedelta(days=days))
        if removed:
            log.info("purged %d readings", removed)
