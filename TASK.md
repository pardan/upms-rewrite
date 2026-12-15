# TASK: UPMS Software Rewrite

Versi 0.1, 15 Desember 2026. Pecahan PLAN.md menjadi task yang bisa dikerjakan satu per satu. ID tetap walau urutan berubah. Status: `todo`, `doing`, `done`, `blocked`.

Aturan untuk setiap task kode: lolos `ruff`, `mypy`, dan `pytest`; komentar seminimal mungkin (ARCHITECTURE.md bagian 12). Task web mengikuti DESIGN.md.

## Tahap 1: Setup

| ID | Task | Output | Selesai jika | Bergantung | Status |
| --- | --- | --- | --- | --- | --- |
| S-01 | Buat git repository `upms-rewrite` | Repository, branch `main` terlindungi | Push pertama berisi PRD, ARCHITECTURE, PLAN, TASK, DESIGN | | doing |
| S-02 | Simpan source lama sebagai acuan | Folder `legacy/` | Source `upms`, `upms_network_v10C.c`, `upms_mqtt.c`, web, script, crontab tersimpan dengan catatan asal | | done |
| S-03 | Kerangka project Python | `pyproject.toml`, lockfile, `src/upms/`, `tests/` | `ruff`, `mypy`, `pytest` jalan di laptop | S-01 | done |
| S-04 | Rakit test bench | Test bench lengkap | Orange Pi, PCB UPMS, RS485, BMS ZTT, sensor TH, modem, 48 V menyala dan terhubung | | todo |
| S-05 | Siapkan adaptor recording | USB-TTL dan USB-RS485 | Bisa membaca jalur TX RS485 dari laptop | | todo |
| S-06 | Pilih dan uji Orange Pi OS server | Catatan versi OS dan Python | Boot, `/dev/ttyS5`, libgpiod, RTC di i2c-3, modem USB berjalan | S-04 | todo |
| S-07 | Tool recording bus | `tools/record_bus.py` | Menyimpan frame RS485 dan hasil SNMP dengan timestamp ke file | S-03, S-05 | doing |
| S-08 | Recording BMS ZTT dan sensor TH | `tests/fixtures/rs485/` | Minimal 24 jam recording address 1-3 dan 30 | S-07 | todo |
| S-09 | Recording rectifier Huawei | `tests/fixtures/snmp/` | Snapshot semua OID yang dibaca software lama | S-07 | todo |
| S-10 | Dokumentasi payload NMS | `docs/payload-nms.md` | Struktur JSON, topik, interval, dan contoh payload asli dari software lama | S-02 | doing |
| S-11 | Dokumentasi perintah DMT | `docs/dmt-protocol.md` | Topik, format perintah, dan balasan untuk remote, reboot, parameter | S-04 | done |
| S-12 | Uji ATmega | `docs/atmega.md` | Jeda setelah `<rst>`, relay yang diputus, perilaku saat RS485 sepi tercatat | S-05 | todo |
| S-13 | Uji power-on board lama | Catatan di `docs/atmega.md` | Diketahui apakah Orange Pi menyala lagi saat 48 V kembali setelah shutdown | S-04 | todo |
| S-14 | Keputusan strategi power | Catatan di PLAN.md | Safe state atau shutdown dengan power manager diputuskan | S-12, S-13 | todo |

## Tahap 2: Core software

