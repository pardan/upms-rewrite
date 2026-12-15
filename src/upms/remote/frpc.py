from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from upms.config import Secret
from upms.remote.protocol import SitePorts

STOP_TIMEOUT_S = 10


@dataclass(frozen=True)
class TunnelConfig:
    server_host: str
    server_port: int
    token: Secret
    ports: SitePorts
    local_ssh_port: int = 22
    local_web_port: int = 80


def render_config(config: TunnelConfig) -> str:
    lines = [
        f"serverAddr = {_toml(config.server_host)}",
        f"serverPort = {config.server_port}",
        'auth.method = "token"',
        f"auth.token = {_toml(config.token.value)}",
        "transport.tls.enable = true",
        'log.to = "console"',
    ]
    proxies = (
        ("ssh", config.local_ssh_port, config.ports.ssh),
        ("web", config.local_web_port, config.ports.web),
    )
    for name, local_port, remote_port in proxies:
        lines += [
            "",
            "[[proxies]]",
            f'name = "{name}{remote_port}"',
            'type = "tcp"',
            'localIP = "127.0.0.1"',
            f"localPort = {local_port}",
            f"remotePort = {remote_port}",
        ]
    return "\n".join(lines) + "\n"


def _toml(text: str) -> str:
    return json.dumps(text)


class FrpcProcess:
    def __init__(self, binary: Path, config_path: Path) -> None:
        self._binary = binary
        self._config_path = config_path
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self, config: TunnelConfig) -> None:
        self.stop()
        self._write_private(render_config(config))
        self._process = subprocess.Popen(
            [str(self._binary), "-c", str(self._config_path)],
            stdin=subprocess.DEVNULL,
        )

    def stop(self) -> None:
        if self._process is not None:
            if self._process.poll() is None:
                self._process.terminate()
                try:
                    self._process.wait(STOP_TIMEOUT_S)
                except subprocess.TimeoutExpired:
                    self._process.kill()
                    self._process.wait(STOP_TIMEOUT_S)
            self._process = None
        self._config_path.unlink(missing_ok=True)

    def _write_private(self, text: str) -> None:
        self._config_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self._config_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
