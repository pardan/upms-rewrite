from __future__ import annotations

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.hw.gpio import output_line
from upms.hw.modem import HiLinkModem
from upms.hw.relay import ModemRelay
from upms.hw.usb import reset_modem
from upms.service import main as run_main
from upms.services.network import SERVICE, NetworkService


def usb_reset() -> None:
    reset_modem()


def main() -> None:
    config = load_config(service="network")
    engine = create_db_engine(database_url(config.database))
    try:
        with (
            output_line(config.gpio.chip, config.gpio.modem_relay, SERVICE) as relay_line,
            HiLinkModem() as modem,
        ):
            actions = {
                "api_reboot": modem.reboot,
                "usb_reset": usb_reset,
                "relay_cycle": ModemRelay(relay_line).power_cycle,
            }
            run_main(NetworkService(engine, modem.read_info, actions))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
