from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import Engine

from upms.db import commands, events
from upms.db.schema import utcnow
from upms.db.settings import load_settings
from upms.payload.nms import render
from upms.payload.snapshot import build_snapshot, load_device_states
from upms.remote.protocol import InvalidCommandError, parse_dmt_command

SERVICE = "upms-remote"
TUNNEL_COMMANDS = ("remote_open", "remote_close")
STATUS_TOPIC = "dmt/spms/remote_status"
PARAMETER_TOPIC = "dmt/spms/parameter"
ONLINE, OFFLINE = "online", "offline"

log = logging.getLogger(SERVICE)


class Tunnel(Protocol):
    @property
    def running(self) -> bool: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


class RemoteService:
    name = SERVICE

    def __init__(
        self,
        engine: Engine,
        tunnel: Tunnel,
        inbox: Callable[[], list[bytes]],
        report: Callable[[str, str], None],
        site_id: int,
        *,
        interval_s: float = 2.0,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.interval_s = interval_s
        self._engine = engine
        self._tunnel = tunnel
        self._inbox = inbox
        self._report = report
        self._site_id = site_id
        self._now = now
        self._open_until: datetime | None = None
        self._duration_min = 0

    def tick(self) -> None:
        for payload in self._inbox():
            self._accept(payload)
        self._run_commands()
        self._watch_tunnel()

    def _accept(self, payload: bytes) -> None:
        try:
            command = parse_dmt_command(payload)
        except InvalidCommandError as error:
            log.warning("rejected DMT command: %s", error)
            self._log("remote_rejected", {"error": str(error), "payload": payload[:200].hex()})
            return
        if command.kind == "get_parameter":
            self._send_parameter()
            return
        args = {"duration_min": command.duration_min} if command.duration_min else None
        with self._engine.begin() as connection:
            commands.submit(connection, command.kind, "dmt", args)

    def _run_commands(self) -> None:
        while True:
            with self._engine.begin() as connection:
                command = commands.claim_next(connection, TUNNEL_COMMANDS)
            if command is None:
                return
            error = None
            if command.kind == "remote_open":
                error = self._open(int(command.args.get("duration_min", 0)), command.created_by)
            else:
                self._close("requested by " + command.created_by)
            with self._engine.begin() as connection:
                commands.finish(connection, command.id, error is None, self._now(), error or "")

    def _open(self, duration_min: int, requested_by: str) -> str | None:
        try:
            self._tunnel.start()
        except OSError as failure:
            self._log("remote_failed", {"error": str(failure)})
            self._send_status("connect", duration_min, OFFLINE)
            return f"{type(failure).__name__}: {failure}"
        self._open_until = self._now() + timedelta(minutes=duration_min)
        self._duration_min = duration_min
        self._log("remote_open", {"duration_min": duration_min, "by": requested_by})
        self._send_status("connect", duration_min, ONLINE)
        return None

    def _close(self, reason: str) -> None:
        self._tunnel.stop()
        if self._open_until is not None:
            self._log("remote_close", {"reason": reason})
            self._send_status("disconnect", self._duration_min, OFFLINE)
        self._open_until = None
        self._duration_min = 0

    def _watch_tunnel(self) -> None:
        if self._open_until is None:
            return
        if self._now() >= self._open_until:
            self._close("duration ended")
        elif not self._tunnel.running:
            self._log("remote_failed", {"error": "frpc exited"})
            self._send_status("connect", self._duration_min, OFFLINE)
            self._open_until = None
            self._tunnel.stop()

    def _send_status(self, remote: str, duration_min: int, status: str) -> None:
        message = {
            "port": self._site_id,
            "remote": remote,
            "duration": duration_min,
            "status": status,
        }
        try:
            self._report(STATUS_TOPIC, json.dumps(message))
        except Exception as failure:
            log.warning("status not sent: %s", failure)

    def _send_parameter(self) -> None:
        now = self._now()
        with self._engine.connect() as connection:
            settings = load_settings(connection)
            payload = render(build_snapshot(load_device_states(connection, now), settings, now))
        try:
            self._report(PARAMETER_TOPIC, payload)
        except Exception as failure:
            log.warning("parameter not sent: %s", failure)
            return
        self._log("parameter_sent", {"topic": PARAMETER_TOPIC})

    def _log(self, event: str, detail: dict[str, Any]) -> None:
        with self._engine.begin() as connection:
            events.log_event(connection, SERVICE, event, self._now(), detail)
