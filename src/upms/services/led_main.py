from __future__ import annotations

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.hw.gpio import output_line
from upms.service import main as run_main
from upms.services.led import SERVICE, LedService, read_site_state

# LEDs on the UPMS board light when the pin is low (legacy upms.h LED_ON 0).
LEDS_ACTIVE_LOW = True


def main() -> None:
    config = load_config(service="led")
    engine = create_db_engine(database_url(config.database))
    gpio = config.gpio
    try:
        with (
            output_line(gpio.chip, gpio.led_run, SERVICE, active_low=LEDS_ACTIVE_LOW) as run_led,
            output_line(
                gpio.chip, gpio.led_alarm, SERVICE, active_low=LEDS_ACTIVE_LOW
            ) as alarm_led,
        ):
            run_main(LedService(lambda: read_site_state(engine), run_led, alarm_led))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