| ID | Task | Output | Selesai jika | Bergantung | Status |
| --- | --- | --- | --- | --- | --- |
| C-01 | Langkah build image | `deploy/image/` | Image dari Orange Pi OS server bisa dibangun ulang dari langkah tertulis | S-06 | todo |
| C-02 | Root read-only dan partisi data | Bagian dari C-01 | Root read-only setelah boot; `/data` read-write; journald di `/data/journal` | C-01 | todo |
| C-03 | Hardening OS | `deploy/nftables/`, konfigurasi SSH | SSH key only, root login mati, nftables aktif, layanan tidak terpakai tidak terpasang | C-01 | doing |
| C-04 | Waktu | Konfigurasi chrony dan RTC | Jam benar setelah boot tanpa network; sinkron saat online | C-01 | doing |
| C-05 | MariaDB | `deploy/mariadb/` | Datadir di `/data/mysql`, konfigurasi tuning, user per service | C-02 | doing |
| C-06 | Schema dan migrasi | `src/upms/db/`, `migrations/` | Semua tabel di ARCHITECTURE.md bagian 4 dibuat lewat Alembic | C-05, S-03 | done |
| C-07 | Modul config | `src/upms/config.py` | Membaca `upms.toml`, `secrets.toml`, dan tabel `setting`; credential tidak pernah masuk log | C-06 | done |
| C-08 | Kerangka service | Base loop, heartbeat systemd, logging | Service contoh di-restart systemd saat berhenti mengirim heartbeat | C-07 | doing |
| C-09 | Unit systemd | `deploy/systemd/` | Semua service dengan `Restart=always`, `WatchdogSec`, opsi hardening | C-08 | doing |
| C-10 | `upms-sender` | `src/upms/services/sender.py` | Outbox terkirim urut lewat MQTT TLS; gagal kirim tidak menghapus data; `link_status` terisi | C-08, S-10 | doing |
| C-11 | Klien modem HiLink | `src/upms/hw/modem.py` | Baca sinyal, operator, kuota; reboot lewat API; semua request ber-timeout | C-03 | doing |
| C-12 | Relay dan USB reset | `src/upms/hw/relay.py`, `src/upms/hw/usb.py` | Relay PC11 lewat libgpiod; USB reset lewat sysfs | S-06 | doing |
| C-13 | `upms-network` | `src/upms/services/network.py` | Reset bertahap API, USB, relay dengan batas dan jeda; tercatat di `event_log` | C-10, C-11, C-12 | doing |
| C-14 | `upms-power` | `src/upms/services/power.py` | Strategi dari S-14 berjalan; perintah `reboot` dari tabel `command` dieksekusi dan tercatat | C-08, S-14 | doing |
| C-15 | `upms-remote` | `src/upms/services/remote.py` | Perintah DMT tervalidasi; frpc dengan token dan TLS berjalan sesuai durasi lalu berhenti | C-08, S-11 | doing |
| C-16 | `upms-led` | `src/upms/services/led.py` | LED running dan alarm sesuai status | C-08 | doing |
| C-17 | `upms-provision` | `src/upms/services/provision.py` | Hostname, serial number, password unik, key SSH dibuat sekali | C-07 | doing |
| C-18 | Migrasi data lama | `tools/migrate_legacy.py` | Config dan data dari MariaDB 10.5 lama masuk ke schema baru | C-06 | done |
| C-19 | Release dan rollback | Script install | Install ke `/opt/upms/releases/<versi>`, migrasi, ganti symlink, rollback ke versi sebelumnya berhasil | C-09 | doing |
| C-20 | Uji power loss Tahap 2 | Laporan di `docs/testing/` | Cabut power berulang tanpa microSD atau database rusak | C-02, C-05, C-14 | todo |

## Tahap 3: Driver perangkat

