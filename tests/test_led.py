import pytest

from upms.services.led import LedService, SiteState


class Led:
    def __init__(self) -> None:
        self.on = False

    def set_active(self, active: bool) -> None:
        self.on = active


class Clock:
    def __init__(self) -> None:
        self.now = 100.0


def sample(state: SiteState, times_ms: list[int]) -> list[tuple[bool, bool]]:
    clock = Clock()
    run, alarm = Led(), Led()
    service = LedService(lambda: state, run, alarm, monotonic=lambda: clock.now)
    samples = []
    for ms in times_ms:
        clock.now = 100.0 + ms / 1000
        service.tick()
        samples.append((run.on, alarm.on))
    return samples


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (SiteState.NORMAL, [(True, False), (False, False), (True, False), (False, False)]),
        (SiteState.OFFLINE, [(True, True), (False, True), (True, True), (False, True)]),
        (SiteState.ALARM, [(True, True), (False, True), (True, False), (False, False)]),
    ],
)
def test_patterns(state: SiteState, expected: list[tuple[bool, bool]]) -> None:
    assert sample(state, [0, 600, 1000, 1600]) == expected


def test_database_down_blinks_run_fast() -> None:
    assert [run for run, _ in sample(SiteState.DATABASE_DOWN, [0, 130, 250, 380])] == [
        True,
        False,
        True,
        False,
    ]


def test_state_is_refreshed_every_five_seconds() -> None:
    calls: list[int] = []
    clock = Clock()

    def read_state() -> SiteState:
        calls.append(1)
        return SiteState.NORMAL

    service = LedService(read_state, Led(), Led(), monotonic=lambda: clock.now)
    for step in range(41):
        clock.now = 100.0 + step * 0.25
        service.tick()

    assert len(calls) == 3
