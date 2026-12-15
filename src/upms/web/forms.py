from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

TOPIC_PATTERN = re.compile(r"^[A-Za-z0-9_./-]+$")


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    kind: str = "str"
    minimum: float | None = None
    maximum: float | None = None
    max_length: int = 100
    required: bool = True
    pattern: re.Pattern[str] | None = None
    unit: str = ""
    mono: bool = False

    @property
    def name(self) -> str:
        return self.key.replace(".", "__")

    def range_text(self) -> str:
        low = _plain(self.minimum)
        high = _plain(self.maximum)
        return f"Harus {low} sampai {high}"


def _plain(value: float | None) -> str:
    if value is None:
        return ""
    return str(int(value)) if float(value).is_integer() else str(value)


@dataclass(frozen=True)
class Tab:
    slug: str
    title: str
    fields: tuple[FieldSpec, ...]


TABS = (
    Tab(
        "mqtt",
        "MQTT",
        (
            FieldSpec("nms.host_id", "Host ID", max_length=50, mono=True),
            FieldSpec("nms.topic", "Topic data", pattern=TOPIC_PATTERN, mono=True),
            FieldSpec("nms.interval_min", "Interval kirim", "int", 1, 60, unit="menit"),
        ),
    ),
    Tab(
        "network",
        "Network",
        (
            FieldSpec(
                "network.offline_after_s", "Offline sebelum reset", "int", 60, 86400, unit="s"
            ),
            FieldSpec("network.step_wait_s", "Jeda antar tahap reset", "int", 30, 7200, unit="s"),
            FieldSpec("network.ladder_retry_s", "Ulang reset setelah", "int", 300, 86400, unit="s"),
            FieldSpec("network.max_resets_per_day", "Maksimal reset per 24 jam", "int", 1, 100),
        ),
    ),
    Tab(
        "site",
        "Site",
        (
            FieldSpec("site.id", "Site ID", max_length=50, mono=True),
            FieldSpec("site.name", "Nama site", max_length=100),
            FieldSpec("site.address", "Alamat", max_length=255, required=False),
            FieldSpec("site.phone", "Nomor telepon", max_length=50, required=False, mono=True),
            FieldSpec("site.latitude", "Latitude", "float", -90, 90, required=False),
            FieldSpec("site.longitude", "Longitude", "float", -180, 180, required=False),
            FieldSpec("site.utc_offset_h", "Zona waktu", "int", -12, 14, unit="jam dari UTC"),
        ),
    ),
    Tab(
        "threshold",
        "Threshold",
        (
            FieldSpec("env.temp_min", "Suhu minimum", "float", -20, 80, unit="°C"),
            FieldSpec("env.temp_max", "Suhu maksimum", "float", -20, 80, unit="°C"),
            FieldSpec("env.hum_min", "Kelembapan minimum", "float", 0, 100, unit="%"),
            FieldSpec("env.hum_max", "Kelembapan maksimum", "float", 0, 100, unit="%"),
            FieldSpec("retention_days", "Simpan data", "int", 1, 365, unit="hari"),
            FieldSpec("power.safe_state_enabled", "Safe state saat 48 V hilang", "bool"),
            FieldSpec("power.safe_after_s", "Masuk safe state setelah", "int", 10, 86400, unit="s"),
            FieldSpec(
                "power.resume_after_s", "Keluar safe state setelah", "int", 5, 3600, unit="s"
            ),
        ),
    ),
)
TABS_BY_SLUG = {tab.slug: tab for tab in TABS}
DEFAULTS: dict[str, Any] = {
    "nms.interval_min": 2,
    "network.offline_after_s": 600,
    "network.step_wait_s": 300,
    "network.ladder_retry_s": 7800,
    "network.max_resets_per_day": 36,
    "site.utc_offset_h": 7,
    "env.temp_min": 20.0,
    "env.temp_max": 50.0,
    "env.hum_min": 40.0,
    "env.hum_max": 90.0,
    "retention_days": 30,
    "power.safe_state_enabled": True,
    "power.safe_after_s": 300,
    "power.resume_after_s": 30,
}
PAIRED_LIMITS = (("env.temp_min", "env.temp_max"), ("env.hum_min", "env.hum_max"))


def validate(tab: Tab, form: Mapping[str, str]) -> tuple[dict[str, Any], dict[str, str]]:
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for spec in tab.fields:
        raw = form.get(spec.name, "").strip()
        if spec.kind == "bool":
            values[spec.key] = raw == "on"
            continue
        if not raw:
            if spec.required:
                errors[spec.key] = "Wajib diisi"
            else:
                values[spec.key] = None
            continue
        value, error = _parse(spec, raw)
        if error:
            errors[spec.key] = error
        else:
            values[spec.key] = value
    for low, high in PAIRED_LIMITS:
        if low in values and high in values and values[low] >= values[high]:
            errors[high] = "Harus lebih besar dari minimum"
    return values, errors


def _parse(spec: FieldSpec, raw: str) -> tuple[Any, str | None]:
    if spec.kind == "str":
        if len(raw) > spec.max_length:
            return None, f"Maksimal {spec.max_length} karakter"
        if spec.pattern and not spec.pattern.match(raw):
            return None, "Hanya huruf, angka, dan . _ / -"
        return raw, None
    try:
        number: float = int(raw) if spec.kind == "int" else float(raw.replace(",", "."))
    except ValueError:
        return None, "Harus angka bulat" if spec.kind == "int" else "Harus angka"
    out_of_range = (
        spec.minimum is not None
        and spec.maximum is not None
        and not (spec.minimum <= number <= spec.maximum)
    )
    if out_of_range:
        return None, spec.range_text()
    return number, None
