from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import select

from upms.db.schema import user
from upms.web.core import SESSION_COOKIE, Web
from upms.web.security import SESSION_TTL_S, check_password


def register(app: FastAPI, web: Web) -> None:
    @app.get("/login")
    def login_page(request: Request) -> HTMLResponse:
        return web.render(request, "pages/login.html", None)

    @app.post("/login")
    async def login(request: Request) -> Response:
        form = await request.form()
        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))
        client = request.client.host if request.client else "unknown"
        if web.throttle.locked(client):
            return web.render(
                request,
                "pages/login.html",
                None,
                429,
                error="Terlalu banyak percobaan, tunggu 1 menit",
                username=username,
            )
        with web.engine.connect() as connection:
            row = connection.execute(
                select(user).where(user.c.username == username, user.c.enabled.is_(True))
            ).first()
        if row is None or not check_password(password, row.password_hash):
            web.throttle.failed(client)
            return web.render(
                request,
                "pages/login.html",
                None,
                401,
                error="Username atau password salah",
                username=username,
            )
        web.throttle.succeeded(client)
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            SESSION_COOKIE,
            web.signer.issue(row.id),
            httponly=True,
            samesite="strict",
            secure=web.secure_cookie,
            max_age=SESSION_TTL_S,
        )
        return response

    @app.post("/logout")
    async def logout(request: Request) -> Response:
        ctx = web.context(request)
        await web.form(request, ctx)
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(SESSION_COOKIE)
        return response
