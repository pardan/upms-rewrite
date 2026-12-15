from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import Engine

from upms.db.schema import utcnow
from upms.web import queries, view
from upms.web.core import Web, int_or_none


def register(app: FastAPI, web: Web) -> None:
    @app.get("/")
    def dashboard(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        return web.render(
            request,
            "pages/dashboard.html",
            ctx,
            data=dashboard_data(web),
            saved=request.query_params.get("saved"),
        )

    @app.get("/fragments/dashboard")
    def dashboard_fragment(request: Request) -> HTMLResponse:
        web.context(request)
        return web.fragment(request, "partials/dashboard_body.html", data=dashboard_data(web))

    for slug, kind in (("bms", "bms"), ("rectifier", "rectifier"), ("sensors", None)):
        register_device_page(app, web, slug, kind)

    @app.get("/alarms")
    def alarms_page(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        time = web.local_time()
        since, until = date_range(request, time, default_days=7)
        device_id = int_or_none(request.query_params.get("device"))
        with web.engine.connect() as connection:
            active = queries.alarms(connection, active_only=True)
            history = queries.alarms(connection, False, since, until, device_id)
            all_devices = queries.devices(connection, web.now())
        return web.render(
            request,
            "pages/alarms.html",
            ctx,
            active=active,
            history=history,
            devices=all_devices,
            device_id=device_id,
            since=time.to_local(since).date().isoformat(),
            until=time.to_local(until - timedelta(days=1)).date().isoformat(),
        )

    @app.get("/datalog")
    def datalog(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        data = datalog_data(request, web.engine, web.now(), web.settings())
        return web.render(request, "pages/datalog.html", ctx, **data)

    @app.get("/datalog.csv")
    def datalog_csv(request: Request) -> Response:
        web.context(request)
        data = datalog_data(request, web.engine, web.now(), web.settings())
        return csv_response(data)

    @app.get("/events")
    def events_page(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        selected = request.query_params.get("event") or None
        with web.engine.connect() as connection:
            names = queries.event_names(connection)
            rows = queries.events(connection, selected if selected in names else None)
        return web.render(
            request,
            "pages/events.html",
            ctx,
            rows=rows,
            names=names,
            selected=selected,
            labels=view.EVENT_LABELS,
        )


def register_device_page(app: FastAPI, web: Web, slug: str, kind: str | None) -> None:
    def load() -> dict[str, Any]:
        with web.engine.connect() as connection:
            rows = queries.devices(connection, web.now(), kind)
            if kind is None:
                rows = [row for row in rows if row.kind in ("sensor", "di")]
            summary = queries.dashboard(connection, web.now())
        return {"devices": rows, "dc_absent": summary.dc_absent, "power_state": summary.power_state}

    def page(request: Request) -> HTMLResponse:
        ctx = web.context(request)
        return web.render(request, f"pages/{slug}.html", ctx, **load())

    def body(request: Request) -> HTMLResponse:
        web.context(request)
        return web.fragment(request, f"partials/{slug}_body.html", **load())

    app.add_api_route(f"/{slug}", page, methods=["GET"])
    app.add_api_route(f"/fragments/{slug}", body, methods=["GET"])


def csv_response(data: dict[str, Any]) -> Response:
    selected = data["selected"]
    if selected is None:
        return Response("", media_type="text/csv")
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    metrics = view.METRICS.get(selected.kind, ())
    writer.writerow(["time", *[f"{label} ({unit})" for _, label, unit in metrics]])
    time: view.LocalTime = data["time_helper"]
    for ts, values in data["rows"]:
        writer.writerow([time.stamp(ts), *[values.get(key, "") for key, _, _ in metrics]])
    filename = f"upms-{selected.kind}-{selected.id}.csv"
    return Response(
        buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def dashboard_data(web: Web) -> queries.Dashboard:
    return _dashboard(web.engine, web.now())


def _dashboard(engine: Engine, now: datetime) -> queries.Dashboard:
    with engine.connect() as connection:
        data = queries.dashboard(connection, now)
    by_kind: dict[str, list[queries.DeviceView]] = {}
    for item in data.devices:
        by_kind.setdefault(item.kind, []).append(item)
    rectifier = next(iter(by_kind.get("rectifier", [])), None)
    sensor = next(iter(by_kind.get("sensor", [])), None)
    packs = [pack for pack in by_kind.get("bms", []) if pack.responding]
    soc_values = [float(p.data["soc"]) for p in packs if isinstance(p.data.get("soc"), int | float)]
    data.readouts = {
        "rectifier": rectifier,
        "sensor": sensor,
        "di": next(iter(by_kind.get("di", [])), None),
        "soc": sum(soc_values) / len(soc_values) if soc_values else None,
        "packs": packs,
    }
    return data


def date_range(
    request: Request, time: view.LocalTime, default_days: int
) -> tuple[datetime, datetime]:
    today = time.to_local(utcnow()).date()
    since_day = _date(request.query_params.get("from")) or today - timedelta(days=default_days - 1)
    until_day = _date(request.query_params.get("to")) or today
    since = time.to_utc(datetime.combine(since_day, datetime.min.time()))
    until = time.to_utc(datetime.combine(until_day + timedelta(days=1), datetime.min.time()))
    return since, until


def _date(value: str | None) -> Any:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


def datalog_data(
    request: Request, engine: Engine, now: datetime, current: dict[str, Any]
) -> dict[str, Any]:
    time = view.LocalTime(int(current.get("site.utc_offset_h", 7)))
    since, until = date_range(request, time, default_days=1)
    with engine.connect() as connection:
        candidates = [d for d in queries.devices(connection, now) if d.kind in view.METRICS]
        device_id = int_or_none(request.query_params.get("device")) or (
            candidates[0].id if candidates else None
        )
        selected = next((d for d in candidates if d.id == device_id), None)
        rows = queries.history(connection, selected.id, since, until) if selected else []
    metrics = view.METRICS.get(selected.kind, ()) if selected else ()
    metric_key = request.query_params.get("metric") or (metrics[0][0] if metrics else "")
    metric = next((m for m in metrics if m[0] == metric_key), metrics[0] if metrics else None)
    chart = None
    if metric:
        points = [
            (ts, float(values[metric[0]]))
            for ts, values in rows
            if isinstance(values.get(metric[0]), int | float)
        ]
        thresholds = [
            (float(current[key]), kind)
            for key, kind in zip(
                view.THRESHOLD_KEYS.get(metric[0], ()), ("min", "max"), strict=False
            )
            if key in current
        ]
        chart = view.build_chart(points, thresholds, time)
    return {
        "devices": candidates,
        "selected": selected,
        "metrics": metrics,
        "metric": metric,
        "rows": rows,
        "chart": chart,
        "since": time.to_local(since).date().isoformat(),
        "until": time.to_local(until - timedelta(days=1)).date().isoformat(),
        "time_helper": time,
    }
