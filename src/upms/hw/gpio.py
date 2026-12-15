from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import gpiod
from gpiod.line import Direction, Value


class GpiodOutput:
    def __init__(self, request: gpiod.LineRequest, offset: int) -> None:
        self._request = request
        self._offset = offset

    def set_active(self, active: bool) -> None:
        self._request.set_value(self._offset, Value.ACTIVE if active else Value.INACTIVE)


@contextmanager
def output_line(
    chip: str, offset: int, consumer: str, active: bool = False, active_low: bool = False
) -> Iterator[GpiodOutput]:
    settings = gpiod.LineSettings(
        direction=Direction.OUTPUT,
        output_value=Value.ACTIVE if active else Value.INACTIVE,
        active_low=active_low,
    )
    with gpiod.request_lines(chip, consumer=consumer, config={offset: settings}) as request:
        yield GpiodOutput(request, offset)
