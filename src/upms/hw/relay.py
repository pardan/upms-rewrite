from __future__ import annotations

import time
from collections.abc import Callable

from upms.hw.lines import OutputLine

# Legacy reset_hard_modem (upms_network_v10C.c:357-369): PC11 high cuts modem power for 4 s,
# then low and 1 s settle.
POWER_OFF_S = 4.0
SETTLE_S = 1.0


class ModemRelay:
    def __init__(
        self,
        line: OutputLine,
        power_off_s: float = POWER_OFF_S,
        settle_s: float = SETTLE_S,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._line = line
        self._power_off_s = power_off_s
        self._settle_s = settle_s
        self._sleep = sleep

    def connect(self) -> None:
        self._line.set_active(False)

    def power_cycle(self) -> None:
        self._line.set_active(True)
        try:
            self._sleep(self._power_off_s)
        finally:
            self._line.set_active(False)
        self._sleep(self._settle_s)
