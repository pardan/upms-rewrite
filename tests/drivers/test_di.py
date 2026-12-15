import pytest

from upms.drivers.di import DigitalInputDriver

ENABLED_OPEN = {"enabled": True, "alarm_when": "open", "invert": False}


@pytest.mark.parametrize(
    ("levels", "options", "expected"),
    [
        (
            {"door": 1, "batt_stolen": 0, "v48": 1},
            {"door": ENABLED_OPEN, "batt_stolen": ENABLED_OPEN},
            {"door": 1, "door_alarm": 1, "batt_stolen": 0, "batt_stolen_alarm": 0, "v48": 1},
        ),
        (
            {"door": 1, "batt_stolen": 1, "v48": 0},
            {"door": {**ENABLED_OPEN, "invert": True}, "batt_stolen": {"enabled": False}},
            {"door": 0, "door_alarm": 0, "batt_stolen": 0, "batt_stolen_alarm": 0, "v48": 0},
        ),
        (
            {"door": 0, "batt_stolen": 0, "v48": 1},
            {"door": {**ENABLED_OPEN, "alarm_when": "close"}, "batt_stolen": ENABLED_OPEN},
            {"door": 0, "door_alarm": 1, "batt_stolen": 0, "batt_stolen_alarm": 0, "v48": 1},
        ),
    ],
)
def test_levels_to_reading(
    levels: dict[str, int], options: dict[str, dict[str, object]], expected: dict[str, int]
) -> None:
    assert DigitalInputDriver(lambda: levels, options).read().values == expected
