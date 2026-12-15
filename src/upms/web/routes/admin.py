from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import Engine, insert, select, update

from upms.db import commands
from upms.db.schema import user
from upms.web import queries, view
from upms.web.core import Context, Web, redirect
from upms.web.security import ROLES, hash_password

REMOTE_MINUTES = 30
MIN_PASSWORD = 8


def register(app: FastAPI, web: Web) -> None:
    register_users(app, web)
    register_system(app, web)


def register_users(app: FastAPI, web: Web) -> None:
    def users_page(
        request: Request,
        ctx: Context,
        status_code: int = 200,
        errors: dict[str, str] | None = None,
        new_values: dict[str, str] | None = None,
    ) -> HTMLResponse:
        with web.engine.connect() as connection:
            rows = queries.users(connection)
        return web.render(
            request,
            "pages/users.html",
            ctx,
            status_code,
            users=rows,
            roles=ROLES,
            errors=errors or {},
            new_values=new_values or {},
            saved=request.query_params.get("saved"),
        )

    @app.get("/users")
    def users(request: Request) -> HTMLResponse:
        return users_page(request, web.context(request, "admin"))

    @app.post("/users")
    async def add_user(request: Request) -> Response:
        ctx = web.context(request, "admin")
        form = await web.form(request, ctx)
        username = form.get("username", "").strip()
        password = form.get("password", "")
        role = form.get("role", "")
        errors = user_errors(username, password, role, web.engine)
        if errors:
            return users_page(request, ctx, 422, errors, form)
        with web.engine.begin() as connection:
            connection.execute(
                insert(user).values(
                    username=username,
                    password_hash=hash_password(password),
                    role=role,
                    enabled=True,
                    must_change_password=True,
                )
            )
        return redirect("/users", "user")

    @app.post("/users/{user_id}")
    async def update_user(request: Request, user_id: int) -> Response:
        ctx = web.context(request, "admin")
        form = await web.form(request, ctx)
        role = form.get("role", "")
        enabled = form.get("enabled") == "on"
        password = form.get("password", "")
        if role not in ROLES or (password and len(password) < MIN_PASSWORD):
            return redirect("/users", "invalid")
        if user_id == ctx.user.id and (role != "admin" or not enabled):
            return redirect("/users", "self")
        values: dict[str, Any] = {"role": role, "enabled": enabled}
        if password:
            values["password_hash"] = hash_password(password)
            values["must_change_password"] = True
        with web.engine.begin() as connection:
            connection.execute(update(user).where(user.c.id == user_id).values(**values))
        return redirect("/users", "user")


def register_system(app: FastAPI, web: Web) -> None:
    @app.get("/system")
    def system_page(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        with web.engine.connect() as connection:
            remote = queries.remote_until(connection, web.now())
            recent = queries.events(connection, limit=10)
        return web.render(
            request,
            "pages/system.html",
            ctx,
            services=web.system.services(),
            version=web.system.version(),
            remote_until=remote,
            remote_minutes=REMOTE_MINUTES,
            recent=recent,
            labels=view.EVENT_LABELS,
            saved=request.query_params.get("saved"),
        )

    async def submit(request: Request, kind: str, args: dict[str, Any] | None = None) -> Response:
        ctx = web.context(request, "operator")
        await web.form(request, ctx)
        with web.engine.begin() as connection:
            commands.submit(connection, kind, f"web:{ctx.user.username}", args)
        return redirect("/system", kind)

    @app.post("/system/reboot")
    async def reboot(request: Request) -> Response:
        return await submit(request, "reboot")

    @app.post("/system/remote/open")
    async def remote_open(request: Request) -> Response:
        return await submit(request, "remote_open", {"duration_min": REMOTE_MINUTES})

    @app.post("/system/remote/close")
    async def remote_close(request: Request) -> Response:
        return await submit(request, "remote_close")


def user_errors(username: str, password: str, role: str, engine: Engine) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not username:
        errors["username"] = "Wajib diisi"
    elif len(username) > 64 or not username.replace("_", "").replace("-", "").isalnum():
        errors["username"] = "Hanya huruf, angka, _ dan -"
    else:
        with engine.connect() as connection:
            if connection.execute(select(user.c.id).where(user.c.username == username)).first():
                errors["username"] = "Username sudah dipakai"
    if len(password) < MIN_PASSWORD:
        errors["password"] = "Minimal 8 karakter"
    if role not in ROLES:
        errors["role"] = "Wajib diisi"
    return errors
