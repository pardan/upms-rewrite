import tomllib

import pytest

from upms.config import Secret
from upms.remote.frpc import TunnelConfig, render_config
from upms.remote.protocol import (
    DmtCommand,
    InvalidCommandError,
    SitePorts,
    parse_dmt_command,
    site_ports,
)


def test_ports_from_serial_number() -> None:
    ports = site_ports("UPMS6M3B3DBBU19765")

    assert ports == SitePorts(ssh=18765, web=19765)
    assert ports.site_id == 19765


@pytest.mark.parametrize(
    "serial_number", ["", "XXXX6M3B3DBBU19765", "UPMS6M3B3DBBU197A5", "UPMS6M3B3DBBU1976"]
)
def test_unusable_serial_number(serial_number: str) -> None:
    with pytest.raises(ValueError, match="serial number"):
        site_ports(serial_number)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        (b'{"set": "reboot"}', DmtCommand("reboot")),
        (b'{"remote": "connect", "duration": 15}', DmtCommand("remote_open", 15)),
        (b'{"remote": "connect", "duration": "45"}', DmtCommand("remote_open", 45)),
        (b'{"remote": "connect"}', DmtCommand("remote_open", 30)),
        (b'{"remote": "disconnect", "duration": 30}', DmtCommand("remote_close")),
        (b'{"get": "parameter", "host": "evil.example", "user": "x"}', DmtCommand("get_parameter")),
    ],
)
def test_parse_commands(payload: bytes, expected: DmtCommand) -> None:
    assert parse_dmt_command(payload) == expected


@pytest.mark.parametrize(
    "payload",
    [
        b"reboot",
        b"[]",
        b"{}",
        b'{"set": ["reboot", 2]}',
        b'{"set": "shutdown"}',
        b'{"server": "saved", "ipserver": "1.2.3.4"}',
        b'{"remote": "connect", "duration": 0}',
        b'{"remote": "connect", "duration": 121}',
        b'{"remote": "connect", "duration": true}',
        b'{"remote": "connect", "duration": "abc"}',
        b"\xff",
    ],
)
def test_rejects_invalid_commands(payload: bytes) -> None:
    with pytest.raises(InvalidCommandError):
        parse_dmt_command(payload)


def test_frpc_config() -> None:
    config = TunnelConfig("103.82.242.39", 40000, Secret('to"ken'), SitePorts(18765, 19765))

    parsed = tomllib.loads(render_config(config))

    assert parsed["serverAddr"] == "103.82.242.39"
    assert parsed["auth"] == {"method": "token", "token": 'to"ken'}
    assert parsed["transport"]["tls"]["enable"] is True
    assert [(p["name"], p["localPort"], p["remotePort"]) for p in parsed["proxies"]] == [
        ("ssh18765", 22, 18765),
        ("web19765", 80, 19765),
    ]
