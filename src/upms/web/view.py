from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

ALARM_LABELS = {
    "comm_lost": "Tidak merespons",
    "temp_high": "Suhu tinggi",
    "temp_low": "Suhu rendah",
    "hum_high": "Kelembapan tinggi",
    "hum_low": "Kelembapan rendah",
    "door_open": "Pintu terbuka",
    "batt_stolen": "Baterai dicuri",
    "dc_absent": "48 V hilang",
    "ac_fail": "AC fail",
    "rect_fail": "Rectifier fail",
    "rect_comlost": "Rectifier comlost",
    "overload_status": "Overload",
    "load_fuse": "Load fuse",
    "batt_fuse": "Battery fuse",
    "float_volt": "Float voltage",
    "load_volt": "Load voltage",
    "lvd1": "LVD1",
    "lvd2": "LVD2",
}
EVENT_LABELS = {
    "dc_absent": "48 V hilang",
    "dc_restored": "48 V kembali",
    "safe_state_enter": "Safe state masuk",
    "safe_state_leave": "Safe state keluar",
    "reboot": "Reboot",
    "modem_reset": "Reset modem",
    "remote_open": "Remote dibuka",
    "remote_close": "Remote ditutup",
    "remote_failed": "Remote gagal",
    "remote_rejected": "Perintah remote ditolak",
    "provision": "Provision",
    "parameter_sent": "Parameter dikirim ke DMT",
}
RECTIFIER_STATUS_LABELS = {
    "ac_fail": "AC input",
    "rect_fail": "Rectifier fail",
    "rect_comlost": "Rectifier comlost",
    "overload_status": "Overload",
    "load_fuse": "Load fuse",
    "batt_fuse": "Battery fuse",
    "float_volt": "Float voltage",
    "load_volt": "Load voltage",
    "lvd1": "LVD1",
    "lvd2": "LVD2",
    "batt_chg_status": "Battery charge",
}
METRICS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "sensor": (("temp_c", "Suhu", "°C"), ("hum_pct", "Kelembapan", "%")),
    "bms": (
        ("volt", "Tegangan pack", "V"),
        ("curr", "Arus pack", "A"),
        ("soc", "SOC", "%"),
        ("soh", "SOH", "%"),
        ("amb_temp", "Suhu ambient", "°C"),
        ("mos_temp", "Suhu MOS", "°C"),
    ),
    "rectifier": (
        ("bus_volt", "Tegangan DC", "V"),
        ("load_curr", "Arus beban", "A"),
        ("rect_curr", "Arus rectifier", "A"),
        ("batt_curr", "Arus baterai", "A"),
        ("ac_volt", "Tegangan AC", "V"),
        ("ac_curr", "Arus AC", "A"),
        ("dc_power", "Daya DC", "W"),
        ("ac_power", "Daya AC", "W"),
    ),
}
THRESHOLD_KEYS = {
    "temp_c": ("env.temp_min", "env.temp_max"),
    "hum_pct": ("env.hum_min", "env.hum_max"),
}


@dataclass(frozen=True)
class Status:
    tone: str
    text: str


OK = Status("ok", "Normal")
UNKNOWN = Status("none", "Tidak ada data")


def level_status(level: str) -> Status:
    return Status("warn", "Warning") if level == "minor" else Status("alarm", "Alarm")


def flag_status(active: bool | None, text_on: str, text_off: str = "Normal") -> Status:
    if active is None:
        return UNKNOWN
    return Status("alarm", text_on) if active else Status("ok", text_off)


def number(value: Any, decimals: int = 1) -> str:
    if value is None or isinstance(value, bool) or not isinstance(value, int | float):
        return "-"
    return f"{value:.{decimals}f}"


class LocalTime:
    def __init__(self, offset_hours: int) -> None:
        self.offset = timedelta(hours=offset_hours)

    def to_local(self, value: datetime) -> datetime:
        return value + self.offset

    def to_utc(self, value: datetime) -> datetime:
        return value - self.offset

    def clock(self, value: datetime | None) -> str:
        return "-" if value is None else self.to_local(value).strftime("%H:%M:%S")

    def stamp(self, value: datetime | None) -> str:
        return "-" if value is None else self.to_local(value).strftime("%Y-%m-%d %H:%M:%S")

    def iso(self, value: datetime) -> str:
        return self.to_local(value).strftime("%Y-%m-%dT%H:%M:%S")


def downsample(points: list[tuple[datetime, float]], limit: int) -> list[tuple[datetime, float]]:
    if len(points) <= limit:
        return points
    bucket = len(points) / (limit // 2)
    result: list[tuple[datetime, float]] = []
    for index in range(limit // 2):
        chunk = points[int(index * bucket) : int((index + 1) * bucket)]
        if not chunk:
            continue
        low = min(chunk, key=lambda point: point[1])
        high = max(chunk, key=lambda point: point[1])
        result.extend(sorted({low, high}))
    return result


@dataclass(frozen=True)
class Chart:
    width: int
    height: int
    path: str
    low: float
    high: float
    thresholds: list[tuple[float, float, str]]
    alarm_points: list[tuple[float, float]]
    start_label: str
    end_label: str


def build_chart(
    points: list[tuple[datetime, float]],
    thresholds: list[tuple[float, str]],
    time: LocalTime,
    width: int = 800,
    height: int = 240,
) -> Chart | None:
    if len(points) < 2:
        return None
    sampled = downsample(points, 600)
    values = [value for _, value in sampled] + [value for value, _ in thresholds]
    low, high = min(values), max(values)
    if high == low:
        high, low = high + 1, low - 1
    start, end = sampled[0][0], sampled[-1][0]
    span = max((end - start).total_seconds(), 1.0)
    pad = 24

    def x(ts: datetime) -> float:
        return pad + (ts - start).total_seconds() / span * (width - 2 * pad)

    def y(value: float) -> float:
        return height - pad - (value - low) / (high - low) * (height - 2 * pad)

    path = " ".join(f"{x(ts):.1f},{y(value):.1f}" for ts, value in sampled)
    lows = [value for value, kind in thresholds if kind == "min"]
    highs = [value for value, kind in thresholds if kind == "max"]
    alarm_points = [
        (x(ts), y(value))
        for ts, value in sampled
        if any(value < limit for limit in lows) or any(value > limit for limit in highs)
    ]
    return Chart(
        width,
        height,
        path,
        low,
        high,
        [(y(value), value, label) for value, label in thresholds],
        alarm_points,
        time.stamp(start),
        time.stamp(end),
    )
