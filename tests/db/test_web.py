import re
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, insert, select, update

from upms.db.schema import (
    alarm,
    command,
    device,
    event_log,
    latest_reading,
    outbox,
    reading,
    setting,
    user,
)
from upms.db.settings import load_settings, save_setting
from upms.web.app import create_app
from upms.web.security import hash_password
from upms.web.system import SystemInfo

NOW = datetime(2026, 12, 15, 8, 0)


class FakeSystem(SystemInfo):
    def services(self) -> list[tuple[str, str]]:
        return [("Collector", "active"), ("Sender", "failed")]

    def version(self) -> str:
        return "v0.1.0"


@pytest.fixture
def web(engine: Engine) -> Iterator[TestClient]:
    with engine.begin() as connection:
        for table in (
            command,
            event_log,
            outbox,
            alarm,
            latest_reading,
            reading,
            device,
            user,
            setting,
        ):
            connection.execute(delete(table))
        for name, role in (("admin", "admin"), ("operator", "operator"), ("viewer", "viewer")):
            connection.execute(
                insert(user).values(
                    username=name,
                    password_hash=hash_password(f"{name}-pass"),
                    role=role,
                    enabled=True,
                )
            )
        save_setting(connection, "site.name", "CIMAHI-001")
        save_setting(connection, "site.serial_number", "UPMS6M3B3DBBU19765")
        sensor_id = connection.execute(
            insert(device).values(kind="sensor", brand="TH", address=30, poll_interval_s=10)
        ).inserted_primary_key
        assert sensor_id is not None
        connection.execute(
            insert(latest_reading).values(
                device_id=sensor_id[0],
                ts=NOW - timedelta(seconds=5),
                data={"temp_c": 27.5, "hum_pct": 61.0},
            )
        )
        connection.execute(
            insert(reading),
            [
                {
                    "device_id": sensor_id[0],
                    "ts": NOW - timedelta(minutes=m),
                    "data": {"temp_c": 20 + m, "hum_pct": 60},
                }
                for m in range(30)
            ],
        )
        connection.execute(
            insert(alarm).values(
                device_id=sensor_id[0], code="temp_high", level="major", started_at=NOW
            )
        )
    app = create_app(engine, b"test-secret", now=lambda: NOW, system=FakeSystem())
    with TestClient(app) as client:
        yield client


def login(client: TestClient, name: str) -> str:
    response = client.post(
        "/login", data={"username": name, "password": f"{name}-pass"}, follow_redirects=False
    )
    assert response.status_code == 303
    page = client.get("/system")
    match = re.search(r'name="csrf" value="([0-9a-f]+)"', page.text)
    assert match
    return match.group(1)


def test_pages_require_login(web: TestClient) -> None:
    response = web.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert web.get("/fragments/dashboard", headers={"X-Fragment": "1"}).status_code == 401


def test_wrong_password_and_lockout(web: TestClient) -> None:
    for _ in range(5):
        assert web.post("/login", data={"username": "admin", "password": "x"}).status_code == 401
    response = web.post("/login", data={"username": "admin", "password": "admin-pass"})
    assert response.status_code == 429


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/bms",
        "/rectifier",
        "/sensors",
        "/alarms",
        "/datalog",
        "/events",
        "/config/mqtt",
        "/config/network",
        "/config/site",
        "/config/threshold",
        "/config/device",
        "/system",
        "/fragments/dashboard",
        "/fragments/sensors",
    ],
)
def test_every_page_renders(web: TestClient, path: str) -> None:
    login(web, "viewer")

    response = web.get(path)

    assert response.status_code == 200
    assert "—" not in response.text


def test_dashboard_shows_data(web: TestClient) -> None:
    login(web, "viewer")

    page = web.get("/").text

    assert "CIMAHI-001" in page
    assert "27.5" in page
    assert "Suhu tinggi" in page
    assert "1 alarm aktif" in page


def test_viewer_cannot_change_or_see_users(web: TestClient) -> None:
    csrf = login(web, "viewer")

    assert web.get("/users").status_code == 403
    assert web.post("/config/mqtt", data={"csrf": csrf}).status_code == 403
    assert web.post("/system/reboot", data={"csrf": csrf}).status_code == 403


