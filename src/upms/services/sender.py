from __future__ import annotations

import logging
import socket
import time
from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import Engine

from upms.config import load_config
from upms.db import outbox
from upms.db.engine import create_db_engine, database_url
from upms.db.schema import utcnow
from upms.db.settings import load_settings
from upms.mqtt import MqttPublisher, Publisher, PublishError
from upms.service import main as run_main

DEFAULT_RETENTION_DAYS = 30
PURGE_INTERVAL_S = 3600

log = logging.getLogger("upms-sender")


class SenderService:
    name = "upms-sender"

    def __init__(
        self,
        engine: Engine,
        publisher: Publisher,
        *,
        interval_s: float = 5.0,
        batch_size: int = 50,
        now: Callable[[], datetime] = utcnow,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval_s = interval_s
        self._engine = engine
        self._publisher = publisher
        self._batch_size = batch_size
        self._now = now
        self._monotonic = monotonic
        self._next_purge_at = 0.0

    def tick(self) -> None:
        self._send_pending()
        if self._monotonic() >= self._next_purge_at:
            self._purge_sent()
            self._next_purge_at = self._monotonic() + PURGE_INTERVAL_S

    def _send_pending(self) -> None:
        with self._engine.connect() as connection:
            messages = outbox.pending_messages(connection, self._batch_size)
        try:
            self._publisher.ensure_connected()
        except PublishError as error:
            self._go_offline(str(error))
            return
        for message in messages:
            try:
                self._publisher.publish(message.topic, message.payload)
            except PublishError as error:
                self._go_offline(str(error), failed_message_id=message.id)
                return
            with self._engine.begin() as connection:
                outbox.mark_sent(connection, message.id, self._now())
                outbox.set_link_online(connection, self._now())
        if not messages:
            with self._engine.begin() as connection:
                outbox.set_link_online(connection, self._now())

    def _go_offline(self, error: str, failed_message_id: int | None = None) -> None:
        log.warning("offline: %s", error)
        with self._engine.begin() as connection:
            if failed_message_id is not None:
                outbox.record_failed_attempt(connection, failed_message_id)
            outbox.set_link_offline(connection, error)

    def _purge_sent(self) -> None:
        with self._engine.begin() as connection:
            days = load_settings(connection).get("retention_days", DEFAULT_RETENTION_DAYS)
            removed = outbox.purge_sent_before(connection, self._now() - timedelta(days=days))
        if removed:
            log.info("purged %d sent messages", removed)


def main() -> None:
    config = load_config(service="sender")
    engine = create_db_engine(database_url(config.database))
    publisher = MqttPublisher(config.nms, client_id=f"upms-{socket.gethostname()}")
    try:
        run_main(SenderService(engine, publisher))
    finally:
        publisher.close()
        engine.dispose()


if __name__ == "__main__":
    main()
