from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import Engine, select

from upms.db.schema import user
from upms.db.settings import load_settings
from upms.web import queries, view
from upms.web.forms import DEFAULTS
from upms.web.security import LoginThrottle, Session, SessionSigner, role_allows
from upms.web.system import SystemInfo

HERE = Path(__file__).parent
SESSION_COOKIE = "upms_session"
PASSWORD_PATHS = ("/password", "/logout")
NAV = (
    ("/", "Dashboard", "viewer"),
    ("/bms", "BMS", "viewer"),
    ("/rectifier", "Rectifier", "viewer"),
    ("/sensors", "Sensor dan DI", "viewer"),
    ("/alarms", "Alarm", "viewer"),
    ("/datalog", "Data log", "viewer"),
    ("/events", "Event log", "viewer"),
    ("/config/mqtt", "Config", "viewer"),
    ("/users", "User", "admin"),
    ("/system", "System", "viewer"),
)


class LoginRequiredError(Exception):
    pass


class ForbiddenError(Exception):
    pass


class PasswordChangeRequiredError(Exception):
    pass


class Context:
    def __init__(self, user_row: Any, session: Session, signer: SessionSigner) -> None:
        self.user = user_row
        self.session = session
        self.csrf = signer.csrf_token(session)

    def allows(self, role: str) -> bool:
        return role_allows(self.user.role, role)


class Web:
    def __init__(
        self,
        engine: Engine,
        secret: bytes,
        now: Callable[[], datetime],
        system: SystemInfo,
        secure_cookie: bool,
    ) -> None:
        self.engine = engine
        self.now = now
        self.system = system
        self.secure_cookie = secure_cookie
        self.signer = SessionSigner(secret)
        self.throttle = LoginThrottle()
        env = Environment(
            loader=FileSystemLoader(HERE / "templates"),
            autoescape=select_autoescape(["html"]),
            trim_blocks=True,
            lstrip_blocks=True,
        )
        env.globals.update(number=view.number, ALARM_LABELS=view.ALARM_LABELS)
        self.templates = Jinja2Templates(env=env)

    def settings(self) -> dict[str, Any]:
        with self.engine.connect() as connection:
            return {**DEFAULTS, **load_settings(connection)}

    def local_time(self, current: dict[str, Any] | None = None) -> view.LocalTime:
        values = current if current is not None else self.settings()
        return view.LocalTime(int(values.get("site.utc_offset_h", 7)))

    def context(self, request: Request, minimum: str = "viewer") -> Context:
        session = self.signer.read(request.cookies.get(SESSION_COOKIE))
        if session is None:
            raise LoginRequiredError
        with self.engine.connect() as connection:
            row = connection.execute(
                select(user).where(user.c.id == session.user_id, user.c.enabled.is_(True))
            ).first()
        if row is None:
            raise LoginRequiredError
        ctx = Context(row, session, self.signer)
        if row.must_change_password and request.url.path not in PASSWORD_PATHS:
            raise PasswordChangeRequiredError
        if not ctx.allows(minimum):
            raise ForbiddenError
        return ctx

    async def form(self, request: Request, ctx: Context) -> dict[str, str]:
        form = {key: str(value) for key, value in (await request.form()).items()}
        if not self.signer.check_csrf(ctx.session, form.get("csrf")):
            raise ForbiddenError
        return form

    def render(
        self,
        request: Request,
        template: str,
        ctx: Context | None,
        status_code: int = 200,
        **values: Any,
    ) -> HTMLResponse:
        page: dict[str, Any] = {
            "theme": "dark" if request.cookies.get("theme") == "dark" else "light",
            "time": self.local_time(),
            "path": request.url.path,
            "ctx": ctx,
            **values,
        }
        if ctx is not None:
            with self.engine.connect() as connection:
                page["header"] = queries.header(connection, self.now())
            page["nav"] = [(href, label) for href, label, role in NAV if ctx.allows(role)]
        return self.templates.TemplateResponse(request, template, page, status_code=status_code)

    def fragment(self, request: Request, template: str, **values: Any) -> HTMLResponse:
        return self.templates.TemplateResponse(
            request, template, {"time": self.local_time(), **values}
        )


def redirect(location: str, message: str = "") -> RedirectResponse:
    target = f"{location}?saved={message}" if message else location
    return RedirectResponse(target, status_code=303)


def int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except ValueError:
        return None
