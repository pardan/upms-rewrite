import sys
from pathlib import Path

import pytest

from upms.hw.relay import ModemRelay
from upms.hw.usb import UsbError, find_devices, reset_modem


class RecordingLine:
    def __init__(self, log: list[str]) -> None:
        self.log = log

    def set_active(self, active: bool) -> None:
        self.log.append("cut" if active else "connect")


def test_power_cycle_cuts_then_restores() -> None:
    log: list[str] = []
    relay = ModemRelay(RecordingLine(log), sleep=lambda s: log.append(f"sleep {s}"))

    relay.power_cycle()

    assert log == ["cut", "sleep 4.0", "connect", "sleep 1.0"]


def test_power_restored_even_if_sleep_is_interrupted() -> None:
    log: list[str] = []

    def interrupted(_: float) -> None:
        raise KeyboardInterrupt

    relay = ModemRelay(RecordingLine(log), sleep=interrupted)

    with pytest.raises(KeyboardInterrupt):
        relay.power_cycle()

    assert log == ["cut", "connect"]


def make_device(root: Path, name: str, vendor: str | None) -> Path:
    device = root / name
    device.mkdir()
    if vendor is not None:
        (device / "idVendor").write_text(vendor + "\n")
    (device / "authorized").write_text("1")
    return device


def test_find_devices_skips_interfaces_and_other_vendors(tmp_path: Path) -> None:
    modem = make_device(tmp_path, "1-1", "12d1")
    if sys.platform != "win32":
        make_device(tmp_path, "1-1:1.0", "12d1")
    make_device(tmp_path, "1-2", "0bda")
    make_device(tmp_path, "usb1", None)

    assert find_devices(root=tmp_path) == [modem]


def test_reset_toggles_authorized(tmp_path: Path) -> None:
    modem = make_device(tmp_path, "1-1", "12D1")
    seen: list[str] = []

    reset = reset_modem(
        root=tmp_path, sleep=lambda _: seen.append((modem / "authorized").read_text())
    )

    assert reset == ["1-1"]
    assert seen == ["0"]
    assert (modem / "authorized").read_text() == "1"


def test_reset_without_modem(tmp_path: Path) -> None:
    make_device(tmp_path, "1-2", "0bda")

    with pytest.raises(UsbError, match="no modem"):
        reset_modem(root=tmp_path)
