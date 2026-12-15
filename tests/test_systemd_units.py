import configparser
import importlib.util
from pathlib import Path

import pytest

UNITS = Path(__file__).parents[1] / "deploy" / "systemd"
APP_UNITS = sorted(path for path in UNITS.glob("upms-*.service") if " -m upms." in path.read_text())
ONESHOT = {"upms-provision.service", "upms-db-init.service"}
LONG_RUNNING = [path for path in APP_UNITS if path.name not in ONESHOT]


def read_unit(path: Path) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    parser.read(path)
    return parser


def module_of(unit: configparser.ConfigParser) -> str:
    return unit["Service"]["ExecStart"].split(" -m ")[1].strip()


@pytest.mark.parametrize("path", APP_UNITS, ids=lambda p: p.name)
def test_exec_start_module_exists(path: Path) -> None:
    unit = read_unit(path)

    assert unit["Service"]["ExecStart"].startswith("/opt/upms/current/venv/bin/python -m ")
    assert importlib.util.find_spec(module_of(unit)) is not None


@pytest.mark.parametrize("path", LONG_RUNNING, ids=lambda p: p.name)
def test_long_running_services_are_supervised(path: Path) -> None:
    service = read_unit(path)["Service"]

    assert service["Type"] == "notify"
    assert service["Restart"] == "always"
    assert int(service["WatchdogSec"]) > 0
    assert service["NoNewPrivileges"] == "yes"
    if path.name != "upms-power.service":
        assert service["ProtectSystem"] == "strict"


def test_target_wants_every_service() -> None:
    target = read_unit(UNITS / "upms.target")
    wanted = set(target["Unit"]["Wants"].split())

    assert wanted == {path.name for path in APP_UNITS}


def test_only_root_services_run_as_root() -> None:
    root_services = {
        path.name for path in APP_UNITS if read_unit(path)["Service"].get("User") == "root"
    }

    assert root_services <= {
        "upms-network.service",
        "upms-power.service",
        *ONESHOT,
    }
