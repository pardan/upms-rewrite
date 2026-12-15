from __future__ import annotations

import json
from dataclasses import dataclass

SN_PREFIXES = ("UPMS6M3B3DB", "BPPMS1VHW6B")
SN_LENGTH = 18
SSH_PORT_BASE = 18000
WEB_PORT_BASE = 19000
MAX_DURATION_MIN = 120
DEFAULT_DURATION_MIN = 30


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
    # Flat JSON object as parsed by legacy remotectl_sub parse_mqtt_cmd (docs/dmt-protocol.md).
    try:
        message = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise InvalidCommandError("not JSON") from error
    if not isinstance(message, dict):
        raise InvalidCommandError("object expected")
    if message.get("set") == "reboot":
        return DmtCommand("reboot")
    if message.get("remote") == "connect":
        return DmtCommand("remote_open", _duration(message.get("duration", DEFAULT_DURATION_MIN)))
    if message.get("remote") == "disconnect":
        return DmtCommand("remote_close")
    if message.get("get") == "parameter":
        return DmtCommand("get_parameter")
    raise InvalidCommandError("no supported command")


def _duration(value: object) -> int:
    if isinstance(value, bool):
        raise InvalidCommandError("duration must be minutes")
    if isinstance(value, str) and value.strip().isdigit():
        value = int(value)
    if not isinstance(value, int):
        raise InvalidCommandError("duration must be minutes")
    if not 1 <= value <= MAX_DURATION_MIN:
        raise InvalidCommandError(f"duration must be 1..{MAX_DURATION_MIN} minutes")
    return value
