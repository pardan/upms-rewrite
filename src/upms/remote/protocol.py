from __future__ import annotations

import json
from dataclasses import dataclass

SN_PREFIXES = ("UPMS6M3B3DB", "BPPMS1VHW6B")
SN_LENGTH = 18
SSH_PORT_BASE = 18000
WEB_PORT_BASE = 19000
MAX_DURATION_MIN = 120


class InvalidCommandError(Exception):
    pass


@dataclass(frozen=True)
class SitePorts:
    ssh: int
    web: int

    @property
    def site_id(self) -> int:
        return self.web


@dataclass(frozen=True)
class DmtCommand:
    kind: str
    duration_min: int = 0


def site_ports(
    serial_number: str, ssh_base: int = SSH_PORT_BASE, web_base: int = WEB_PORT_BASE
) -> SitePorts:
    # Legacy convert_sn_to_noport (upms_new/misc.c:220-251): digits at index 15-17 of the SN.
    suffix = serial_number[15:18]
    valid = (
        serial_number.startswith(SN_PREFIXES)
        and len(serial_number) == SN_LENGTH
        and suffix.isdigit()
    )
    if not valid:
        raise ValueError(f"serial number not usable for remote ports: {serial_number!r}")
    number = int(suffix)
    return SitePorts(ssh=ssh_base + number, web=web_base + number)


def parse_dmt_command(payload: bytes) -> DmtCommand:
    try:
        message = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InvalidCommandError("not JSON") from error
    action = message.get("set") if isinstance(message, dict) else None
    if not isinstance(action, list) or not action or not isinstance(action[0], str):
        raise InvalidCommandError("missing set list")
    name = action[0].lower()
    if name == "reboot":
        return DmtCommand("reboot")
    if name == "remote":
        return _remote(action[1:])
    raise InvalidCommandError(f"unsupported command {name!r}")


def _remote(arguments: list[object]) -> DmtCommand:
    mode = arguments[0] if arguments else None
    if mode == "disconnect":
        return DmtCommand("remote_close")
    duration = arguments[1] if len(arguments) > 1 else None
    if mode != "connect" or not isinstance(duration, int) or isinstance(duration, bool):
        raise InvalidCommandError("remote needs connect with minutes or disconnect")
    if not 1 <= duration <= MAX_DURATION_MIN:
        raise InvalidCommandError(f"duration must be 1..{MAX_DURATION_MIN} minutes")
    return DmtCommand("remote_open", duration)
