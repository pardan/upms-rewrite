from __future__ import annotations

import socket
from pathlib import Path

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.db.settings import load_settings
from upms.mqtt import MqttSubscriber
from upms.remote.frpc import FrpcProcess, TunnelConfig
from upms.remote.protocol import site_ports
from upms.service import main as run_main
from upms.services.remote import RemoteService

FRPC_BINARY = Path("/usr/local/bin/frpc")
FRPC_CONFIG = Path("/run/upms/frpc.toml")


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


def main() -> None:
    config = load_config(service="remote")
    engine = create_db_engine(database_url(config.database))
    with engine.connect() as connection:
        serial_number = str(load_settings(connection).get("site.serial_number", ""))
    ports = site_ports(serial_number)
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
        run_main(RemoteService(engine, tunnel, subscriber.drain, subscriber.publish, ports.site_id))
    finally:
        tunnel.stop()
        subscriber.close()
        engine.dispose()


if __name__ == "__main__":
    main()
