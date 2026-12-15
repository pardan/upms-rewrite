from __future__ import annotations

import secrets
from collections.abc import Awaitable, Callable
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import Engine, exc, select

from upms.db.schema import utcnow
from upms.web.core import (
    HERE,
    ForbiddenError,
    LoginRequiredError,
    PasswordChangeRequiredError,
    Web,
)
from upms.web.routes import account, admin, auth, config, pages
from upms.web.system import SystemInfo

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "font-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}


def create_app(
    engine: Engine,
    secret: bytes,
    *,
    now: Callable[[], datetime] = utcnow,
    system: SystemInfo | None = None,
    secure_cookie: bool = False,
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    web = Web(engine, secret, now, system or SystemInfo(), secure_cookie)

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    @app.exception_handler(LoginRequiredError)
    async def login_required(request: Request, _error: LoginRequiredError) -> Response:
        if request.headers.get("X-Fragment"):
            return Response(status_code=401)
        return RedirectResponse("/login", status_code=303)

    @app.exception_handler(PasswordChangeRequiredError)
    async def password_change_required(
        request: Request, _error: PasswordChangeRequiredError
    ) -> Response:
        if request.headers.get("X-Fragment"):
            return Response(status_code=401)
        return RedirectResponse("/password", status_code=303)

    @app.exception_handler(ForbiddenError)
    async def forbidden(_request: Request, _error: ForbiddenError) -> Response:
        return HTMLResponse("Tidak diizinkan", status_code=403)

    @app.get("/health")
    def health() -> JSONResponse:
        try:
            with engine.connect() as connection:
                connection.execute(select(1))
        except exc.SQLAlchemyError:
            return JSONResponse({"database": "down"}, status_code=503)
        return JSONResponse({"database": "ok"})

    for module in (auth, account, pages, config, admin):
        module.register(app, web)
    return app


def random_secret() -> bytes:
    return secrets.token_bytes(32)
