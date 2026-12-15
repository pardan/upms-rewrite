from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from pathlib import Path

SYSFS_USB_DEVICES = Path("/sys/bus/usb/devices")
MODEM_VENDOR_IDS = frozenset({"12d1", "19d2"})
DEAUTHORIZED_S = 2.0


class UsbError(Exception):
    pass


def find_devices(
    vendor_ids: Iterable[str] = MODEM_VENDOR_IDS, root: Path = SYSFS_USB_DEVICES
) -> list[Path]:
    wanted = {vendor.lower() for vendor in vendor_ids}
    found = []
    for device in sorted(root.iterdir()):
        vendor_file = device / "idVendor"
        if ":" in device.name or not vendor_file.is_file():
            continue
        if vendor_file.read_text().strip().lower() in wanted:
            found.append(device)
    return found


def reset_device(
    device: Path,
    deauthorized_s: float = DEAUTHORIZED_S,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    authorized = device / "authorized"
    try:
        authorized.write_text("0")
        try:
            sleep(deauthorized_s)
        finally:
            authorized.write_text("1")
    except OSError as error:
        raise UsbError(f"reset {device.name}: {error}") from error


def reset_modem(
    vendor_ids: Iterable[str] = MODEM_VENDOR_IDS,
    root: Path = SYSFS_USB_DEVICES,
    sleep: Callable[[float], None] = time.sleep,
) -> list[str]:
    devices = find_devices(vendor_ids, root)
    if not devices:
        raise UsbError("no modem on USB")
    for device in devices:
        reset_device(device, sleep=sleep)
    return [device.name for device in devices]
