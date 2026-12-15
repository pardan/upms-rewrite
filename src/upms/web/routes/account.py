from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import update

from upms.db.schema import user
from upms.web.core import Context, Web, redirect
from upms.web.security import check_password, hash_password

MIN_PASSWORD = 8


def register(app: FastAPI, web: Web) -> None:
    def page(
        request: Request, ctx: Context, status_code: int = 200, errors: dict[str, str] | None = None
    ) -> HTMLResponse:
        return web.render(
            request,
            "pages/password.html",
            ctx,
            status_code,
            errors=errors or {},
            forced=bool(ctx.user.must_change_password),
            saved=request.query_params.get("saved"),
        )

    @app.get("/password")
    def password_page(request: Request) -> HTMLResponse:
        return page(request, web.context(request))

    @app.post("/password")
    async def change_password(request: Request) -> Response:
        ctx = web.context(request)
        form = await web.form(request, ctx)
        errors = password_errors(
            form.get("current", ""),
            form.get("new", ""),
            form.get("confirm", ""),
            ctx.user.password_hash,
        )
        if errors:
            return page(request, ctx, 422, errors)
        with web.engine.begin() as connection:
            connection.execute(
                update(user)
                .where(user.c.id == ctx.user.id)
                .values(password_hash=hash_password(form["new"]), must_change_password=False)
            )
        return redirect("/", "password")


def password_errors(current: str, new: str, confirm: str, password_hash: str) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not check_password(current, password_hash):
        errors["current"] = "Password sekarang salah"
    if len(new) < MIN_PASSWORD:
        errors["new"] = "Minimal 8 karakter"
    elif new == current:
        errors["new"] = "Harus beda dari password sekarang"
    if confirm != new:
        errors["confirm"] = "Tidak sama dengan password baru"
    return errors
