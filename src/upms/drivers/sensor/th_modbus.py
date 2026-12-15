from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager

from upms.drivers.base import DriverError, Reading
from upms.hw.modbus import READ_HOLDING_REGISTERS, READ_INPUT_REGISTERS, Link, read_registers, words

LinkFactory = Callable[[], AbstractContextManager[Link]]

# Legacy read_th (upms/upms_sensor.c:284-317): input registers 1-2, fallback holding 0-1,
# temperature and humidity as signed tenths.
REGISTER_MAPS = ((READ_INPUT_REGISTERS, 1), (READ_HOLDING_REGISTERS, 0))


class ThModbusSensor:
    kind = "sensor"
    brand = "TH"

    def __init__(self, open_link: LinkFactory, address: int) -> None:
        self._open_link = open_link
        self._address = address

    def read(self) -> Reading:
        errors = []
        with self._open_link() as link:
            for function, start in REGISTER_MAPS:
                try:
                    data = read_registers(link, self._address, function, start, 2)
                except DriverError as error:
                    errors.append(f"fc{function}: {error}")
                    continue
                temp, hum = words(data, signed=True)
                return Reading({"temp_c": temp / 10, "hum_pct": hum / 10})
        raise DriverError("; ".join(errors))
