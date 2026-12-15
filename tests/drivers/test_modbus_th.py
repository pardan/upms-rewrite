import pytest

from tests.drivers.fake_bus import FakeBus, modbus_reply, registers
from upms.drivers.base import DriverError, InvalidFrameError
from upms.drivers.sensor.th_modbus import ThModbusSensor
from upms.hw.modbus import ModbusExceptionError, crc16, read_registers, read_request, with_crc


def test_crc_matches_modbus_reference() -> None:
    assert crc16(bytes.fromhex("010300000001")) == 0x0A84
    assert read_request(0x1E, 4, 1, 2) == bytes.fromhex("1e0400010002") + crc16(
        bytes.fromhex("1e0400010002")
    ).to_bytes(2, "little")


def test_read_registers_returns_data() -> None:
    bus = FakeBus({read_request(1, 3, 0, 2): modbus_reply(1, 3, registers(0x1234, 0xFFFF))})

    assert read_registers(bus, 1, 3, 0, 2) == bytes.fromhex("1234ffff")


def test_crc_error_is_rejected() -> None:
    reply = bytearray(modbus_reply(1, 3, registers(1, 2)))
    reply[-1] ^= 0xFF
    bus = FakeBus({read_request(1, 3, 0, 2): bytes(reply)})

    with pytest.raises(InvalidFrameError, match="CRC"):
        read_registers(bus, 1, 3, 0, 2)


def test_modbus_exception_is_reported() -> None:
    bus = FakeBus({read_request(1, 3, 0, 2): with_crc(bytes([1, 0x83, 2]))})

    with pytest.raises(ModbusExceptionError, match="code 2"):
        read_registers(bus, 1, 3, 0, 2)


def test_wrong_address_is_rejected() -> None:
    bus = FakeBus({read_request(1, 3, 0, 2): modbus_reply(2, 3, registers(1, 2))})

    with pytest.raises(InvalidFrameError, match="address 2"):
        read_registers(bus, 1, 3, 0, 2)


def test_th_reads_input_registers() -> None:
    bus = FakeBus({read_request(30, 4, 1, 2): modbus_reply(30, 4, registers(273, 615))})

    reading = ThModbusSensor(bus.open, 30).read()

    assert reading.values == {"temp_c": 27.3, "hum_pct": 61.5}
    assert bus.opened == 1


def test_th_falls_back_to_holding_registers_and_negative_values() -> None:
    bus = FakeBus({read_request(30, 3, 0, 2): modbus_reply(30, 3, registers(-52, 400))})

    assert ThModbusSensor(bus.open, 30).read().values == {"temp_c": -5.2, "hum_pct": 40.0}


def test_th_without_reply_fails() -> None:
    with pytest.raises(DriverError, match=r"fc4.*fc3"):
        ThModbusSensor(FakeBus().open, 30).read()
