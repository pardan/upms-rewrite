from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any

from upms.drivers.base import Reading

ALARM_INPUTS = ("door", "batt_stolen")
OPEN_LEVEL = 1


class DigitalInputDriver:
    kind = "di"
    brand = "GPIO"

    def __init__(
        self, read_levels: Callable[[], Mapping[str, int]], options: Mapping[str, Any]
    ) -> None:
        self._read_levels = read_levels
        self._options = options

    def read(self) -> Reading:
        levels = self._read_levels()
        values: dict[str, int] = {"v48": int(levels["v48"])}
        for name in ALARM_INPUTS:
            values[name], values[f"{name}_alarm"] = self._evaluate(name, int(levels[name]))
        return Reading(dict(values))

    def _evaluate(self, name: str, level: int) -> tuple[int, int]:
        # Legacy read_di (upms/upms_sensor.c:458-488): invert first, alarm when the level
        # equals the configured trigger, disabled inputs report 0 / 0.
        options = self._options.get(name, {})
        if not options.get("enabled", True):
            return 0, 0
        if options.get("invert", False):
            level = 1 - level
        trigger_level = (
            OPEN_LEVEL if options.get("alarm_when", "open") == "open" else 1 - OPEN_LEVEL
        )
        return level, int(level == trigger_level)
