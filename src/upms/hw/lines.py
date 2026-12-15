from __future__ import annotations

from typing import Protocol


class OutputLine(Protocol):
    def set_active(self, active: bool) -> None: ...