def test_csrf_is_required(web: TestClient, engine: Engine) -> None:
    login(web, "operator")

    assert web.post("/system/reboot", data={"csrf": "wrong"}).status_code == 403
    with engine.connect() as connection:
        assert connection.execute(select(command)).first() is None


def test_config_save_and_validation(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "operator")

    bad = web.post(
        "/config/mqtt",
        data={
            "csrf": csrf,
            "nms__host_id": "",
            "nms__topic": "bad topic",
            "nms__interval_min": "99",
        },
    )
    assert bad.status_code == 422
    assert "Wajib diisi" in bad.text
    assert "Harus 1 sampai 60" in bad.text

    good = web.post(
        "/config/mqtt",
        data={
            "csrf": csrf,
            "nms__host_id": "PST-1",
            "nms__topic": "zabbix/x",
            "nms__interval_min": "5",
        },
        follow_redirects=False,
    )
    assert good.status_code == 303
    with engine.connect() as connection:
        settings = load_settings(connection)
    assert (settings["nms.host_id"], settings["nms.topic"], settings["nms.interval_min"]) == (
        "PST-1",
        "zabbix/x",
        5,
    )


def test_threshold_min_below_max(web: TestClient) -> None:
    csrf = login(web, "operator")
    data = {
        "csrf": csrf,
        "env__temp_min": "60",
        "env__temp_max": "50",
        "env__hum_min": "40",
        "env__hum_max": "90",
        "retention_days": "30",
        "power__safe_after_s": "300",
        "power__resume_after_s": "30",
    }

    response = web.post("/config/threshold", data=data)

    assert response.status_code == 422
    assert "Harus lebih besar dari minimum" in response.text


def test_device_add_update_delete(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "operator")

    added = web.post(
        "/config/device",
        data={
            "csrf": csrf,
            "kind": "bms",
            "brand": "ZTT",
            "address": "2",
            "port": "/dev/ttyS5",
            "poll_interval_s": "4",
        },
        follow_redirects=False,
    )
    assert added.status_code == 303
    with engine.connect() as connection:
        bms_id = connection.execute(select(device.c.id).where(device.c.kind == "bms")).scalar_one()
    web.post(
        f"/config/device/{bms_id}",
        data={"csrf": csrf, "address": "3", "port": "/dev/ttyS5", "poll_interval_s": "8"},
    )
    with engine.connect() as connection:
        row = connection.execute(select(device).where(device.c.id == bms_id)).one()
    assert (row.address, row.poll_interval_s, row.enabled) == (3, 8, False)

    web.post(f"/config/device/{bms_id}/delete", data={"csrf": csrf})
    with engine.connect() as connection:
        assert connection.execute(select(device).where(device.c.id == bms_id)).first() is None

    rejected = web.post(
        "/config/device",
        data={"csrf": csrf, "kind": "bms", "brand": "SHOTO", "poll_interval_s": "0"},
    )
    assert rejected.status_code == 422
    assert "Brand tidak didukung" in rejected.text


def test_device_with_history_is_disabled_not_deleted(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "operator")
    with engine.connect() as connection:
        sensor_id = connection.execute(select(device.c.id)).scalar_one()

    response = web.post(
        f"/config/device/{sensor_id}/delete", data={"csrf": csrf}, follow_redirects=False
    )

    assert response.headers["location"].endswith("saved=disabled")
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(device.c.enabled).where(device.c.id == sensor_id)
            ).scalar_one()
            is False
        )


def test_users_admin_flow(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "admin")

    short = web.post(
        "/users", data={"csrf": csrf, "username": "tech", "password": "short", "role": "operator"}
    )
    assert short.status_code == 422
    assert "Minimal 8 karakter" in short.text
    web.post(
        "/users",
        data={"csrf": csrf, "username": "tech", "password": "long-enough", "role": "operator"},
    )
    with engine.connect() as connection:
        tech = connection.execute(select(user).where(user.c.username == "tech")).one()
        admin_id = connection.execute(
            select(user.c.id).where(user.c.username == "admin")
        ).scalar_one()
    assert tech.role == "operator"

    response = web.post(
        f"/users/{admin_id}",
        data={"csrf": csrf, "role": "viewer", "enabled": "on"},
        follow_redirects=False,
    )
    assert response.headers["location"].endswith("saved=self")


