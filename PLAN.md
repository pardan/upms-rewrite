# PLAN: UPMS Software Rewrite

Versi 0.1, 15 Desember 2026. Urutan kerja dari PRD.md dan ARCHITECTURE.md. Tahap berikutnya dimulai setelah gerbang tahap sebelumnya lolos.

## Tahap 1: Setup

- [ ] Git repository untuk `upms-rewrite/`, branch `main` terlindungi, tag release
- [ ] Source lama masuk repository terpisah sebagai acuan: `home-work/upms`, `upms_network_v10C.c`, `upms_modem.c`, `upms_db.c`, `misc.c`, `upms_mqtt.c`, web, script, crontab
- [ ] Rakit test bench: Orange Pi Zero 3, PCB UPMS dengan ATmega, modul RS485, BMS ZTT, sensor TH, rectifier Huawei (atau akses SNMP ke unitnya), modem E3372, power supply 48 V
- [ ] Adaptor USB-TTL dan USB-RS485 untuk recording
- [ ] Pilih versi Orange Pi OS server; uji boot, GPIO (libgpiod), UART5 `/dev/ttyS5`, RTC DS3231 di i2c-3, modem USB
- [ ] `tools/record_bus.py`: rekam frame RS485 dan hasil SNMP dari software lama
- [ ] Recording BMS ZTT (address 1-3), sensor TH (address 30), rectifier Huawei
- [ ] Dokumentasikan format payload MQTT NMS dari source lama (`upms_create_json.c`, `upms_main.c`)
- [ ] Dokumentasikan perintah dan balasan DMT untuk `remotectl_site`/`remotectl_sub` dari pengamatan MQTT dan HTTP
- [ ] Uji ATmega: jeda setelah `<rst>`, relay yang diputus, perilaku saat RS485 sepi
- [ ] Uji board lama: apakah Orange Pi menyala lagi saat 48 V kembali setelah shutdown
- [ ] Kerangka project: `pyproject.toml`, lockfile, ruff, mypy, pytest, struktur `src/upms/`

**Gerbang:** recording lengkap untuk BMS ZTT, sensor TH, rectifier Huawei, dan logika network; format payload NMS dan perintah DMT terdokumentasi.

## Tahap 2: Core software

- [ ] Image: Orange Pi OS server minimal, overlayroot, partisi `/data`, journald persisten, nftables, chrony + RTC, SSH key only
- [ ] MariaDB dengan konfigurasi tuning, datadir di `/data`, user per service
- [ ] Schema awal dan migrasi Alembic (tabel di ARCHITECTURE.md bagian 4)
- [ ] `config.py`: baca `upms.toml`, `secrets.toml`, dan tabel `setting`
- [ ] `upms-sender`: outbox ke MQTT TLS, status online, retry dengan batas
- [ ] `upms-network`: monitoring HiLink, reset bertahap (API, USB reset, relay PC11), batas dan jeda, routing
- [ ] `upms-power`: baca DI4, safe state masuk dan keluar, eksekusi perintah reboot
- [ ] `upms-remote`: subscribe perintah DMT, frpc dengan token dan TLS, durasi tunnel
- [ ] `upms-led`: LED running dan alarm
- [ ] `upms-provision`: hostname, serial number, password unik, key SSH
- [ ] Unit systemd semua service dengan watchdog dan opsi hardening
- [ ] `tools/migrate_legacy.py`: pindahkan config dan data dari MariaDB 10.5 lama
- [ ] Unit test: logika outbox, status online, reset modem, safe state

**Gerbang:** logika network, modem, dan MQTT sama atau lebih baik dari recording software lama; cabut power berulang tidak merusak microSD maupun database; safe state masuk dan keluar dengan benar saat 48 V dicabut dan dipasang.

## Tahap 3: Driver perangkat

- [ ] Interface driver: `read() -> Reading`, timeout dan batas panjang baca, port dibuka per siklus dengan context manager
- [ ] Driver BMS ZTT
- [ ] Driver sensor TH Modbus
- [ ] Driver rectifier Huawei SNMP
- [ ] Driver DI (pintu, baterai dicuri, 48 V)
- [ ] `upms-collector`: jadwal polling per device, batch insert, `latest_reading`, deteksi alarm
- [ ] Pembentuk payload NMS dari `latest_reading` dan `alarm`, masuk ke `outbox`
- [ ] Unit test driver dengan recording; perbandingan nilai dengan software lama di test bench

**Gerbang:** nilai yang dibaca sama dengan software lama untuk semua device yang diuji; payload yang diterima NMS sama formatnya dengan payload lama.

## Tahap 4: Web

- [ ] FastAPI, Jinja2, JavaScript kecil untuk refresh fragment, asset lokal
- [ ] Login, session, CSRF, role admin/operator/viewer
- [ ] Halaman: dashboard, BMS, rectifier, sensor dan DI, alarm, data log dengan export CSV, event log
- [ ] Config: network, MQTT, device, site, waktu, remote, threshold alarm
- [ ] System: reboot, status service, versi
- [ ] Semua aksi hardware lewat tabel `command`
- [ ] Review UI: tidak ada teks penjelasan, hanya label, nilai, satuan, status, action

**Gerbang:** lolos uji security dasar (login, CSRF, validasi input, tanpa shell dari web); semua config yang dipakai software lama bisa diatur.

## Tahap 5: Full testing

- [ ] Uji berhari-hari di test bench
- [ ] Power loss berulang, minimal 100 kali, di berbagai titik (saat menulis, saat boot)
- [ ] 48 V hilang dan kembali: sebelum dan sesudah baterai habis
- [ ] Offline lama: modem dicabut, network memblokir ping, server tidak bisa dihubungi
- [ ] Kabel RS485 panjang, device tidak merespons, device dicabut saat polling
- [ ] Recovery: service di-kill, kernel hang dipaksa, MariaDB berhenti
- [ ] Laporan testing dan keputusan watchdog eksternal (ATmega dilepas, firmware baru, atau IC watchdog)

**Gerbang:** tidak ada reboot tanpa alasan tercatat, tidak ada service macet, data terkirim lengkap, Orange Pi selalu kembali berjalan setelah 48 V kembali.

## Keputusan yang masih terbuka

| Keputusan | Diputuskan di |
| --- | --- |
| Versi Orange Pi OS dan Python | Tahap 1 |
| Strategi power final: safe state (rencana di dokumen ini) atau shutdown dengan power manager di revisi board. Deck action plan masih menulis shutdown rapi | Sebelum Tahap 2 |
| Mekanisme update ke unit di site | Setelah Tahap 5 |
| Watchdog eksternal | Tahap 5 |
| Merek tambahan: kode ditulis dari source lama (D-10..D-21), selesai setelah diuji dengan perangkatnya | Sesuai ketersediaan perangkat |

## Risiko

| Risiko | Penanganan |
| --- | --- |
| Format payload NMS tidak persis sama | Dibandingkan byte per byte dengan payload software lama sebelum Tahap 3 selesai |
| Perintah DMT tidak terdokumentasi | Pengamatan trafik di Tahap 1, konfirmasi ke pemilik server |
| Perilaku ATmega mengganggu testing | Diuji di Tahap 1 sebelum test bench dipakai untuk testing panjang |
| Library tidak stabil di arm64 | Versi dikunci setelah diuji di Orange Pi Zero 3 |
