# ARCHITECTURE: UPMS Software Rewrite

Versi 0.1, 15 Desember 2026. Dokumen ini menjelaskan bentuk sistem; kebutuhan ada di PRD.md, urutan kerja di PLAN.md.

## 1. Gambaran

```
 Perangkat di site                 Orange Pi Zero 3 (Orange Pi OS server, root read-only)
 ─────────────────                 ───────────────────────────────────────────────────────
 BMS, sensor TH ──RS485──┐
 Rectifier ───────SNMP───┼──> upms-collector ──┐
 DI pintu/baterai/48V ─GPIO┘                    │
                                                ▼
 Modem HiLink ──HTTP/USB/relay──> upms-network  MariaDB (/data) <── upms-web <── teknisi (LAN)
                                                ▲      │
 48 V (DI4) ──────────────────> upms-power ─────┤      ▼
                                                │   upms-sender ──MQTT TLS──> NMS
 Server DMT ──MQTT──> upms-remote ──frpc──> server remote
 LED run/alarm <── upms-led

 Fondasi: systemd + watchdog, journald persisten, nftables, chrony + RTC DS3231
```

Semua service hanya berkomunikasi lewat MariaDB. Tidak ada file di `/dev/shm`, tidak ada socket antar service, tidak ada perintah shell antar program.

## 2. Tech stack

| Layer | Pilihan |
| --- | --- |
| OS | Orange Pi OS resmi berbasis Debian terbaru yang di-support untuk Orange Pi Zero 3, versi server |
| Filesystem | Root read-only (overlayroot); partisi data ext4 di `/data` |
| Process control | systemd service, `Restart=always`, watchdog per service dan hardware watchdog |
| Bahasa | Python 3 dari OS (minimal 3.11), virtualenv per release |
| Database | MariaDB (MySQL-compatible) dari repository OS, di-tuning hemat RAM |
| DB access | SQLAlchemy Core dengan driver PyMySQL; migrasi schema dengan Alembic |
| RS485 / Modbus | pyserial, pymodbus |
| SNMP | pysnmp |
| GPIO | libgpiod (Python binding `gpiod`) |
| MQTT | paho-mqtt dengan TLS |
| HTTP client | httpx (API modem, endpoint DMT) |
| Web | FastAPI, Uvicorn, Jinja2, JavaScript kecil sendiri untuk refresh fragment; asset lokal tanpa CDN |
| Password | bcrypt |
| Remote access | frpc (binary resmi frp) dengan token dan TLS |
| Waktu | RTC DS3231 di i2c-3, chrony |
| Log | journald persisten di `/data`, plus tabel `event_log` |
| Firewall | nftables |
| Testing | pytest, ruff, mypy |

Versi library dikunci di lockfile dan dipilih di tahap Setup setelah diuji di Orange Pi Zero 3.

## 3. Service

| Service | User | Tugas | Menulis ke |
| --- | --- | --- | --- |
| `upms-collector` | upms | Polling BMS, rectifier, sensor, DI; deteksi alarm | `reading`, `latest_reading`, `alarm`, `outbox` |
| `upms-sender` | upms | Kirim outbox ke NMS lewat MQTT TLS; tentukan status online | `outbox`, `link_status` |
| `upms-network` | root | Monitoring modem, reset bertahap, routing | `modem_status`, `event_log` |
| `upms-power` | root | Pantau DI4, safe state, reboot dari perintah | `event_log`, `command` |
| `upms-remote` | upms | Terima perintah DMT, jalankan frpc sesuai durasi | `command`, `event_log` |
| `upms-led` | upms | LED running dan alarm | tidak ada |
| `upms-web` | upms | Web lokal port 80 (`CAP_NET_BIND_SERVICE`) | `setting`, `device`, `user`, `command` |
| `upms-provision` | root, oneshot | Hostname, serial number, admin web dengan password awal, SSH host key | `setting`, `user` |

Hanya `upms-network`, `upms-power`, dan `upms-provision` berjalan sebagai root; ketiganya tidak membuka port dan hanya menerima perintah dari tabel `command`.

### 3.1 Tabel command

Web dan `upms-remote` tidak menjalankan aksi hardware sendiri. Mereka menulis baris ke `command` (contoh: `reboot`, `modem_reset`, `remote_open`), lalu service pemiliknya mengeksekusi dan mengisi status `done` atau `failed` beserta alasan. Dengan pola ini web tidak butuh sudo.

