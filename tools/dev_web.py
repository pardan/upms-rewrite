from __future__ import annotations

import argparse
import sys
from datetime import timedelta

import uvicorn
from sqlalchemy import Engine, delete, insert, text
from sqlalchemy.engine import make_url

from upms.db.engine import create_db_engine
from upms.db.migrate import upgrade
from upms.db.schema import (
    alarm,
    command,
    device,
    event_log,
    latest_reading,
    link_status,
    modem_status,
    outbox,
    power_status,
    reading,
    user,
    utcnow,
)
from upms.db.settings import save_setting
from upms.web.app import create_app
from upms.web.security import hash_password

ADMIN_URL = "mysql+pymysql://root:test-root@127.0.0.1:3307/mysql?charset=utf8mb4"
APP_URL = "mysql+pymysql://upms:test-upms@127.0.0.1:3307/upms_dev?charset=utf8mb4"
# Local demo accounts only (deploy/dev MariaDB container); never used on a device.
DEMO_USERS = (
    ("admin", "admin-pass", "admin"),
    ("operator", "operator-pass", "operator"),
    ("viewer", "viewer-pass", "viewer"),
)


def create_database(admin_url: str, app_url: str) -> None:
    url = make_url(app_url)
    admin = create_db_engine(admin_url)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE DATABASE IF NOT EXISTS `{url.database}`"))
        connection.execute(text(f"GRANT ALL ON `{url.database}`.* TO '{url.username}'@'%'"))
    admin.dispose()


def seed(engine: Engine) -> None:
    now = utcnow()
    with engine.begin() as c:
        for t in (
            command,
            event_log,
            outbox,
            alarm,
            latest_reading,
            reading,
            device,
            user,
            link_status,
            modem_status,
            power_status,
        ):
            c.execute(delete(t))
        for name, password, role in DEMO_USERS:
            c.execute(
                insert(user).values(
                    username=name, password_hash=hash_password(password), role=role, enabled=True
                )
            )
        for k, v in {
            "site.name": "CIMAHI-001",
            "site.id": "CMH-001",
            "site.serial_number": "UPMS6M3B3DBBU19765",
            "nms.host_id": "PST-TEST001",
            "nms.topic": "zabbix/hariff",
        }.items():
            save_setting(c, k, v)
        ids: dict[tuple[str, int | None], int] = {}
        for kind, brand, addr, port in [
            ("rectifier", "HUAWEI", None, "192.168.0.10"),
            ("bms", "ZTT", 1, "/dev/ttyS5"),
            ("bms", "ZTT", 2, "/dev/ttyS5"),
            ("sensor", "TH", 30, "/dev/ttyS5"),
            ("di", "GPIO", None, None),
        ]:
            key = c.execute(
                insert(device).values(
                    kind=kind, brand=brand, address=addr, port=port, poll_interval_s=10
                )
            ).inserted_primary_key
            assert key is not None
            ids[(kind, addr)] = key[0]
        rect = {
            "bus_volt": 53.42,
            "rect_curr": 12.5,
            "batt_curr": -1.3,
            "load_curr": 13.7,
            "load_consumption": 12345.0,
            "ac_volt": 230.1,
            "ac_curr": 3.2,
            "ac_power": 736.3,
            "dc_power": 735.0,
            "ac_phases": [[230.1, 3.2]],
            "status": {
                "ac_fail": 0,
                "rect_fail": 0,
                "rect_comlost": 0,
                "overload_status": 0,
                "load_fuse": 0,
                "batt_fuse": 0,
                "float_volt": 0,
                "load_volt": 0,
                "lvd1": 0,
                "lvd2": 0,
                "batt_chg_status": 0,
            },
            "modules": [
                {"slot": 1, "sn": "2102310ABC", "status": 0},
                {"slot": 2, "sn": "2102310XYZ", "status": 3},
            ],
        }
        pack = {
            "sn": "ZTT1234567890AB",
            "volt": 53.21,
            "curr": -1.5,
            "soc": 90.0,
            "soh": 99.0,
            "rem_capacity_mah": 90500.0,
            "capacity_mah": 100000.0,
            "amb_temp": 27.1,
            "mos_temp": 28.5,
            "cell_volts": ",".join(f"{3.55 + i / 1000:.3f}" for i in range(15)),
            "cell_temps": "25.0,25.1,25.2,25.3",
            "protocol": "v1",
        }
        c.execute(
            insert(latest_reading).values(device_id=ids[("rectifier", None)], ts=now, data=rect)
        )
        c.execute(insert(latest_reading).values(device_id=ids[("bms", 1)], ts=now, data=pack))
        c.execute(
            insert(latest_reading).values(
                device_id=ids[("bms", 2)], ts=now - timedelta(minutes=10), data=pack
            )
        )
        c.execute(
            insert(latest_reading).values(
                device_id=ids[("sensor", 30)], ts=now, data={"temp_c": 51.2, "hum_pct": 61.0}
            )
        )
        c.execute(
            insert(latest_reading).values(
                device_id=ids[("di", None)],
                ts=now,
                data={
                    "door": 1,
                    "door_alarm": 1,
                    "batt_stolen": 0,
                    "batt_stolen_alarm": 0,
                    "v48": 0,
                },
            )
        )
        c.execute(
            insert(reading),
            [
                {
                    "device_id": ids[("sensor", 30)],
                    "ts": now - timedelta(minutes=5 * m),
                    "data": {"temp_c": 40 + (m % 13), "hum_pct": 55 + m % 7},
                }
                for m in range(200)
            ],
        )
        c.execute(
            insert(alarm),
            [
                {
                    "device_id": ids[("sensor", 30)],
                    "code": "temp_high",
                    "level": "major",
                    "started_at": now,
                },
                {
                    "device_id": ids[("di", None)],
                    "code": "door_open",
                    "level": "major",
                    "started_at": now - timedelta(minutes=3),
                },
                {
                    "device_id": ids[("bms", 2)],
                    "code": "comm_lost",
                    "level": "major",
                    "started_at": now - timedelta(minutes=8),
                },
            ],
        )
        c.execute(insert(link_status).values(id=1, online=True, last_success_at=now))
        c.execute(
            insert(modem_status).values(
                id=1,
                ts=now,
                operator="TSEL",
                signal_dbm=-71,
                data_used_bytes=2000,
                state="LTE (4G)",
            )
        )
        c.execute(insert(power_status).values(id=1, ts=now, dc_absent=False, state="normal"))
        c.execute(
            insert(event_log),
            [
                {
                    "ts": now - timedelta(hours=1),
                    "service": "upms-network",
                    "event": "modem_reset",
                    "detail": {"step": "api_reboot", "ok": True},
                },
                {
                    "ts": now - timedelta(minutes=5),
                    "service": "upms-remote",
                    "event": "remote_open",
                    "detail": {"duration_min": 30, "by": "dmt"},
                },
            ],
        )


def main(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(prog="dev_web")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--admin-url", default=ADMIN_URL)
    parser.add_argument("--url", default=APP_URL)
    args = parser.parse_args(argv)
    create_database(args.admin_url, args.url)
    engine = create_db_engine(args.url)
    upgrade(engine)
    seed(engine)
    print(f"UPMS web dev: http://127.0.0.1:{args.port}")
    uvicorn.run(create_app(engine, b"dev-only-secret"), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main(sys.argv[1:])
