# PRD: UPMS Software Rewrite

Versi 0.1, 15 Desember 2026. Pemilik: tim development Starcom.

## 1. Ringkasan

Software UPMS di-rewrite dari C, PHP, dan shell script ke Python, berjalan di Orange Pi Zero 3 dengan Orange Pi OS server. Ini proyek RnD internal: semua testing dilakukan di test bench Starcom, tidak menyentuh unit di site. Software lama dipakai sebagai acuan perilaku, tidak di-patch.

## 2. Latar belakang

- Developer asli sudah tidak tersedia; tidak ada dokumentasi, repository, atau proses build yang diserahkan.
- Source code lama ditemukan di microSD unit UPMS-996 (sekitar 28.000 baris C aktif). Empat program berjalan tanpa source code: `remotectl_site`, `remotectl_sub`, `blink_led`, `check_hostname`.
- Ditemukan 21 issue: power loss tanpa shutdown, program bisa hang, security lemah, dan log hilang setiap reboot. Detail di `docs/UPMS-rencana-perbaikan-migrasi-python.docx`.
- 108 dari 153 boot di riwayat kartu UPMS-996 terjadi setelah power loss tanpa shutdown.

## 3. Tujuan

1. Semua fungsi software lama yang dipakai tetap ada.
2. Ke-21 issue selesai di versi baru.
3. Data tidak hilang saat offline dan microSD aman saat power loss.
4. Satu bahasa (Python) dan satu cara menjalankan program (systemd), sehingga mudah di-maintain tim.
5. Setiap reboot, reset modem, dan kejadian penting tercatat beserta alasannya.

## 4. Bukan tujuan

- Deploy ke unit di site. Dibahas terpisah setelah full testing.
- Mengubah server NMS (Mitratel) atau server DMT. Format data dan protokol ke server tetap kompatibel.
- Revisi hardware board. Software harus jalan di board lama; kebutuhan revisi board dicatat terpisah.
- Driver untuk merek yang tidak tersedia di test bench.

## 5. Pengguna

| Pengguna | Kebutuhan |
| --- | --- |
| Teknisi | Konfigurasi perangkat lewat web lokal, lihat data realtime, remote access saat troubleshooting |
| Operator NMS | Data dan alarm masuk ke NMS tepat waktu |
| Tim development | Deploy, rollback, baca log, reproduksi masalah di test bench |

## 6. Kebutuhan fungsional

### 6.1 Pembacaan perangkat

| ID | Kebutuhan | Prioritas |
| --- | --- | --- |
| F-01 | Baca BMS ZTT lewat RS485 Modbus RTU (`/dev/ttyS5`, 9600 8N1, address 1-3) | Tahap 3, wajib |
| F-02 | Baca rectifier Huawei lewat SNMP v2c (`192.168.0.10` via alias `eth0:0 192.168.0.245`) | Tahap 3, wajib |
| F-03 | Baca sensor suhu dan kelembapan lewat Modbus RTU (address 30) | Tahap 3, wajib |
| F-04 | Baca digital input lewat GPIO: pintu (PC5), baterai dicuri (PC8), 48 V hilang (PH7) | Tahap 2, wajib |
| F-05 | Interval polling dan daftar device diatur dari web | Tahap 3, wajib |
| F-06 | Merek lain (BMS ZTE, Shoto, Sunwoda, Sacredsun, Narada, Exicom, Ritar, Matrix, ABC; rectifier ZTE, Delta, Megmeet) | Setelah perangkatnya tersedia |

### 6.2 Data dan alarm

| ID | Kebutuhan |
| --- | --- |
| F-10 | Simpan reading setiap device ke MariaDB, retention bisa diatur |
| F-11 | Deteksi alarm (threshold, komunikasi putus, DI) dengan status mulai dan selesai |
| F-12 | Export data per rentang waktu ke CSV dari web |

### 6.3 Pengiriman ke server

| ID | Kebutuhan |
| --- | --- |
| F-20 | Kirim data ke NMS lewat MQTT dengan TLS, interval default 2 menit, dan segera saat alarm |
| F-21 | Format payload kompatibel dengan format lama (diturunkan dari source `upms`) |
| F-22 | Data yang gagal terkirim disimpan di outbox dan dikirim ulang saat online, urut waktu |
| F-23 | Status online ditentukan dari keberhasilan kirim ke server, bukan dari ping 8.8.8.8 |

### 6.4 Modem dan network

| ID | Kebutuhan |
| --- | --- |
| F-30 | Monitoring modem Huawei HiLink (`192.168.8.1`): sinyal, operator, kuota |
| F-31 | Reset modem bertahap: reboot lewat API, lalu USB reset, lalu power cycle lewat relay PC11 |
| F-32 | Setiap langkah reset punya batas jumlah dan jeda; semua tercatat di event log |
| F-33 | Pengaturan routing eth0, wlan0, dan modem sesuai konfigurasi |

