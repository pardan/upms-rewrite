from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol

import serial

from upms.config import SerialConfig
from upms.drivers.base import DeviceTimeoutError, InvalidFrameError


class Port(Protocol):
    def write(self, data: bytes, /) -> int | None: ...
    def read(self, size: int = 1, /) -> bytes: ...
    def reset_input_buffer(self) -> None: ...


class SerialLink:
    def __init__(self, port: Port, timeout_s: float, max_frame_bytes: int) -> None:
        self._port = port
        self._timeout_s = timeout_s
        self._max_frame_bytes = max_frame_bytes

    def exchange(self, request: bytes, expected_bytes: int) -> bytes:
        if expected_bytes > self._max_frame_bytes:
            raise InvalidFrameError(f"expected {expected_bytes} bytes exceeds limit")
        self._port.reset_input_buffer()
        self._port.write(request)
        return self.receive(expected_bytes)

    def receive(self, size: int) -> bytes:
        if size > self._max_frame_bytes:
            raise InvalidFrameError(f"expected {size} bytes exceeds limit")
        return self._read_exact(size)

    def exchange_until(self, request: bytes, terminator: bytes) -> bytes:
        self._port.reset_input_buffer()
        self._port.write(request)
        deadline = time.monotonic() + self._timeout_s
        frame = bytearray()
        while not frame.endswith(terminator):
            if len(frame) >= self._max_frame_bytes:
                raise InvalidFrameError("frame exceeds limit without terminator")
            if time.monotonic() > deadline:
                raise DeviceTimeoutError(f"no terminator after {len(frame)} bytes")
            frame += self._port.read(1)
        return bytes(frame)

    def _read_exact(self, size: int) -> bytes:
        deadline = time.monotonic() + self._timeout_s
        frame = bytearray()
        while len(frame) < size:
            if time.monotonic() > deadline:
                raise DeviceTimeoutError(f"received {len(frame)} of {size} bytes")
            frame += self._port.read(size - len(frame))
        return bytes(frame)


@contextmanager
def open_link(config: SerialConfig) -> Iterator[SerialLink]:
    with serial.Serial(
        port=config.port,
        baudrate=config.baudrate,
        timeout=min(config.timeout_s, 0.2),
        write_timeout=config.timeout_s,
    ) as port:
        yield SerialLink(port, config.timeout_s, config.max_frame_bytes)
