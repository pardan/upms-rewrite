import threading

from upms.remote.protocol import site_ports
from upms.services.remote_main import wait_for_ports

VALID = "UPMS6M3B3DB0000042"


class CountingNotifier:
    def __init__(self) -> None:
        self.ready_count = 0
        self.heartbeats = 0

    def ready(self) -> None:
        self.ready_count += 1

    def heartbeat(self) -> None:
        self.heartbeats += 1

    def stopping(self) -> None:
        pass


def test_waits_until_serial_number_is_provisioned() -> None:
    answers = iter(["", "", VALID])
    notifier = CountingNotifier()

    ports = wait_for_ports(lambda: next(answers), threading.Event(), notifier, poll_s=0)

    assert ports == site_ports(VALID)
    assert notifier.ready_count == 1
    assert notifier.heartbeats == 2


def test_stops_while_waiting() -> None:
    stop = threading.Event()
    notifier = CountingNotifier()

    def unprovisioned() -> str:
        stop.set()
        return ""

    assert wait_for_ports(unprovisioned, stop, notifier, poll_s=0) is None
