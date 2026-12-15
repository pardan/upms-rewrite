from collections.abc import Iterator
from contextlib import contextmanager

from upms.drivers.base import DeviceTimeoutError
from upms.hw.modbus import with_crc


def modbus_reply(address: int, function: int, data: bytes) -> bytes:
    return with_crc(bytes([address, function, len(data)]) + data)


def registers(*values: int) -> bytes:
    return b"".join((value & 0xFFFF).to_bytes(2, "big") for value in values)


class FakeBus:
    def __init__(self, replies: dict[bytes, bytes] | None = None) -> None:
        self.replies = replies or {}
        self.requests: list[bytes] = []
        self._pending = b""
        self.opened = 0

    def exchange(self, request: bytes, expected_bytes: int) -> bytes:
        self.requests.append(request)
        self._pending = self.replies.get(request, b"")
        return self.receive(expected_bytes)

    def exchange_until(self, request: bytes, terminator: bytes) -> bytes:
        self.requests.append(request)
        reply = self.replies.get(request, b"")
        if not reply.endswith(terminator):
            raise DeviceTimeoutError("no terminator")
        return reply

    def receive(self, size: int) -> bytes:
        if len(self._pending) < size:
            raise DeviceTimeoutError(f"received {len(self._pending)} of {size} bytes")
        chunk, self._pending = self._pending[:size], self._pending[size:]
        return chunk

    @contextmanager
    def open(self) -> Iterator["FakeBus"]:
        self.opened += 1
        yield self