### 3.2 Siklus hidup service

- Setiap service mengirim heartbeat ke systemd (`WatchdogSec`); service yang berhenti mengirim heartbeat di-restart.
- Hardware watchdog SoC aktif lewat `RuntimeWatchdogSec` di systemd.
- Service membaca konfigurasi saat start dan saat ada perubahan di tabel `setting` (dicek berkala, tanpa restart).
- Tidak ada restart berkala terjadwal.

## 4. Data model

Semua timestamp UTC, kolom `ts DATETIME(3)`.

| Tabel | Kolom utama | Catatan |
| --- | --- | --- |
| `device` | id, kind, brand, address, port, enabled, poll_interval_s, options JSON | kind: bms, rectifier, sensor, di |
| `reading` | id, ts, device_id, data JSON | Retention diatur `setting.retention_days` |
| `latest_reading` | device_id PK, ts, data JSON | Untuk dashboard dan payload |
| `alarm` | id, device_id, code, level, started_at, ended_at | Alarm aktif: `ended_at IS NULL` |
| `outbox` | id, created_at, topic, payload, attempts, sent_at | Dikirim urut `id`; dihapus setelah retention |
| `link_status` | id PK=1, online, last_success_at, last_error | Diisi `upms-sender` |
| `modem_status` | id PK=1, ts, operator, signal_dbm, data_used_bytes, state | Diisi `upms-network` |
| `power_status` | id PK=1, ts, dc_absent, state | Diisi `upms-power` (DI4 dan state normal/safe) |
| `event_log` | id, ts, service, event, detail JSON | reboot, safe_state, modem_reset, remote_open, dan lain-lain |
| `command` | id, created_at, kind, args JSON, created_by, status, finished_at, result | Antrian aksi |
| `setting` | key PK, value JSON, updated_at | Config yang bisa diubah dari web |
| `user` | id, username, password_hash, role, enabled | Role: admin, operator, viewer |

Data dan payload MQTT dipisah: `reading` menyimpan nilai mentah per device, `outbox` menyimpan payload final yang sudah sesuai format NMS.

## 5. Filesystem dan konfigurasi

```
/opt/upms/releases/<versi>/     source dan virtualenv per release (read-only)
/opt/upms/current -> releases/<versi>
/data/mysql/                    datadir MariaDB
/data/journal/                  journald persisten (bind ke /var/log/journal)
/data/etc/upms.toml             konfigurasi perangkat: hardware, alamat server
/data/etc/secrets.toml          credential MQTT, frp token, DB password (mode 600, owner upms)
/run/upms/                      file runtime, contoh config frpc yang dibuat upms-remote
```

- Konfigurasi statis (pin GPIO, path serial, alamat server) di `upms.toml`.
- Konfigurasi yang diubah teknisi lewat web di tabel `setting`.
- Credential tidak pernah muncul di argumen proses atau di log.

## 6. Power dan penyimpanan

- Root read-only; MariaDB, journal, dan config di `/data`.
- MariaDB: `innodb_buffer_pool_size` kecil, `performance_schema=OFF`, `innodb_flush_log_at_trx_commit=1`; satu user DB per service dengan hak minimum.
- Insert dibuat per batch per siklus polling.
- Safe state oleh `upms-power` saat DI4 menunjukkan 48 V hilang lebih dari batas waktu:
  1. catat `event_log` dan tunggu sampai tersimpan;
  2. stop service penulis dan MariaDB;
  3. `sync`, remount `/data` read-only;
  4. saat 48 V kembali: remount read-write, start MariaDB dan service.
- Kalau baterai habis saat safe state, power loss terjadi tanpa ada tulisan ke microSD; saat 48 V kembali Orange Pi boot sendiri.
- ATmega: perintah `<rst>` tidak dikirim. Polling RS485 rutin oleh `upms-collector` menjaga jalur TX tetap aktif, untuk berjaga terhadap dugaan reset otomatis ATmega saat jalur sepi.

## 7. Modem dan network

Urutan pemulihan di `upms-network`, setiap langkah dengan batas jumlah dan jeda:

1. Reboot modem lewat HiLink API.
2. USB reset (sysfs unbind/bind).
3. Power cycle modem lewat relay PC11.

Status online diambil dari `link_status` yang diisi `upms-sender`. Kegagalan kirim memicu pemulihan; ping hanya dipakai sebagai data diagnostik.

## 8. Remote access

