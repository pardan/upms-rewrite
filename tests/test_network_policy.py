from datetime import datetime, timedelta

import pytest

from upms.db.events import Event
from upms.services.network import RecoveryPolicy, next_step

T0 = datetime(2026, 12, 15, 0, 0)
POLICY = RecoveryPolicy(offline_after_s=600, step_wait_s=300, ladder_retry_s=7800)


def at(minutes: float) -> datetime:
    return T0 + timedelta(minutes=minutes)


def reset(minutes: float, step: str) -> Event:
    return Event(at(minutes), {"step": step})


@pytest.mark.parametrize(
    ("now_min", "resets", "expected"),
    [
        (9, [], None),
        (10, [], "api_reboot"),
        (14, [reset(10, "api_reboot")], None),
        (15, [reset(10, "api_reboot")], "usb_reset"),
        (20, [reset(10, "api_reboot"), reset(15, "usb_reset")], "relay_cycle"),
        (100, [reset(20, "relay_cycle")], None),
        (150, [reset(20, "relay_cycle")], "api_reboot"),
        (150, [reset(20, "unknown")], "api_reboot"),
    ],
)
def test_ladder(now_min: float, resets: list[Event], expected: str | None) -> None:
    assert next_step(at(now_min), T0, resets, len(resets), POLICY) == expected


def test_daily_limit_stops_resets() -> None:
    assert next_step(at(60), T0, [], resets_last_day=36, policy=POLICY) is None


def test_policy_from_settings_overrides_defaults() -> None:
    policy = RecoveryPolicy.from_settings({"network.step_wait_s": 60})

    assert policy.step_wait_s == 60
    assert policy.offline_after_s == 600
