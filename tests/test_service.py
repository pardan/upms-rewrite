import threading

from upms.service import run_service


class RecordingNotifier:
    def __init__(self) -> None:
        self.events: list[str] = []

    def ready(self) -> None:
        self.events.append("ready")

    def heartbeat(self) -> None:
        self.events.append("heartbeat")

    def stopping(self) -> None:
        self.events.append("stopping")


class FlakyService:
    name = "flaky"
    interval_s = 0.0

    def __init__(self) -> None:
        self.calls = 0

    def tick(self) -> None:
        self.calls += 1
        if self.calls == 1:
            raise RuntimeError("device gone")


def test_failed_tick_keeps_service_running() -> None:
    service = FlakyService()
    notifier = RecordingNotifier()

    run_service(service, threading.Event(), notifier, max_ticks=3)

    assert service.calls == 3
    assert notifier.events == ["ready", "heartbeat", "heartbeat", "heartbeat", "stopping"]


def test_stop_event_ends_loop() -> None:
    service = FlakyService()
    stop = threading.Event()
    stop.set()

    run_service(service, stop, RecordingNotifier())

    assert service.calls == 0
