from __future__ import annotations

import argparse
import contextlib
import json
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, TextIO

import serial

MODBUS_SILENT_CHARS = 3.5
BITS_PER_CHAR = 10


class ByteSource(Protocol):
    def read(self, size: int = 1, /) -> bytes: ...


def frame_gap_s(baudrate: int) -> float:
    return max(MODBUS_SILENT_CHARS * BITS_PER_CHAR / baudrate, 0.00175)


def split_frames(
    source: ByteSource,
    gap_s: float,
    max_frame_bytes: int,
    clock: Callable[[], float] = time.monotonic,
) -> Iterator[bytes]:
    frame = bytearray()
    last_byte_at = clock()
    while True:
        chunk = source.read(1)
        now = clock()
        if frame and (not chunk or now - last_byte_at > gap_s or len(frame) >= max_frame_bytes):
            yield bytes(frame)
            frame.clear()
        if chunk:
            frame += chunk
            last_byte_at = now


def frame_record(frame: bytes, port: str) -> dict[str, str | int]:
    return {
        "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "port": port,
        "len": len(frame),
        "hex": frame.hex(" "),
    }


def record_rs485(port: str, baudrate: int, output: TextIO, max_frame_bytes: int) -> None:
    gap = frame_gap_s(baudrate)
    with serial.Serial(port=port, baudrate=baudrate, timeout=gap) as link:
        for frame in split_frames(link, gap, max_frame_bytes):
            output.write(json.dumps(frame_record(frame, port)) + "\n")
            output.flush()


def snmp_walk(host: str, community: str, oid: str, timeout_s: int) -> list[str]:
    result = subprocess.run(
        ["snmpwalk", "-v2c", "-c", community, "-On", "-t", str(timeout_s), host, oid],
        capture_output=True,
        text=True,
        timeout=timeout_s * 20,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or f"snmpwalk exited {result.returncode}")
    return result.stdout.splitlines()


def record_snmp(host: str, community: str, oids: list[str], output: TextIO) -> None:
    for oid in oids:
        record = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "host": host,
            "oid": oid,
            "lines": snmp_walk(host, community, oid, timeout_s=2),
        }
        output.write(json.dumps(record) + "\n")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="record_bus")
    commands = parser.add_subparsers(dest="command", required=True)

    rs485 = commands.add_parser("rs485")
    rs485.add_argument("--port", required=True)
    rs485.add_argument("--baudrate", type=int, default=9600)
    rs485.add_argument("--max-frame-bytes", type=int, default=512)
    rs485.add_argument("--out", type=Path, required=True)

    snmp = commands.add_parser("snmp")
    snmp.add_argument("--host", required=True)
    snmp.add_argument("--community", default="public")
    snmp.add_argument("--oid", action="append", required=True)
    snmp.add_argument("--out", type=Path, required=True)

    return parser.parse_args(argv)


def main(argv: list[str]) -> None:
    args = parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("a", encoding="utf-8") as output:
        if args.command == "rs485":
            record_rs485(args.port, args.baudrate, output, args.max_frame_bytes)
        else:
            record_snmp(args.host, args.community, args.oid, output)


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        main(sys.argv[1:])