def test_system_commands(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "operator")

    web.post("/system/reboot", data={"csrf": csrf})
    web.post("/system/remote/open", data={"csrf": csrf})

    with engine.connect() as connection:
        rows = connection.execute(
            select(command.c.kind, command.c.args, command.c.created_by)
        ).all()
    assert [(r.kind, r.created_by) for r in rows] == [
        ("reboot", "web:operator"),
        ("remote_open", "web:operator"),
    ]
    assert rows[1].args == {"duration_min": 30}


def test_datalog_csv(web: TestClient) -> None:
    login(web, "viewer")

    response = web.get("/datalog.csv?from=2026-12-15&to=2026-12-15")

    lines = response.text.strip().splitlines()
    assert response.headers["content-type"].startswith("text/csv")
    assert lines[0] == "time,Suhu (°C),Kelembapan (%)"
    assert len(lines) > 1


def test_logout(web: TestClient) -> None:
    csrf = login(web, "viewer")

    web.post("/logout", data={"csrf": csrf})

    assert web.get("/", follow_redirects=False).status_code == 303


def test_health(web: TestClient) -> None:
    assert web.get("/health").json() == {"database": "ok"}


def test_security_headers(web: TestClient) -> None:
    headers = web.get("/login").headers

    assert "script-src 'self'" in headers["content-security-policy"]
    assert headers["x-frame-options"] == "DENY"
    assert headers["x-content-type-options"] == "nosniff"


def test_login_page_has_no_alert_until_failure(web: TestClient) -> None:
    assert 'role="alert"' not in web.get("/login").text
    failed = web.post("/login", data={"username": "admin", "password": "wrong"}).text
    assert "Username atau password salah" in failed


def test_initial_password_must_be_changed(web: TestClient, engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(user).where(user.c.username == "viewer").values(must_change_password=True)
        )
    web.post("/login", data={"username": "viewer", "password": "viewer-pass"})

    first = web.get("/", follow_redirects=False)
    assert first.headers["location"] == "/password"
    page = web.get("/password").text
    assert "Password awal wajib diganti" in page
    csrf = re.search(r'name="csrf" value="([0-9a-f]+)"', page)
    assert csrf

    same = web.post(
        "/password",
        data={
            "csrf": csrf.group(1),
            "current": "viewer-pass",
            "new": "viewer-pass",
            "confirm": "viewer-pass",
        },
    )
    assert "Harus beda dari password sekarang" in same.text
    wrong = web.post(
        "/password",
        data={"csrf": csrf.group(1), "current": "nope", "new": "new-viewer-pass", "confirm": "x"},
    )
    assert "Password sekarang salah" in wrong.text
    assert "Tidak sama dengan password baru" in wrong.text

    done = web.post(
        "/password",
        data={
            "csrf": csrf.group(1),
            "current": "viewer-pass",
            "new": "new-viewer-pass",
            "confirm": "new-viewer-pass",
        },
        follow_redirects=False,
    )
    assert done.headers["location"] == "/?saved=password"
    assert web.get("/").status_code == 200
    with engine.connect() as connection:
        assert (
            connection.execute(
                select(user.c.must_change_password).where(user.c.username == "viewer")
            ).scalar_one()
            is False
        )


def test_admin_created_user_must_change_password(web: TestClient, engine: Engine) -> None:
    csrf = login(web, "admin")

    web.post(
        "/users",
        data={"csrf": csrf, "username": "tech", "password": "long-enough", "role": "operator"},
    )

    with engine.connect() as connection:
        assert (
            connection.execute(
                select(user.c.must_change_password).where(user.c.username == "tech")
            ).scalar_one()
            is True
        )
