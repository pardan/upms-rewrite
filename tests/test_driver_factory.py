from upms.config import SerialConfig
from upms.db.readings import DeviceRow
from upms.drivers.bms.ztt import ZttBms
from upms.drivers.di import DigitalInputDriver
from upms.drivers.factory import build_driver
from upms.drivers.rectifier.huawei import HuaweiRectifier
from upms.drivers.sensor.th_modbus import ThModbusSensor

RS485 = SerialConfig("/dev/ttyS5", 9600, 1.0, 512)


def row(kind: str, brand: str, address: int | None = None, port: str | None = None) -> DeviceRow:
    return DeviceRow(1, kind, brand, address, port, True, 10, {"community": "public123"})


def test_known_devices() -> None:
    assert isinstance(
        build_driver(row("rectifier", "HUAWEI", port="192.168.0.10"), RS485, None), HuaweiRectifier
    )
    assert isinstance(build_driver(row("bms", "ZTT", 2), RS485, None), ZttBms)
    assert isinstance(build_driver(row("sensor", "TH", 30), RS485, None), ThModbusSensor)
    assert isinstance(build_driver(row("di", "GPIO"), RS485, dict), DigitalInputDriver)


def test_unsupported_devices() -> None:
    assert build_driver(row("rectifier", "ZTE", port="1.2.3.4"), RS485, None) is None
    assert build_driver(row("bms", "SHOTO", 1), RS485, None) is None
    assert build_driver(row("di", "GPIO"), RS485, None) is None