- `upms-remote` subscribe ke topik perintah DMT, memvalidasi perintah, lalu menulis `command`.
- Untuk `remote_open`, `upms-remote` membuat config frpc di `/run/upms/` (token dan TLS dari `secrets.toml`), menjalankan frpc sebagai child process, dan menghentikannya saat durasi habis.
- Port remote dihitung dari serial number dengan aturan yang sama seperti software lama.

## 9. Web

- Server-rendered dengan Jinja2; update realtime lewat polling endpoint fragment dengan JavaScript kecil sendiri (`static/js/app.js`), tanpa HTMX.
- Tidak ada teks penjelasan di UI: hanya label, nilai, satuan, status, dan tombol action.
- Semua input divalidasi dengan model Pydantic; tidak ada perintah shell dari web.
- Session cookie `HttpOnly` dan `SameSite=Strict`, proteksi CSRF untuk form.
- Endpoint `/health` untuk status service dan database.

## 10. Security

- SSH: root login dan password login diizinkan (keputusan pengguna 15 Des 2026); `MaxAuthTries 3` dan rate limit nftables. Password root di image tidak boleh default pabrik.
- Password web bcrypt; admin dibuat `upms-provision` dengan password awal dari `upms.toml` dan wajib diganti saat login pertama.
- nftables: hanya port yang dipakai (80 dan 22 dari LAN; keluar ke NMS, DMT, frp server, NTP).
- Tidak ada sudo untuk user aplikasi.
- Service dikunci dengan opsi systemd seperti `ProtectSystem`, `NoNewPrivileges`, dan `PrivateTmp` sesuai kebutuhan masing-masing.

## 11. Struktur repository

```
upms-rewrite/
  pyproject.toml
  src/upms/
    config.py
    db/            schema, session, repository per tabel
    hw/            gpio, serial, relay, modem client
    drivers/
      bms/ztt.py
      rectifier/huawei.py
      sensor/th_modbus.py
      di.py
    services/      collector, sender, network, power, remote, led, provision
    payload/       pembentuk payload NMS
    web/           app, routes, templates, static
  migrations/      Alembic
  deploy/
    systemd/       unit file per service
    mariadb/       konfigurasi tuning
    nftables/
    image/         langkah membangun image dari Orange Pi OS server
  tools/
    record_bus.py  merekam RS485 dan SNMP dari software lama
    migrate_legacy.py
  tests/
    fixtures/      recording dari test bench
```

## 12. Aturan kode

- Clean code: nama fungsi, variabel, dan modul menjelaskan maksud, sehingga komentar hampir tidak dibutuhkan.
- Komentar hanya untuk fakta eksternal yang tidak terlihat dari kode, misalnya sumber peta register atau perilaku hardware tertentu. Tidak ada docstring yang mengulang nama fungsi.
- Fungsi kecil dengan satu tanggung jawab; driver tidak tahu soal database, service tidak tahu detail protokol.
- Type hints di semua fungsi; `mypy` dan `ruff` wajib lolos.
- Semua resource (port serial, koneksi DB, socket) dibuka dengan context manager.
- Semua I/O punya timeout; semua retry punya batas.
- Tidak ada `subprocess` dengan string dari input; perintah sistem yang memang perlu (contoh `sync`, remount) memakai argumen tetap.
- Error ditangani di batas service: dicatat ke journald dan, bila relevan, `event_log`; service tetap jalan atau di-restart systemd.

## 13. Testing

| Level | Isi | Tempat |
| --- | --- | --- |
| Unit | Parsing frame Modbus dan SNMP dari recording, pembentuk payload, logika alarm, logika reset modem | Laptop, pytest |
| Integrasi | Service dengan MariaDB lokal dan device simulasi | Laptop atau container |
| Test bench | Perangkat asli: BMS ZTT, rectifier Huawei, sensor, modem, 48 V | Starcom |
| Full testing | Berhari-hari, power loss berulang, 48 V hilang dan kembali, offline lama, kabel RS485 panjang | Starcom |

## 14. Release dan deploy

- Versi mengikuti tag git (`vMAJOR.MINOR.PATCH`).
- Artefak release: source, virtualenv, file `deploy/`, dan migrasi schema.
- Install ke `/opt/upms/releases/<versi>`, jalankan migrasi, pindahkan symlink `current`, restart service.
- Rollback: kembalikan symlink ke release sebelumnya dan restart service. Migrasi schema harus kompatibel mundur satu versi.
