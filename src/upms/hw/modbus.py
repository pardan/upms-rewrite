from __future__ import annotations

from typing import Protocol

from upms.drivers.base import DriverError, InvalidFrameError

READ_HOLDING_REGISTERS = 3
READ_INPUT_REGISTERS = 4
EXCEPTION_FLAG = 0x80
MAX_REGISTERS = 125


class Link(Protocol):
    def exchange(self, request: bytes, expected_bytes: int) -> bytes: ...
    def receive(self, size: int) -> bytes: ...


class ModbusExceptionError(DriverError):
    pass


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def with_crc(frame: bytes) -> bytes:
    return frame + crc16(frame).to_bytes(2, "little")


def read_request(address: int, function: int, start: int, count: int) -> bytes:
    if not 1 <= count <= MAX_REGISTERS:
        raise ValueError(f"register count {count} out of range")
    return with_crc(
        bytes([address, function]) + start.to_bytes(2, "big") + count.to_bytes(2, "big")
    )


def check_crc(frame: bytes) -> None:
    if crc16(frame[:-2]) != int.from_bytes(frame[-2:], "little"):
        raise InvalidFrameError("CRC mismatch")


def read_registers(link: Link, address: int, function: int, start: int, count: int) -> bytes:
    head = link.exchange(read_request(address, function, start, count), 3)
    if head[0] != address:
        raise InvalidFrameError(f"reply from address {head[0]}, expected {address}")
    if head[1] == function | EXCEPTION_FLAG:
        frame = head + link.receive(2)
        check_crc(frame)
        raise ModbusExceptionError(f"exception code {head[2]}")
    if head[1] != function or head[2] != count * 2:
        raise InvalidFrameError(f"unexpected header {head.hex(' ')}")
    frame = head + link.receive(count * 2 + 2)
    check_crc(frame)
    return frame[3:-2]


def words(data: bytes, signed: bool = False) -> list[int]:
    return [
        int.from_bytes(data[index : index + 2], "big", signed=signed)
        for index in range(0, len(data), 2)
    ]
