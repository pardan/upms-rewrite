import contextlib
from collections.abc import Iterator

from tools.record_bus import frame_gap_s, split_frames


class TimedSource:
    def __init__(self, events: list[tuple[float, bytes]]) -> None:
        self._events = iter(events)
        self.now = 0.0

    def read(self, size: int = 1, /) -> bytes:
        try:
            self.now, chunk = next(self._events)
        except StopIteration as stop:
            raise EOFError from stop
        return chunk


def collect(source: TimedSource, gap_s: float, max_bytes: int) -> list[bytes]:
    frames: list[bytes] = []
    generator: Iterator[bytes] = split_frames(source, gap_s, max_bytes, clock=lambda: source.now)
    with contextlib.suppress(EOFError):
        frames.extend(generator)
    return frames


def test_gap_at_9600_baud() -> None:
    assert round(frame_gap_s(9600), 5) == 0.00365


def test_frames_split_on_silence() -> None:
    source = TimedSource(
        [(0.000, b"\x01"), (0.001, b"\x03"), (0.010, b"\x01"), (0.011, b"\x04"), (0.012, b"")]
    )

    assert collect(source, gap_s=0.004, max_bytes=64) == [b"\x01\x03", b"\x01\x04"]


def test_frames_split_on_length_limit() -> None:
    source = TimedSource([(i * 0.001, b"x") for i in range(5)] + [(0.01, b"")])

    assert collect(source, gap_s=0.004, max_bytes=2) == [b"xx", b"xx", b"x"]
