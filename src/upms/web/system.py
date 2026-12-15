from __future__ import annotations

import shutil
import subprocess
from importlib import metadata
from pathlib import Path

UNITS = (
    ("upms-collector", "Collector"),
    ("upms-sender", "Sender"),
    ("upms-network", "Network"),
    ("upms-power", "Power"),
    ("upms-remote", "Remote"),
    ("upms-led", "LED"),
    ("upms-web", "Web"),
    ("mariadb", "MariaDB"),
)
CURRENT_RELEASE = Path("/opt/upms/current")


class SystemInfo:
    def services(self) -> list[tuple[str, str]]:
        if shutil.which("systemctl") is None:
            return [(label, "unknown") for _, label in UNITS]
        result = subprocess.run(
            ["systemctl", "is-active", *[f"{unit}.service" for unit, _ in UNITS]],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        states = result.stdout.split()
        return [
            (label, states[index] if index < len(states) else "unknown")
            for index, (_, label) in enumerate(UNITS)
        ]

    def version(self) -> str:
        if CURRENT_RELEASE.is_symlink():
            return CURRENT_RELEASE.resolve().name
        try:
            return metadata.version("upms")
        except metadata.PackageNotFoundError:
            return "-"
