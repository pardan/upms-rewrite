from __future__ import annotations

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.drivers.factory import build_driver
from upms.hw.gpio import input_lines
from upms.service import main as run_main
from upms.services.collector import SERVICE, CollectorService


def main() -> None:
    config = load_config()
    engine = create_db_engine(database_url(config.database))
    gpio = config.gpio
    offsets = {"door": gpio.di_door, "batt_stolen": gpio.di_battery, "v48": gpio.di_mains}
    try:
        with input_lines(gpio.chip, offsets, SERVICE) as inputs:
            run_main(
                CollectorService(
                    engine, lambda device: build_driver(device, config.rs485, inputs.levels)
                )
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