| ID | Task | Output | Selesai jika | Bergantung | Status |
| --- | --- | --- | --- | --- | --- |
| D-01 | Interface driver | `src/upms/drivers/base.py` | Kontrak `read()` dengan timeout, batas panjang baca, port dibuka per siklus | S-03 | done |
| D-02 | Driver BMS ZTT | `src/upms/drivers/bms/ztt.py` | Lolos unit test dengan recording S-08; nilai sama dengan software lama di test bench | D-01, S-08 | doing |
| D-03 | Driver sensor TH | `src/upms/drivers/sensor/th_modbus.py` | Lolos unit test dengan recording; nilai sama dengan software lama | D-01, S-08 | doing |
| D-04 | Driver rectifier Huawei | `src/upms/drivers/rectifier/huawei.py` | Lolos unit test dengan snapshot S-09; nilai sama dengan software lama | D-01, S-09 | doing |
| D-05 | Driver DI | `src/upms/drivers/di.py` | Pintu, baterai dicuri, 48 V terbaca benar lewat libgpiod | D-01, S-06 | doing |
| D-06 | `upms-collector` | `src/upms/services/collector.py` | Polling per device sesuai interval; batch insert; `latest_reading` terbarui | D-02..D-05, C-08 | doing |
| D-07 | Deteksi alarm | `src/upms/services/alarm.py` | Alarm threshold, komunikasi putus, dan DI tercatat dengan waktu mulai dan selesai | D-06 | doing |
| D-08 | Pembentuk payload NMS | `src/upms/payload/` | Payload identik strukturnya dengan contoh di `docs/payload-nms.md`; masuk ke `outbox` | D-06, S-10 | done |
| D-09 | Uji payload di NMS | Laporan di `docs/testing/` | NMS menerima dan menampilkan data dari test bench | D-08, C-10 | todo |
| D-10 | Driver BMS ZTE | `src/upms/drivers/bms/zte.py` | Sesuai `read_bms_zte` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-11 | Driver BMS SHOTO | `src/upms/drivers/bms/shoto.py` | Sesuai `read_bms_shoto` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-12 | Driver BMS SUNWODA | `src/upms/drivers/bms/sunwoda.py` | Sesuai `read_bms_sunwoda` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-13 | Driver BMS SACREDSUN | `src/upms/drivers/bms/sacredsun.py` | Sesuai `read_bms_sacredsun` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-14 | Driver BMS NARADA | `src/upms/drivers/bms/narada.py` | Sesuai `read_bms_narada (stub di source lama)` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-15 | Driver BMS EXICOM | `src/upms/drivers/bms/exicom.py` | Sesuai `read_bms_exicom` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-16 | Driver BMS RITAR | `src/upms/drivers/bms/ritar.py` | Sesuai `read_bms_ritar` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-17 | Driver BMS MATRIX | `src/upms/drivers/bms/matrix.py` | Sesuai `read_bms_matrix` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-18 | Driver BMS ABC | `src/upms/drivers/bms/abc.py` | Sesuai `read_bms_abc` di `upms_bms.c`; lolos unit test frame; nilai sama dengan software lama saat perangkat tersedia | D-01 | todo |
| D-19 | Driver rectifier ZTE | `src/upms/drivers/rectifier/zte.py` | Sesuai `upms_rect_zte.c`; lolos unit test snapshot SNMP; nilai sama dengan software lama saat perangkat tersedia | D-01, D-04 | todo |
| D-20 | Driver rectifier DELTA | `src/upms/drivers/rectifier/delta.py` | Sesuai `upms_rect_delta.c`; lolos unit test snapshot SNMP; nilai sama dengan software lama saat perangkat tersedia | D-01, D-04 | todo |
| D-21 | Driver rectifier MEGMEET | `src/upms/drivers/rectifier/megmeet.py` | Sesuai `upms_rect_megmeet.c`; lolos unit test snapshot SNMP; nilai sama dengan software lama saat perangkat tersedia | D-01, D-04 | todo |

## Tahap 4: Web

| ID | Task | Output | Selesai jika | Bergantung | Status |
| --- | --- | --- | --- | --- | --- |
| W-01 | Kerangka FastAPI dan template | `src/upms/web/` | App shell (top bar, sidebar, konten) sesuai DESIGN.md bagian 7 | C-07 | done |
| W-02 | Design tokens dan CSS dasar | `static/css/` | Token light dan dark dari DESIGN.md bagian 4; tidak ada hex di CSS komponen | W-01 | done |
| W-03 | Font lokal | `static/fonts/` | IBM Plex Sans dan Mono ter-load tanpa internet | W-01 | done |
| W-04 | Komponen | Template parsial | Readout, status chip, tabel, tombol, input, tabs, dialog, banner perubahan sesuai DESIGN.md bagian 8 | W-02 | done |
| W-05 | State UI | Template parsial | Memuat, kosong, gagal, data basi, offline, device tidak merespons tersedia di semua komponen data | W-04 | done |
| W-06 | Auth | Login, session, CSRF, role | Login dan logout bekerja; role membatasi halaman dan action; form ditolak tanpa token CSRF | C-06 | done |
| W-07 | Dashboard | Halaman dan fragment HTMX | Data dari `latest_reading`, `alarm`, `link_status`, `modem_status`; terbarui berkala | W-04, D-06 | done |
| W-08 | Halaman BMS, Rectifier, Sensor dan DI | Halaman | Menampilkan semua nilai yang dibaca driver | W-04, D-06 | done |
| W-09 | Halaman Alarm | Halaman | Alarm aktif dan riwayat dengan filter waktu dan device | W-04, D-07 | done |
| W-10 | Halaman Data log | Halaman, grafik, export | Grafik sesuai DESIGN.md bagian 11, tabel fallback, `Export CSV` menghasilkan file | W-04, D-06 | done |
| W-11 | Halaman Event log | Halaman | Event dengan waktu dan alasan, filter jenis event | W-04 | done |
| W-12 | Halaman Config | Halaman dengan tabs | Network, MQTT, Device, Site, Waktu, Remote, Threshold tersimpan ke `setting` dan dipakai service tanpa restart | W-04, C-07 | done |
| W-13 | Halaman User | Halaman | Tambah, ubah, nonaktifkan user; password bcrypt | W-06 | done |
| W-14 | Halaman System | Halaman | Status service, versi, reboot dan remote lewat tabel `command` dengan dialog konfirmasi | W-04, C-14, C-15 | done |
| W-15 | Toggle tema | Top bar | Light dan dark lengkap di semua halaman; pilihan tersimpan | W-02 | done |
| W-16 | Mobile | Semua halaman | Tanpa scroll horizontal di 375 px; menu bisa dibuka dan ditutup; target sentuh 44 px | W-07..W-14 | done |
| W-17 | Review teks UI | Checklist | Tidak ada teks penjelasan; semua teks termasuk jenis di DESIGN.md bagian 3 | W-07..W-14 | done |
| W-18 | Review accessibility | Checklist | Keyboard penuh, focus terlihat, label field, kontras AA di kedua tema | W-15, W-16 | done |
| W-19 | Uji security web | Laporan di `docs/testing/` | Login, CSRF, validasi input, tanpa shell dari web, tanpa sudo | W-06..W-14 | done |

