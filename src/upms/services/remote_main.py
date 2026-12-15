from __future__ import annotations

import logging
import socket
import threading
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import Engine

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.db.settings import load_settings
from upms.mqtt import MqttSubscriber
from upms.remote.frpc import FrpcProcess, TunnelConfig
from upms.remote.protocol import SitePorts, site_ports
from upms.service import configure_logging, install_stop_handlers, run_service
from upms.services.remote import RemoteService
from upms.systemd import Notifier, SystemdNotifier

FRPC_BINARY = Path("/usr/local/bin/frpc")
FRPC_CONFIG = Path("/run/upms/frpc.toml")
SERIAL_POLL_S = 30.0

log = logging.getLogger("upms-remote")


class FrpcTunnel:
    def __init__(self, process: FrpcProcess, config: TunnelConfig) -> None:
        self._process = process
        self._config = config

    @property
    def running(self) -> bool:
        return self._process.running

    def start(self) -> None:
        self._process.start(self._config)

    def stop(self) -> None:
        self._process.stop()


def wait_for_ports(
    read_serial_number: Callable[[], str],
    stop: threading.Event,
    notifier: Notifier,
    poll_s: float = SERIAL_POLL_S,
) -> SitePorts | None:
    notifier.ready()
    warned = False
    while not stop.is_set():
        try:
            return site_ports(read_serial_number())
        except ValueError as error:
            if not warned:
                log.warning("%s, waiting for provisioning", error)
                warned = True
        notifier.heartbeat()
        stop.wait(poll_s)
    return None


def stored_serial_number(engine: Engine) -> str:
    with engine.connect() as connection:
        return str(load_settings(connection).get("site.serial_number", ""))


def main() -> None:
    configure_logging()
    stop = threading.Event()
    install_stop_handlers(stop)
    notifier = SystemdNotifier()
    config = load_config(service="remote")
    engine = create_db_engine(database_url(config.database))
    ports = wait_for_ports(lambda: stored_serial_number(engine), stop, notifier)
    if ports is None:
        engine.dispose()
        return
    tunnel = FrpcTunnel(
        FrpcProcess(FRPC_BINARY, FRPC_CONFIG),
        TunnelConfig(
            config.remote.server_host, config.remote.server_port, config.remote.token, ports
        ),
    )
    subscriber = MqttSubscriber(
        config.dmt, f"dmt/spms/site/{ports.site_id}", client_id=f"upms-{socket.gethostname()}"
    )
    subscriber.start()
    try:
        service = RemoteService(engine, tunnel, subscriber.drain, subscriber.publish, ports.site_id)
        run_service(service, stop, notifier)
    finally:
        tunnel.stop()
        subscriber.close()
        engine.dispose()


if __name__ == "__main__":
    main()
