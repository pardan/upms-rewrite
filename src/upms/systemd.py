from __future__ import annotations

import os
import socket
from typing import Protocol


class Notifier(Protocol):
    def ready(self) -> None: ...
    def heartbeat(self) -> None: ...
    def stopping(self) -> None: ...


class SystemdNotifier:
    def __init__(self, address: str | None = None) -> None:
        self._address = address if address is not None else os.environ.get("NOTIFY_SOCKET")

    def ready(self) -> None:
        self._send("READY=1")

    def heartbeat(self) -> None:
        self._send("WATCHDOG=1")

    def stopping(self) -> None:
        self._send("STOPPING=1")

    def _send(self, message: str) -> None:
        if not self._address:
            return
        address = self._address
        if address.startswith("@"):
            address = "\0" + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(message.encode(), address)