## Tahap 5: Full testing

| ID | Task | Output | Selesai jika | Bergantung | Status |
| --- | --- | --- | --- | --- | --- |
| T-01 | Uji berhari-hari | Laporan | Minimal 7 hari tanpa reboot yang tidak tercatat alasannya | Tahap 4 | todo |
| T-02 | Power loss berulang | Laporan | Minimal 100 kali di berbagai titik tanpa microSD atau database rusak | Tahap 4 | todo |
| T-03 | 48 V hilang dan kembali | Laporan | Sebelum dan sesudah baterai habis; Orange Pi selalu kembali berjalan | Tahap 4 | todo |
| T-04 | Offline lama | Laporan | Modem dicabut, ping diblokir, server tidak terjangkau; data terkirim lengkap setelah online | Tahap 4 | todo |
| T-05 | Gangguan RS485 | Laporan | Kabel panjang, device tidak merespons, device dicabut saat polling; service tetap jalan | Tahap 4 | todo |
| T-06 | Recovery | Laporan | Service di-kill, kernel hang dipaksa, MariaDB berhenti; sistem pulih sendiri | Tahap 4 | todo |
| T-07 | Keputusan watchdog eksternal | Catatan di PLAN.md | ATmega dilepas, firmware baru, atau IC watchdog diputuskan dari hasil T-01..T-06 | T-01..T-06 | todo |
| T-08 | Laporan full testing | `docs/testing/full-testing.md` | Semua hasil, temuan, dan keputusan tercatat | T-01..T-07 | todo |

## Catatan progres

