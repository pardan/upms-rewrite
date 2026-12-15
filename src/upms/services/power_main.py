from __future__ import annotations

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.hw.gpio import input_lines
from upms.service import main as run_main
from upms.services.power import SERVICE, PowerService, SystemPowerActions


def main() -> None:
    config = load_config(service="power")
    engine = create_db_engine(database_url(config.database))
    try:
        with input_lines(config.gpio.chip, {"v48": config.gpio.di_mains}, SERVICE) as inputs:
            run_main(
                PowerService(engine, lambda: inputs.levels()["v48"] == 1, SystemPowerActions())
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
