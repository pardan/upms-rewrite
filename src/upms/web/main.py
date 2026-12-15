from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator

import uvicorn
from fastapi import FastAPI

from upms.config import load_config
from upms.db.engine import create_db_engine, database_url
from upms.service import configure_logging
from upms.systemd import SystemdNotifier
from upms.web.app import create_app, random_secret

HEARTBEAT_S = 10
PORT = 80


def build() -> FastAPI:
    config = load_config(service="web")
    engine = create_db_engine(database_url(config.database))
    secret = config.web_secret.value.encode() if config.web_secret else random_secret()
    app = create_app(engine, secret)
    notifier = SystemdNotifier()

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        notifier.ready()

        async def heartbeat() -> None:
            while True:
                notifier.heartbeat()
                await asyncio.sleep(HEARTBEAT_S)

        task = asyncio.create_task(heartbeat())
        try:
            yield
        finally:
            task.cancel()
            notifier.stopping()
            engine.dispose()

    app.router.lifespan_context = lifespan
    return app


def main() -> None:
    configure_logging()
    uvicorn.run(build(), host="0.0.0.0", port=PORT, proxy_headers=False, server_header=False)


if __name__ == "__main__":
    main()