| ID | Sisa |
| --- | --- |
| S-01 | Repository lokal sudah dibuat (`git init`, branch `main`). Belum ada remote, jadi push dan proteksi branch belum bisa |
| S-02 | Disimpan di folder `legacy/` (di-ignore git, tidak masuk repository), dengan `legacy/README.md` berisi asal file |
| S-07 | Kode dan unit test selesai. Belum diuji dengan adaptor USB-RS485 dan rectifier asli (butuh S-05). Pemisahan frame berdasarkan jeda 3,5 karakter; latency adaptor USB bisa membuat frame tergabung |
| C-07 | `config.py` (file TOML) dan `db/settings.py` (tabel `setting`: baca, simpan, penanda perubahan `settings_changed_at` untuk reload tanpa restart) |
| C-08 | Base loop, heartbeat (`WATCHDOG=1`), logging ke stdout selesai. Uji restart oleh systemd menunggu Orange Pi (S-06) |
| S-10 | `docs/payload-nms.md` selesai dari source. Contoh payload masih rekonstruksi dari kode; perlu payload tertangkap dari test bench, dan status TLS port 8883 belum pasti (kode lama tanpa opsi TLS) |
| C-06 | `db/schema.py` (SQLAlchemy Core) dan `migrations/versions/0001_initial_schema.py`. Diuji di MariaDB 11.8 (Docker, `deploy/dev/compose.yaml`): migrasi cocok dengan schema, downgrade bersih, CHECK dan FK menolak data salah. Versi MariaDB di Orange Pi OS dicek lagi di S-06. Kolom `modem_status` jadi `signal_dbm` dan `data_used_bytes` (`signal` reserved word di MariaDB) |
| C-10 | `services/sender.py`, `mqtt.py`, `db/outbox.py`. Outbox dikirim urut `id` dengan QoS 1 (software lama QoS 0) dan dianggap terkirim setelah PUBACK; gagal kirim hanya menambah `attempts` dan berhenti di pesan itu supaya urutan tetap; `link_status` diisi setiap tick; pesan terkirim dihapus setelah `retention_days` (default 30). Diuji dengan MariaDB dan Mosquitto lokal (`deploy/dev/compose.yaml`). Sisa: uji TLS ke broker NMS (kode lama tanpa TLS, lihat `docs/payload-nms.md`), dan apakah broker NMS menerima QoS 1 |
| D-08 | `payload/nms.py` (render persis format lama: spasi, urutan key, format angka per brand, kode N/A saat SMU lost, pack BMS 1 kosong) dan `payload/snapshot.py` (baca `device` + `latest_reading` + `setting`, device basi dianggap lost, masuk `outbox`). Output sama byte per byte dengan contoh di `docs/payload-nms.md`. Kontrak isi reading per device di `docs/reading-contract.md`. Penjadwalan kirim (tiap `nms.interval_min` dan saat alarm berubah) dikerjakan di D-06. Beda yang disengaja: string di-escape JSON (software lama menyisipkan mentah) |
| C-11 | `hw/modem.py` (`HiLinkModem`, httpx, timeout 5 detik): status, signal (RSSI, RSRP, RSRQ, SINR, bar), operator dari `/api/net/current-plmn` (software lama dari nama profil dial-up), pemakaian data bulan ini, reboot lewat `/api/device/control`; token baru tiap request. Label tipe jaringan sama dengan software lama. Sisa: uji di modem E3372 asli (software lama tidak pernah reboot modem lewat API, hanya relay), modem yang butuh login, dan sisa kuota (software lama hanya untuk ZTE lewat SMS/USSD) |
| C-12 | `hw/relay.py` (`ModemRelay.power_cycle`: PC11 aktif memutus daya modem 4 detik lalu sambung lagi dan tunggu 1 detik, sama seperti `reset_hard_modem` lama; daya dipastikan kembali walau terputus di tengah), `hw/gpio.py` (output lewat gpiod v2), `hw/usb.py` (reset lewat `authorized` 0/1 di sysfs untuk vendor 12d1 Huawei dan 19d2 ZTE; software lama memakai `usbreset`). Offset GPIO di `deploy/etc/upms.example.toml` diambil dari `upms.h`. Sisa: uji di Orange Pi (S-06): offset GPIO, arah relay, dan apakah modem kembali normal setelah reset USB |
| C-13 | `services/network.py` + `network_main.py` (perintah `upms-network`), `db/events.py`, `db/commands.py`, `db/status.py`. Offline = `link_status.online` false; mulai pulih setelah offline 10 menit: `api_reboot`, 5 menit kemudian `usb_reset`, 5 menit kemudian `relay_cycle` (sekitar menit 20 seperti software lama), lalu ulang dari awal tiap 130 menit; maksimal 36 reset per 24 jam; semua angka bisa diubah lewat setting `network.*`. Urutan dihitung dari `event_log`, jadi restart service tidak mengulang dari awal. Perintah `modem_reset` dari tabel `command` (default `relay_cycle`). `modem_status` diisi tiap 30 detik. Tanpa baris `link_status` (sender belum jalan) tidak ada reset. Sisa: pengaturan routing wlan0/eth0 (software lama memakai `ifmetric`), uji di test bench |
| C-15 | `remote/protocol.py` (port dari SN: digit ke-16..18 + 18000 SSH / 19000 web, sama `convert_sn_to_noport` di `misc.c`; parser perintah), `remote/frpc.py` (config TOML frp baru dengan token dan TLS, file mode 600 di `/run/upms`, frpc sebagai child process), `services/remote.py` + `remote_main.py` (perintah `upms-remote`), `MqttSubscriber` di `mqtt.py`. Perintah DMT dari topic `dmt/spms/site/<port web>` masuk tabel `command`: `reboot` untuk `upms-power`, `remote_open`/`remote_close` dijalankan sendiri; tunnel berhenti saat durasi habis (maksimal 120 menit); perintah tidak valid ditolak dan dicatat. Status dikirim ke `dmt/spms/remote_status`. Format perintah dan status sesuai `docs/dmt-protocol.md` (S-11): `{"set": "reboot"}`, `{"remote": "connect", "duration": N}`, `{"remote": "disconnect"}`, `{"get": "parameter"}`; status `online`/`offline`; `ipserver`/`portserver`/`server: saved` dan broker tujuan `get parameter` sengaja diabaikan. Server frps perlu token dan TLS (server lama tanpa token) |
| C-16 | `services/led.py` + `led_main.py` (perintah `upms-led`). LED run berkedip 1 Hz selama service hidup, 4 Hz kalau database tidak bisa dibaca. LED alarm: menyala tetap saat offline (`link_status`, sama seperti software lama), berkedip lambat kalau ada alarm aktif, mati kalau normal. Status dibaca tiap 5 detik. LED aktif low (`upms.h` LED_ON 0) lewat opsi `active_low` gpiod. Pola kedip `blink_led` lama tidak diketahui (tanpa source). Sisa: uji di board |
| C-17 | `services/provision.py` (perintah `upms-provision`, aman dijalankan tiap boot). SN dari setting `site.serial_number` atau `/data/etc/provision.toml` (ditulis saat produksi); SN divalidasi dengan aturan port remote; SN yang sudah tersimpan tidak bisa diganti diam-diam. Hostname `upms-<5 digit terakhir SN>` ditulis ke `/data/etc/hostname` dan diterapkan dengan `hostname` (software lama `UPMS-996`; `check_hostname`/`upms_hostname` tanpa source). User web `admin` dibuat sekali dengan password acak bcrypt; password awal ditulis ke `/data/etc/initial-credentials.txt` mode 600. SSH host key ed25519 di `/data/etc/ssh/`. Selesai ditandai `provision.completed_at` dan `event_log`. Sisa: image harus mengarahkan `/etc/hostname` dan `HostKey` sshd ke `/data/etc` (C-01, C-03); cara mencetak/menyerahkan password awal; unit systemd (C-09) |
| C-18 | `tools/migrate_legacy.py`, hanya config (keputusan pengguna 15 Des; riwayat `log_*` tidak dipindah). `site_info` → `site.*`, `network` → `nms.host_id/topic/interval_min`, `config_env` → batas `env.*` dan device sensor, `config_com_rect`/`config_com_bms`/`config_di` → `device` (detail driver di kolom baru `device.options`, migrasi 0002). Broker dan credential ditulis ke `legacy-upms.toml` dan `legacy-secrets.toml` (mode 600) untuk disalin ke `/data/etc/`; user DMT dari strings binary lama; token frp kosong karena server lama tanpa token. Tidak dipindah: `user` (MD5), `monitoring_*`, `config_mqtt_name`, kuota. Diuji dengan dump UPMS-996 yang dimuat ke database `upms_legacy` di container test (`UPMS_TEST_LEGACY_URL`) |
| C-19 | `tools/build_release.py` (laptop: `uv export` + `uv build` + `uv pip install --target` untuk aarch64-manylinux2014 Python 3.13 → `upms-<versi>.tar.gz` berisi `VERSION`, `site-packages/` termasuk binary aarch64 dan migrasi, `deploy/`) dan `deploy/upms_release.py` (perangkat, hanya stdlib: `install`, `rollback`, `status`). Install: ekstrak aman (`filter="data"`), venv per release dengan `.pth` ke `site-packages` release, migrasi (gagal → release dihapus, versi aktif tidak berubah), ganti symlink `current` secara atomik, `systemctl restart upms.target` (gagal → kembali ke versi sebelumnya otomatis), simpan 3 release terakhir. Migrasi kini ikut di dalam wheel. Test installer jalan di container Linux (di Windows di-skip karena symlink). Sisa: unit systemd harus memanggil `/opt/upms/current/venv/bin/python -m upms.services.<nama>` (C-09); versi Python di Orange Pi OS dipastikan di S-06 (default build 3.13); uji di board |
| C-09 | `deploy/systemd/`: `upms.target`, unit `upms-sender`, `upms-network`, `upms-remote`, `upms-led` (Type=notify, `WatchdogSec` 30-180 detik, `Restart=always` tanpa batas, hardening: `ProtectSystem=strict`, `NoNewPrivileges`, capability minimum, akses device hanya gpiochip untuk LED dan network), `upms-provision` (oneshot). `deploy/sysusers.d/upms.conf` (user `upms`, grup `gpio`), `deploy/udev/99-upms-gpio.rules`, `deploy/system.conf.d/upms-watchdog.conf` (hardware watchdog 30 detik). `systemd-analyze verify` lolos di Debian trixie (Python 3.13.5); skor `systemd-analyze security` 4,0-4,9 (OK). Sisa: unit `upms-collector`, `upms-power`, `upms-web` dibuat bersama service-nya (D-06, C-14, W-01); image (C-01) menautkan unit dari `/opt/upms/current/deploy/` dengan mode 644; uji di board, termasuk apakah reset USB lewat sysfs cukup dengan `CAP_DAC_OVERRIDE` |
| D-02 | `drivers/bms/ztt.py`. v1 Modbus: 59 register mulai 0x00 (arus/tegangan /100, SOC, SOH, sisa dan kapasitas penuh /100 Ah → mAh, cycle, 15 tegangan sel, 4 suhu sel, suhu MOS dan ambient), SN dari register 0x96 byte 20-34. Kalau tegangan dan kapasitas 0, coba v3 ASCII (YD/T 1363, perintah `~21014642E00201FD34`, checksum terverifikasi sama dengan konstanta di source lama) dengan SN lewat perintah biner. Sumber: `upms_bms.c:451-895`. Sisa: uji dengan recording S-08 dan BMS asli; panjang balasan SN v3 belum pasti |
| D-03 | `drivers/sensor/th_modbus.py`: input register 1-2, cadangan holding register 0-1, nilai bertanda /10 (`upms_sensor.c:284-317`). Modbus RTU sendiri di `hw/modbus.py` (CRC, cek alamat, exception), bukan pymodbus. Hitungan lost (> 5 gagal) ada di collector (D-06). Sisa: uji dengan recording S-08 |
| D-04 | `drivers/rectifier/huawei.py` + `hw/snmp.py` (pysnmp v2c, timeout 2 detik, walk lalu GET kalau subtree kosong seperti `snmpwalk`; diuji ke agent snmpd di Docker). OID dan aturan dari `upms_rect_huawei.c:183-913`: bus volt, arus total DC (menimpa arus rectifier seperti software lama), arus load, arus baterai (bertanda), daya DC, energi load, tegangan dan arus per fase (fase dengan 0x7FFFFFFF dianggap tidak ada), daya AC (V×I, cadangan arus×volt×0,98, ditimpa OID daya AC kalau ada), modul (slot, SN, kode status), status dari teks alarm aktif SMU. Beda yang disengaja dari bug software lama: arus load dijumlah per baris (lama: baris pertama × jumlah baris), arus baterai tidak dibulatkan ke bilangan bulat, `float_volt` dan `batt_chg_status` mengikuti hasil akhir yang efektif di kode lama. Pintu dan baterai dari SMU tersedia sebagai `smu_door_open`/`smu_batt_stolen`. Sisa: uji dengan snapshot S-09 dan SMU asli |
| D-05 | `drivers/di.py` + `input_lines` di `hw/gpio.py`: invert dulu, alarm kalau level sama dengan trigger (Open = 1), input disable melapor 0/0, v48 apa adanya (`upms_sensor.c:458-488`). Software lama membaca DI1 PC5 dan DI2 PC8 dari `upms.h`; kolom `pin` di `config_di` tidak dibaca. DI dari SMU rectifier (`source = smu`) belum didukung. Sisa: uji di board |
| D-06 | `services/collector.py` + `collector_main.py` + `drivers/factory.py`, unit `upms-collector`. Polling per device sesuai `poll_interval_s`, satu thread (BMS dan TH berbagi RS485), batch insert ke `reading` + upsert `latest_reading`, device dimuat ulang tiap 60 detik, payload NMS masuk `outbox` tiap `nms.interval_min` dan segera saat alarm berubah (jeda minimal 10 detik), `reading` dihapus setelah `retention_days`. Brand yang belum punya driver dilewati dengan log. Sisa: uji di test bench |
| D-07 | `services/alarm.py` + `db/alarms.py`: comm_lost (tidak ada bacaan sukses selama 4× interval), temp/hum di luar batas `env.*`, door_open, batt_stolen, dc_absent (DI4 = 1), status rectifier ≠ 0; alarm dibuka dan ditutup di tabel `alarm`. Sisa: tingkat alarm (critical/major/minor) perlu dikonfirmasi pemakai |
| C-14 | `services/power.py` + `power_main.py`, unit `upms-power` (root, tanpa mount namespace supaya remount `/data` berlaku di host). Mengikuti safe state di ARCHITECTURE karena S-14 belum diputuskan: DI4 = 1 terus-menerus ≥ `power.safe_after_s` (default 300 detik) → catat event, stop collector, sender, remote, network, web, MariaDB, `sync`, remount `/data` read-only; DI4 = 0 ≥ `power.resume_after_s` (30 detik) → remount read-write, start MariaDB dan `upms.target`. Bisa dimatikan dengan `power.safe_state_enabled = false`. Event saat database mati disimpan di memori lalu ditulis setelah normal. Perintah `reboot` dari tabel `command` dieksekusi (`systemctl reboot`). DI4 hanya dibaca `upms-power` (line GPIO tidak bisa diminta dua proses) dan dibagikan lewat tabel baru `power_status` (migrasi 0003) ke collector untuk `v48`. Sisa: keputusan S-14, nilai ambang waktu dari uji baterai, uji di board |
| C-05 | `deploy/mariadb/50-upms.cnf` (datadir `/data/mysql`, hanya 127.0.0.1, tanpa binlog, `performance_schema` OFF, buffer pool 48 MB, `innodb_flush_log_at_trx_commit=1`, doublewrite ON, zona waktu UTC; dicek jalan di MariaDB 11.8 tanpa warning opsi) dan `tools/db_bootstrap.py` (akun `upms_<service>` dengan GRANT per tabel sesuai kebutuhan tiap service, akun `upms_migrate` untuk migrasi; password acak ditulis ke fragmen `secrets.toml` mode 600). `load_config(service=...)` memakai `[database.<service>]` kalau ada. Diuji: service berjalan dengan hak minimum dan ditolak saat menyentuh tabel lain. Sisa: ukuran buffer pool dicek ulang dengan RAM board (1 GB) saat semua service jalan |
| C-03 | `deploy/nftables/upms.nft` (input drop; hanya loopback, koneksi yang sudah ada, ICMP terbatas, DHCP, SSH dan web dari `eth0` dengan rate limit; forward drop; output terbuka) dan `deploy/ssh/sshd_config.d/50-upms.conf` (key saja, root login mati, host key dari `/data/etc/ssh`). Divalidasi `nft -c`/dimuat dan `sshd -t` di Debian trixie. Sisa: user OS untuk login SSH teknisi dan cara mendistribusikan key, daftar paket yang tidak dipasang (C-01), pembatasan output ke NMS/DMT/frp/NTP saja kalau dibutuhkan |
| C-04 | `deploy/rtc/rtc-load.sh` + unit `upms-rtc` (awal boot: daftarkan DS3231 0x68 di i2c-3 lalu `hwclock --hctosys` dari `/dev/rtc1`, seperti `rc.local` lama, tetapi tidak pernah menggagalkan boot), `deploy/rtc/rtc-save.sh` + timer `upms-rtc-save` (tiap jam, hanya kalau chrony sudah sinkron, `hwclock --systohc`), `deploy/chrony/upms.conf` (pool id + debian, `makestep`, drift di `/data/chrony`). Dicek di Debian trixie: sintaks, perilaku tanpa RTC, `chronyd -p`, `systemd-analyze verify`. Sisa: overlay i2c3 di image (C-01), uji jam benar setelah boot tanpa network di board |
| W-01..W-19 | `src/upms/web/` (FastAPI + Jinja2, `core.py`, `routes/`, `templates/`, `static/`), perintah dan unit `upms-web` (port 80 dengan `CAP_NET_BIND_SERVICE`). Login bcrypt dengan batas percobaan, session HMAC, CSRF, role viewer/operator/admin. Halaman: dashboard, BMS, rectifier, sensor dan DI, alarm (aktif + riwayat dengan filter), data log (grafik SVG + tabel + `Export CSV`), event log, config (MQTT, Network, Site, Threshold, Device), user, system (status service, versi, reboot dengan dialog, buka/tutup remote 30 menit). Refresh fragment tiap 10 detik dengan JavaScript sendiri (bukan HTMX), grafik SVG dari server (bukan Chart.js), font IBM Plex lokal. Tab Waktu dan Remote tidak dibuat (tidak ada setting yang bisa diubah). Header keamanan (CSP tanpa inline, X-Frame-Options, nosniff, Referrer-Policy). Review di `docs/testing/web-review.md`. Sisa: uji di board |
| S-11 | `docs/dmt-protocol.md` dari analisis statis `remotectl_sub` dan `remotectl_site` yang diambil read-only dari image backup (strings, simbol, disassembly `parse_mqtt_cmd` dengan capstone). Format lama ternyata objek JSON datar dengan nilai string, bukan array. Belum dikonfirmasi dengan trafik asli dari server DMT |
| D-01 | `Reading`, `Driver`, `SerialLink` (timeout dan batas panjang frame), `open_link` per siklus |
