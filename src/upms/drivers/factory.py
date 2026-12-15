from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from upms.config import SerialConfig
from upms.db.readings import DeviceRow
from upms.drivers.base import Driver
from upms.drivers.bms.ztt import ZttBms
from upms.drivers.di import DigitalInputDriver
from upms.drivers.rectifier.huawei import HuaweiRectifier
from upms.drivers.sensor.th_modbus import ThModbusSensor
from upms.hw.serial_port import open_link
from upms.hw.snmp import PysnmpSource

DEFAULT_COMMUNITY = "public"


def build_driver(
    device: DeviceRow,
    rs485: SerialConfig,
    read_di_levels: Callable[[], Mapping[str, int]] | None,
) -> Driver | None:
    kind, brand = device.kind, device.brand.upper()
    if kind == "rectifier" and brand == "HUAWEI" and device.port:
        community = str(device.options.get("community", DEFAULT_COMMUNITY))
        return HuaweiRectifier(PysnmpSource(device.port, community))
    if kind == "bms" and brand == "ZTT" and device.address:
        serial = replace(rs485, baudrate=int(device.options.get("baudrate", rs485.baudrate)))
        return ZttBms(lambda: open_link(serial), device.address, device.address - 1)
    if kind == "sensor" and brand == "TH" and device.address:
        return ThModbusSensor(lambda: open_link(rs485), device.address)
    if kind == "di" and read_di_levels is not None:
        return DigitalInputDriver(read_di_levels, device.options)
    return None