### 6.5 Power

| ID | Kebutuhan |
| --- | --- |
| F-40 | Saat 48 V hilang lebih dari batas waktu, perangkat masuk safe state: service yang menulis berhenti, partisi data read-only |
| F-41 | Saat 48 V kembali, keluar dari safe state tanpa reboot |
| F-42 | Tidak ada power cut dari logika offline; perintah `<rst>` ke ATmega tidak dipakai |
| F-43 | Alasan setiap reboot dan shutdown tercatat sebelum terjadi |

### 6.6 Remote access dan perintah server

| ID | Kebutuhan |
| --- | --- |
| F-50 | Pengganti `remotectl_site` dan `remotectl_sub`: terima perintah server DMT (remote access dengan durasi, reboot, kirim parameter) |
| F-51 | Tunnel frp dengan token dan TLS, hanya dibuka saat diminta, otomatis ditutup setelah durasi habis |
| F-52 | Port remote per unit dihitung dari serial number, sama dengan aturan lama |

### 6.7 Web

| ID | Kebutuhan |
| --- | --- |
| F-60 | Login dengan role: admin, operator, viewer |
| F-61 | Halaman: dashboard realtime, BMS, rectifier, sensor dan DI, alarm, data log, event log, config, user, system |
| F-62 | Config: network, MQTT, device, site, waktu, remote, threshold alarm |
| F-63 | System: reboot, status service, versi software |
| F-64 | Tidak ada teks penjelasan di UI: hanya label, nilai, satuan, status, dan action |

### 6.8 Lain-lain

| ID | Kebutuhan |
| --- | --- |
| F-70 | LED status: running dan alarm (pengganti `blink_led`) |
| F-71 | Provisioning sekali jalan: hostname, serial number, user admin web dengan password awal yang wajib diganti, SSH host key (pengganti `check_hostname`) |
| F-72 | Migrasi config dan data dari MariaDB 10.5 lama lewat script satu kali |

## 7. Kebutuhan non-fungsional

| ID | Kebutuhan |
| --- | --- |
| N-01 | Jalan di Orange Pi Zero 3 RAM 1 GB; total RAM aplikasi dan MariaDB di bawah 350 MB saat normal (dinaikkan dari 300 MB, keputusan pengguna 16 Des 2026) |
| N-02 | Root filesystem read-only; semua tulisan di partisi data |
| N-03 | Service yang gagal di-restart systemd dalam hitungan detik; kernel hang ditangani watchdog |
| N-04 | Semua koneksi keluar punya timeout; tidak ada loop tanpa batas |
| N-05 | Tidak ada perintah shell yang dibangun dari input pengguna |
| N-06 | Web tanpa sudo; aksi hardware lewat service dengan permission terbatas |
| N-07 | Password web bcrypt, password awal sama untuk semua unit dan wajib diganti saat login pertama; SSH root dan password login tetap diizinkan (keputusan 15 Des 2026) dengan batas percobaan; firewall nftables |
| N-08 | Log persisten dengan batas ukuran, tetap ada setelah reboot |
| N-09 | Clean code: komentar seminimal mungkin, nama dan struktur yang menjelaskan maksud |
| N-10 | Driver bisa diuji di laptop dengan data recording dari test bench |

## 8. Keterkaitan 21 issue

| Issue | Dijawab oleh |
| --- | --- |
| 1, 2 power cut dan 48 V | F-40, F-41, F-42 |
| 3 check_mem, 9 RAM | N-01, N-03 |
| 4 watchdog | N-03 |
| 5 port serial, 6 buffer | Driver dengan context manager dan batas panjang baca |
| 7 loop SMS, 8 timeout | N-04 |
| 10 online dari ping | F-23 |
| 11, 12 permission dan sudo | N-06 |
| 13 command injection | N-05 |
| 14 default password | N-07 |
| 15 frp tanpa token | F-51 |
| 16 MQTT tanpa TLS | F-20 |
| 17 cron | N-03 |
| 18 log hilang | N-08, F-43 |
| 19 jam | RTC DS3231 dan chrony |
| 20 service tidak terpakai | Image minimal |
| 21 tanpa git | PLAN.md tahap 1 |

## 9. Ukuran keberhasilan

- Full testing berhari-hari tanpa reboot yang tidak tercatat alasannya.
- Cabut power berulang (minimal 100 kali) tanpa microSD atau database rusak.
- Nilai BMS, rectifier, dan sensor sama dengan recording software lama.
- Data selama offline terkirim lengkap ke NMS setelah online lagi.
- Orange Pi selalu kembali berjalan setelah 48 V kembali.
