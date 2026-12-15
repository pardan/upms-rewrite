# Development di laptop

Butuh Docker Desktop dan uv.

## Menjalankan web dengan data contoh

```
docker compose -f deploy/dev/compose.yaml up -d
uv sync
uv run python -m tools.dev_web
```

Buka http://127.0.0.1:8000. Database `upms_dev` di container dibuat ulang isinya setiap kali perintah ini dijalankan.

| Username | Password | Role |
| --- | --- | --- |
| `admin` | `admin-pass` | admin |
| `operator` | `operator-pass` | operator |
| `viewer` | `viewer-pass` | viewer |

Akun ini hanya ada di database dev lokal. Di perangkat, akun `admin` dibuat `upms-provision` dengan password awal dari `upms.toml` dan wajib diganti saat login pertama.

## Menjalankan test

```
uv run ruff check . && uv run mypy && uv run pytest
```

Test database, MQTT, dan migrasi legacy berjalan kalau variabel ini diisi:

| Variabel | Nilai untuk `deploy/dev/compose.yaml` |
| --- | --- |
| `UPMS_TEST_DATABASE_URL` | `mysql+pymysql://upms:test-upms@127.0.0.1:3307/upms_test?charset=utf8mb4` |
| `UPMS_TEST_ADMIN_URL` | `mysql+pymysql://root:test-root@127.0.0.1:3307/upms_test?charset=utf8mb4` |
| `UPMS_TEST_MQTT` | `127.0.0.1:1884` |
| `UPMS_TEST_LEGACY_URL` | `mysql+pymysql://upms:test-upms@127.0.0.1:3307/upms_legacy?charset=utf8mb4` (dump lama dimuat manual) |
