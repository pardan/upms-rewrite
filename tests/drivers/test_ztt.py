import pytest

from tests.drivers.fake_bus import FakeBus, modbus_reply, registers
from upms.drivers.base import DriverError, InvalidFrameError
from upms.drivers.bms.ztt import (
    V1_COUNT,
    V1_SN_COUNT,
    V1_SN_START,
    ZttBms,
    parse_v3,
    v3_analog_request,
    v3_checksum,
    v3_sn_request,
)
from upms.hw.modbus import read_request


def v1_registers(
    curr: int = -150, volt: int = 5321, remain: int = 9050, full: int = 10000
) -> bytes:
    values = [0] * V1_COUNT
    values[0:8] = [curr, volt, 90, 99, remain, full, 0, 12]
    values[15:30] = [3550 + i for i in range(15)]
    values[31:35] = [250, 251, 252, 253]
    values[36] = 285
    values[37] = 271
    return registers(*values)


def sn_registers(serial_number: str) -> bytes:
    data = bytearray(V1_SN_COUNT * 2)
    data[20 : 20 + len(serial_number)] = serial_number.encode()
    return bytes(data)


def v1_bus(address: int, data: bytes, sn: bytes | None) -> FakeBus:
    replies = {read_request(address, 3, 0, V1_COUNT): modbus_reply(address, 3, data)}
    if sn is not None:
        replies[read_request(address, 3, V1_SN_START, V1_SN_COUNT)] = modbus_reply(address, 3, sn)
    return FakeBus(replies)


def v3_reply(soc: int = 88) -> bytes:
    fields = (
        "00"
        + "10"
        + "".join(f"{3300 + i:04X}" for i in range(16))
        + "04"
        + "".join(f"{2731 + 250:04X}" for _ in range(4))
        + f"{2731 + 260:04X}"
        + f"{2731 + 270:04X}"
        + f"{2731 + 290:04X}"
        + f"{(-250) & 0xFFFF:04X}"
        + f"{5280:04X}"
        + f"{8800:04X}"
        + "02"
        + f"{10000:04X}"
        + f"{37:04X}"
        + f"{soc:02X}"
        + f"{97:02X}"
    )
    body = b"21014600" + f"{len(fields):04X}".encode() + fields.encode()
    return b"~" + body + v3_checksum(body) + b"\r"


def test_v1_reading() -> None:
    bus = v1_bus(1, v1_registers(), sn_registers("ZTT123456789012"))

    values = ZttBms(bus.open, address=1, pack_index=0).read().values

    assert values["curr"] == -1.5
    assert values["volt"] == 53.21
    assert values["soc"] == 90.0
    assert values["rem_capacity_mah"] == 90500.0
    assert values["capacity_mah"] == 100000.0
    assert values["cycle"] == 12
    assert values["mos_temp"] == 28.5
    assert values["amb_temp"] == 27.1
    assert values["sn"] == "ZTT123456789012"
    assert values["protocol"] == "v1"
    assert str(values["cell_volts"]).startswith("3.550,3.551")


def test_missing_serial_number_keeps_values() -> None:
    bus = v1_bus(2, v1_registers(), None)

    values = ZttBms(bus.open, address=2, pack_index=1).read().values

    assert values["sn"] == "-"
    assert values["volt"] == 53.21


def test_no_reply_fails() -> None:
    with pytest.raises(DriverError):
        ZttBms(FakeBus().open, address=1, pack_index=0).read()


def test_zero_v1_falls_back_to_v3() -> None:
    bus = v1_bus(1, v1_registers(0, 0, 0, 0), sn_registers("X"))
    bus.replies[v3_analog_request(0)] = v3_reply()
    bus.replies[v3_sn_request(0)] = b"\x00" * 6 + b"V3SERIAL0123456789ABCDEF"

    values = ZttBms(bus.open, address=1, pack_index=0).read().values

    assert values["protocol"] == "v3"
    assert values["volt"] == 52.8
    assert values["curr"] == -2.5
    assert values["rem_capacity_mah"] == 88000.0
    assert values["capacity_mah"] == 100000.0
    assert values["amb_temp"] == 27.0
    assert values["mos_temp"] == 29.0
    assert values["soc"] == 88.0
    assert values["soh"] == 97.0
    assert values["cycle"] == 37
    assert values["sn"] == "V3SERIAL0123456789ABCDEF"


def test_zero_v1_without_v3_keeps_v1() -> None:
    bus = v1_bus(1, v1_registers(0, 0, 0, 0), None)

    values = ZttBms(bus.open, address=1, pack_index=0).read().values

    assert values["protocol"] == "v1"
    assert values["volt"] == 0.0


def test_v3_request_matches_legacy_command() -> None:
    assert v3_analog_request(0) == b"~21014642E00201FD34\r"


def test_v3_bad_checksum() -> None:
    reply = bytearray(v3_reply())
    reply[-2] = ord("0") if reply[-2] != ord("0") else ord("1")

    with pytest.raises(InvalidFrameError, match="checksum"):
        parse_v3(bytes(reply))
