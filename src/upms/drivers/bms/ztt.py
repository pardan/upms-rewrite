from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Protocol

from upms.drivers.base import DriverError, InvalidFrameError, Reading, Value
from upms.hw.modbus import READ_HOLDING_REGISTERS, read_registers, words


class ZttLink(Protocol):
    def exchange(self, request: bytes, expected_bytes: int) -> bytes: ...
    def exchange_until(self, request: bytes, terminator: bytes) -> bytes: ...
    def receive(self, size: int) -> bytes: ...


LinkFactory = Callable[[], AbstractContextManager[ZttLink]]

# Register map from legacy ztt_bms_packet_parse / read_bms_ztt (upms/upms_bms.c:736-895).
V1_START, V1_COUNT = 0x00, 0x3B
V1_SN_START, V1_SN_COUNT = 0x96, 0x1E
V1_SN_BYTES = slice(20, 35)
V1_CELL_VOLTS = slice(15, 30)
V1_CELL_TEMPS = slice(31, 35)
V1_MOS_TEMP, V1_AMBIENT_TEMP = 36, 37

# ZTT protocol v3 (ASCII, YD/T 1363 style) from legacy get_ztt_v3 (upms/upms_bms.c:648-700).
V3_MIN_REPLY = 136
V3_SN_CHECKSUMS = (0x0B, 0x0A, 0x09)
V3_KELVIN_OFFSET = 2731


def v3_checksum(body: bytes) -> bytes:
    total = (-sum(body)) & 0xFFFF
    return f"{total:04X}".encode()


def v3_analog_request(pack_index: int) -> bytes:
    body = b"21" + f"{pack_index + 1:02X}".encode() + b"4642E00201"
    return b"~" + body + v3_checksum(body) + b"\r"


def v3_sn_request(pack_index: int) -> bytes:
    if pack_index >= len(V3_SN_CHECKSUMS):
        raise DriverError(f"v3 serial number not supported for pack {pack_index + 1}")
    return bytes(
        [
            0xEF,
            pack_index + 1,
            0xBD,
            0x04,
            0x01,
            0x12,
            0x00,
            0x20,
            0xFF,
            V3_SN_CHECKSUMS[pack_index],
            0x16,
        ]
    )


def parse_v1(registers: list[int]) -> dict[str, Value]:
    signed = [value - 0x10000 if value & 0x8000 else value for value in registers]
    return {
        "curr": signed[0] / 100,
        "volt": signed[1] / 100,
        "soc": float(signed[2]),
        "soh": float(signed[3]),
        "rem_capacity_mah": signed[4] * 10.0,
        "capacity_mah": signed[5] * 10.0,
        "cycle": signed[7],
        "mos_temp": signed[V1_MOS_TEMP] / 10,
        "amb_temp": signed[V1_AMBIENT_TEMP] / 10,
        "cell_volts": ",".join(f"{v / 1000:.3f}" for v in signed[V1_CELL_VOLTS]),
        "cell_temps": ",".join(f"{v / 10:.1f}" for v in signed[V1_CELL_TEMPS]),
        "protocol": "v1",
    }


class _Cursor:
    def __init__(self, text: str, position: int) -> None:
        self._text = text
        self.position = position

    def hex(self, width: int) -> int:
        chunk = self._text[self.position : self.position + width]
        if len(chunk) != width:
            raise InvalidFrameError("v3 reply too short")
        self.position += width
        try:
            return int(chunk, 16)
        except ValueError as error:
            raise InvalidFrameError(f"v3 reply has non-hex {chunk!r}") from error

    def skip(self, width: int) -> None:
        self.position += width


def _kelvin_tenths(value: int) -> float:
    return (value - V3_KELVIN_OFFSET) / 10


def parse_v3(reply: bytes) -> dict[str, Value]:
    text = reply.decode("ascii", errors="replace")
    if len(text) < V3_MIN_REPLY or not text.startswith("~"):
        raise InvalidFrameError(f"v3 reply length {len(text)}")
    if text[7:9] != "00":
        raise InvalidFrameError(f"v3 return code {text[7:9]}")
    body, checksum = reply[1:-5], reply[-5:-1]
    if v3_checksum(body) != checksum.upper():
        raise InvalidFrameError("v3 checksum mismatch")
    cursor = _Cursor(text, 15)
    cell_count = cursor.hex(2)
    cells = [cursor.hex(4) / 1000 for _ in range(cell_count)]
    cursor.skip(2)
    cell_temps = [_kelvin_tenths(cursor.hex(4)) for _ in range(4)]
    cursor.skip(4)
    ambient = _kelvin_tenths(cursor.hex(4))
    mos = _kelvin_tenths(cursor.hex(4))
    current = cursor.hex(4)
    current = current - 0x10000 if current & 0x8000 else current
    volt = cursor.hex(4) / 100
    remaining = cursor.hex(4) / 100
    cursor.skip(2)
    full = cursor.hex(4) / 100
    cycle = cursor.hex(4)
    soc = float(cursor.hex(2))
    soh = float(cursor.hex(2))
    return {
        "curr": current / 100,
        "volt": volt,
        "soc": soc,
        "soh": soh,
        "rem_capacity_mah": remaining * 1000,
        "capacity_mah": full * 1000,
        "cycle": cycle,
        "mos_temp": mos,
        "amb_temp": ambient,
        "cell_volts": ",".join(f"{v:.3f}" for v in cells),
        "cell_temps": ",".join(f"{v:.1f}" for v in cell_temps),
        "protocol": "v3",
    }


class ZttBms:
    kind = "bms"
    brand = "ZTT"

    def __init__(self, open_link: LinkFactory, address: int, pack_index: int) -> None:
        self._open_link = open_link
        self._address = address
        self._pack_index = pack_index

    def read(self) -> Reading:
        with self._open_link() as link:
            values = parse_v1(
                words(
                    read_registers(link, self._address, READ_HOLDING_REGISTERS, V1_START, V1_COUNT)
                )
            )
            values["sn"] = self._v1_serial_number(link)
            if values["volt"] == values["rem_capacity_mah"] == values["capacity_mah"] == 0:
                values = self._try_v3(link, values)
        return Reading(values)

    def _v1_serial_number(self, link: ZttLink) -> str:
        try:
            data = read_registers(
                link, self._address, READ_HOLDING_REGISTERS, V1_SN_START, V1_SN_COUNT
            )
        except DriverError:
            return "-"
        return data[V1_SN_BYTES].decode("ascii", errors="replace").strip("\x00 ") or "-"

    def _try_v3(self, link: ZttLink, v1_values: dict[str, Value]) -> dict[str, Value]:
        try:
            values = parse_v3(link.exchange_until(v3_analog_request(self._pack_index), b"\r"))
        except DriverError:
            return v1_values
        values["sn"] = self._v3_serial_number(link)
        return values

    def _v3_serial_number(self, link: ZttLink) -> str:
        try:
            reply = link.exchange(v3_sn_request(self._pack_index), 30)
        except DriverError:
            return "-"
        return reply[6:30].decode("ascii", errors="replace").strip("\x00 ") or "-"
