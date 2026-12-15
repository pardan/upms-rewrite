from __future__ import annotations

import logging
import signal
import sys
import threading
from typing import Protocol

from upms.systemd import Notifier, SystemdNotifier


class Service(Protocol):
    name: str
    interval_s: float

    def tick(self) -> None: ...


def configure_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        stream=sys.stdout,
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
    )


def install_stop_handlers(stop: threading.Event) -> None:
    def request_stop(signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)


def run_service(
    service: Service,
    stop: threading.Event,
    notifier: Notifier | None = None,
    max_ticks: int | None = None,
) -> None:
    notifier = notifier or SystemdNotifier()
    log = logging.getLogger(service.name)
    notifier.ready()
    log.info("started")
    ticks = 0
    while not stop.is_set():
        try:
            service.tick()
        except Exception:
            log.exception("tick failed")
        notifier.heartbeat()
        ticks += 1
        if max_ticks is not None and ticks >= max_ticks:
            break
        stop.wait(service.interval_s)
    notifier.stopping()
    log.info("stopped")


def main(service: Service) -> None:
    configure_logging()
    stop = threading.Event()
    install_stop_handlers(stop)
    run_service(service, stop)
