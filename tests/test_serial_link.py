import pytest

from upms.drivers.base import DeviceTimeoutError, InvalidFrameError
from upms.hw.serial_port import SerialLink


class FakePort:
    def __init__(self, response: bytes) -> None:
        self.response = bytearray(response)
        self.written = b""

    def write(self, data: bytes, /) -> int:
        self.written += data
        return len(data)

    def read(self, size: int = 1, /) -> bytes:
        chunk = bytes(self.response[:size])
        del self.response[:size]
        return chunk

    def reset_input_buffer(self) -> None:
        pass


def test_exchange_returns_exact_frame() -> None:
    port = FakePort(b"\x01\x03\x02\x00\x10\xb9\x88extra")
    link = SerialLink(port, timeout_s=0.1, max_frame_bytes=64)

    frame = link.exchange(b"\x01\x03", expected_bytes=7)

    assert frame == b"\x01\x03\x02\x00\x10\xb9\x88"
    assert port.written == b"\x01\x03"


def test_exchange_times_out_on_short_frame() -> None:
    link = SerialLink(FakePort(b"\x01\x03"), timeout_s=0.05, max_frame_bytes=64)

    with pytest.raises(DeviceTimeoutError, match="received 2 of 7"):
        link.exchange(b"\x01", expected_bytes=7)


def test_exchange_rejects_oversized_request() -> None:
    link = SerialLink(FakePort(b""), timeout_s=0.05, max_frame_bytes=8)

    with pytest.raises(InvalidFrameError):
        link.exchange(b"\x01", expected_bytes=9)


def test_exchange_until_stops_at_limit() -> None:
    link = SerialLink(FakePort(b"x" * 100), timeout_s=1.0, max_frame_bytes=16)

    with pytest.raises(InvalidFrameError, match="without terminator"):
        link.exchange_until(b"~", terminator=b"\r")


def test_exchange_until_terminator() -> None:
    link = SerialLink(FakePort(b"~20014A00\rjunk"), timeout_s=1.0, max_frame_bytes=64)

    assert link.exchange_until(b"~", terminator=b"\r") == b"~20014A00\r"
