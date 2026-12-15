from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import delete, exc, insert, update

from upms.db.schema import device
from upms.db.settings import save_setting
from upms.web import queries
from upms.web.core import Context, Web, int_or_none, redirect
from upms.web.forms import TABS, TABS_BY_SLUG, validate

DEVICE_KINDS = {
    "rectifier": ("HUAWEI",),
    "bms": ("ZTT",),
    "sensor": ("TH",),
    "di": ("GPIO",),
}


def register(app: FastAPI, web: Web) -> None:
    def device_page(
        request: Request,
        ctx: Context,
        status_code: int = 200,
        errors: dict[str, str] | None = None,
        new_values: dict[str, str] | None = None,
    ) -> HTMLResponse:
        with web.engine.connect() as connection:
            rows = queries.devices(connection, web.now())
        return web.render(
            request,
            "pages/config_devices.html",
            ctx,
            status_code,
            tabs=TABS,
            active_tab="device",
            devices=rows,
            kinds=DEVICE_KINDS,
            saved=request.query_params.get("saved"),
            errors=errors or {},
            new_values=new_values or {},
        )

    @app.get("/config/device")
    def config_devices(request: Request) -> HTMLResponse:
        return device_page(request, web.context(request))

    @app.post("/config/device")
    async def add_device(request: Request) -> Response:
        ctx = web.context(request, "operator")
        form = await web.form(request, ctx)
        values, errors = device_values(form, new=True)
        if errors:
            return device_page(request, ctx, 422, errors, form)
        with web.engine.begin() as connection:
            connection.execute(insert(device).values(**values))
        return redirect("/config/device", "device")

    @app.post("/config/device/{device_id}")
    async def update_device(request: Request, device_id: int) -> Response:
        ctx = web.context(request, "operator")
        form = await web.form(request, ctx)
        values, errors = device_values(form, new=False)
        if errors:
            return redirect("/config/device", "invalid")
        with web.engine.begin() as connection:
            connection.execute(update(device).where(device.c.id == device_id).values(**values))
        return redirect("/config/device", "device")

    @app.post("/config/device/{device_id}/delete")
    async def delete_device(request: Request, device_id: int) -> Response:
        ctx = web.context(request, "operator")
        await web.form(request, ctx)
        try:
            with web.engine.begin() as connection:
                connection.execute(delete(device).where(device.c.id == device_id))
        except exc.IntegrityError:
            with web.engine.begin() as connection:
                connection.execute(
                    update(device).where(device.c.id == device_id).values(enabled=False)
                )
            return redirect("/config/device", "disabled")
        return redirect("/config/device", "deleted")

    @app.get("/config/{slug}")
    def config_tab(request: Request, slug: str) -> Response:
        ctx = web.context(request)
        tab = TABS_BY_SLUG.get(slug)
        if tab is None:
            return redirect("/config/mqtt")
        return web.render(
            request,
            "pages/config.html",
            ctx,
            tabs=TABS,
            tab=tab,
            active_tab=slug,
            values=web.settings(),
            errors={},
            saved=request.query_params.get("saved"),
        )

    @app.post("/config/{slug}")
    async def save_config(request: Request, slug: str) -> Response:
        ctx = web.context(request, "operator")
        tab = TABS_BY_SLUG.get(slug)
        if tab is None:
            return redirect("/config/mqtt")
        form = await web.form(request, ctx)
        values, errors = validate(tab, form)
        if errors:
            shown = {**web.settings(), **{s.key: form.get(s.name, "") for s in tab.fields}}
            return web.render(
                request,
                "pages/config.html",
                ctx,
                422,
                tabs=TABS,
                tab=tab,
                active_tab=slug,
                values=shown,
                errors=errors,
                saved=None,
            )
        with web.engine.begin() as connection:
            for key, value in values.items():
                save_setting(connection, key, value)
        return redirect(f"/config/{slug}", "config")


def device_values(form: dict[str, str], new: bool) -> tuple[dict[str, Any], dict[str, str]]:
    errors: dict[str, str] = {}
    values: dict[str, Any] = {"enabled": form.get("enabled") == "on"}
    if new:
        kind = form.get("kind", "")
        brand = form.get("brand", "")
        if kind not in DEVICE_KINDS:
            errors["kind"] = "Wajib diisi"
        elif brand not in DEVICE_KINDS[kind]:
            errors["brand"] = "Brand tidak didukung"
        values.update(kind=kind, brand=brand, enabled=True)
    interval = int_or_none(form.get("poll_interval_s"))
    if interval is None or not 1 <= interval <= 3600:
        errors["poll_interval_s"] = "Harus 1 sampai 3600"
    else:
        values["poll_interval_s"] = interval
    address_text = form.get("address", "").strip()
    address = int_or_none(address_text)
    if address_text and (address is None or not 1 <= address <= 247):
        errors["address"] = "Harus 1 sampai 247"
    values["address"] = address
    port = form.get("port", "").strip()
    if len(port) > 64:
        errors["port"] = "Maksimal 64 karakter"
    values["port"] = port or None
    return values, errors
