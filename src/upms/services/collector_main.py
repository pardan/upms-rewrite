from __future__ import annotations

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.db.status import read_dc_absent
from upms.drivers.factory import build_driver
from upms.hw.gpio import input_lines
from upms.service import main as run_main
from upms.services.collector import SERVICE, CollectorService


def main() -> None:
    config = load_config(service="collector")
    engine = create_db_engine(database_url(config.database))
    gpio = config.gpio
    offsets = {"door": gpio.di_door, "batt_stolen": gpio.di_battery}

    def dc_absent_level() -> int:
        with engine.connect() as connection:
            return 1 if read_dc_absent(connection) else 0

    try:
        with input_lines(gpio.chip, offsets, SERVICE) as inputs:
            run_main(
                CollectorService(
                    engine,
                    lambda device: build_driver(
                        device,
                        config.rs485,
                        lambda: {**inputs.levels(), "v48": dc_absent_level()},
                    ),
                )
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
