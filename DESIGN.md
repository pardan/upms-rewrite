# DESIGN: UPMS Web

Versi 0.1, 15 Desember 2026. Arah desain untuk `upms-web`. Dipakai bersama aturan antislop dan PRD F-60 sampai F-64.

## 1. Design Read

Reading this as: web lokal untuk monitoring dan konfigurasi perangkat di kabinet telekomunikasi, untuk teknisi yang membukanya dari laptop atau ponsel di site, dalam gaya instrument panel yang tenang dan padat data.

Dial: ENERGY 1 / RHYTHM 2 / MOTION 1

| Dial | Nilai | Alasan |
| --- | --- | --- |
| ENERGY | 1 | Alat kerja, bukan halaman promosi; teknisi butuh membaca angka, bukan disapa |
| RHYTHM | 2 | Dashboard, tabel, form, dan grafik punya komposisi berbeda; di dalam tiap jenis halaman susunannya konsisten |
| MOTION | 1 | Hanya hover, focus, dan sorotan singkat saat nilai berubah |

## 2. Identitas

- **Motif: readout panel meter.** Setiap nilai pengukuran tampil seperti angka di panel meter: angka besar dengan digit tabular, satuan lebih kecil dan redup di sebelahnya, label kecil di atasnya. Motif ini dipakai di dashboard, halaman device, dan detail alarm.
- **Satu accent: oranye Starcom**, khusus untuk keadaan yang sedang menunggu tindakan manusia: perubahan config yang belum disimpan dan remote access yang sedang terbuka. Tidak dipakai untuk dekorasi atau status alarm.
- **Warna utama: navy Starcom** untuk elemen interaktif utama dan identitas.
- **Status selalu dengan bentuk dan teks**, tidak hanya warna: normal lingkaran, warning segitiga, alarm kotak.
- **Logo:** belum ada aset. Tampil sebagai teks `UPMS` dengan placeholder `[LOGO]` sampai aset resmi tersedia.

## 3. Aturan teks di UI

Tidak ada teks penjelasan. Teks yang boleh muncul hanya:

| Jenis | Contoh |
| --- | --- |
| Label | `Tegangan pack`, `Signal`, `Interval polling` |
| Nilai dan satuan | `53.2 V`, `-71 dBm`, `120 s` |
| Status | `Normal`, `Warning`, `Alarm`, `Online`, `Offline` |
| Action | `Simpan config`, `Reboot perangkat`, `Buka remote 30 menit`, `Export CSV` |
| State | `Tidak ada data`, `Memuat`, `Gagal memuat`, `Data terakhir 14:02:10` |
| Error field | `Wajib diisi`, `Harus 1 sampai 3600` |

- Bahasa: kata umum dalam bahasa Indonesia; istilah teknis tetap bahasa Inggris (SOC, SOH, Rectifier, Modem, Signal, Uptime, Remote, Reboot).
- Tidak ada paragraf, tooltip penjelasan, subjudul deskriptif, atau teks bantuan di bawah field.
- Action selalu menyebut objeknya. Tidak ada tombol `OK`, `Submit`, atau `Lanjut`.
- Tidak ada em dash.
- Tidak ada angka contoh yang terlihat seperti data asli di mockup atau template; gunakan data dari perangkat atau `[REAL DATA]`.

## 4. Warna

Palet inti: navy dan netral. Accent: oranye. Warna status dipakai hanya untuk status.

### Light (default)

| Token | Hex | Pemakaian | Kontras |
| --- | --- | --- | --- |
| `--bg` | `#F4F5F7` | Latar halaman | |
| `--surface` | `#FFFFFF` | Panel, tabel, form | |
| `--border` | `#D5D9E0` | Garis 1px antar panel dan baris | |
| `--text` | `#17203A` | Teks utama, angka readout | 14.76 di `--bg` |
| `--text-muted` | `#5A647A` | Label, satuan, timestamp | 5.93 di `--surface`, 5.44 di `--bg` |
| `--primary` | `#232581` | Tombol utama, link, focus ring | 12.70 di `--surface` |
| `--on-primary` | `#FFFFFF` | Teks di atas `--primary` | 12.70 |
| `--accent` | `#E88927` | Indikator perubahan belum disimpan, remote aktif | |
| `--on-accent` | `#17203A` | Teks di atas `--accent` | 6.16 |
| `--ok` / `--ok-bg` | `#1F7A4D` / `#E6F4EC` | Status normal | 4.69 |
| `--warn` / `--warn-bg` | `#A15C00` / `#FDF1DE` | Status warning | 4.65 |
| `--alarm` / `--alarm-bg` | `#B42318` / `#FDE8E6` | Status alarm | 5.59 |

### Dark

| Token | Hex | Kontras |
| --- | --- | --- |
| `--bg` | `#0F1424` | |
| `--surface` | `#171D30` | |
| `--border` | `#2C3550` | |
| `--text` | `#E8EBF2` | 15.36 di `--bg` |
| `--text-muted` | `#9AA3B8` | 6.62 di `--surface` |
| `--primary` | `#A9ABF5` | 7.83 di `--surface` |
| `--on-primary` | `#0F1424` | 8.58 |
| `--accent` | `#F0A050` | |
| `--on-accent` | `#0F1424` | 8.60 |
| `--ok` / `--ok-bg` | `#5FD39A` / `#16302A` | 7.56 |
| `--warn` / `--warn-bg` | `#F5BC5E` / `#352A16` | 8.19 |
| `--alarm` / `--alarm-bg` | `#FF8A80` / `#3A1A1C` | 6.84 |

Semua kontras di atas diukur dengan WCAG checker dan lolos AA untuk teks normal.

### Tema

- Default light: teknisi sering membuka web di site dengan cahaya terang.
- Toggle light/dark di top bar, pilihan disimpan di cookie. Kedua mode wajib lengkap dan diuji.
- Komponen hanya memakai token, tidak ada hex langsung di template atau CSS komponen.

## 5. Typography

| Peran | Font | Ukuran | Alasan |
| --- | --- | --- | --- |
| UI dan teks | IBM Plex Sans | 14 px tabel, 15 px form, 16 px body di mobile | Dirancang untuk antarmuka teknik; huruf `I`, `l`, `1` dan `0`, `O` mudah dibedakan untuk serial number dan IP |
| Readout dan angka tabel | IBM Plex Mono, digit tabular | Readout 28 px, tabel 14 px | Digit sama lebar sehingga nilai yang terus berubah tidak bergeser; satu keluarga dengan Plex Sans |
| Judul halaman | IBM Plex Sans 600 | 20 px | Cukup untuk satu fokus per halaman tanpa mengambil ruang data |

- Font di-host lokal (`static/fonts/`), tidak dari CDN, karena perangkat sering offline. Lisensi SIL Open Font License.
- Monospace hanya untuk angka, IP, serial number, dan log; tidak untuk judul.
- Tidak ada label uppercase dengan letter-spacing lebar.
- Line-height 1.5 untuk teks, 1.2 untuk readout.

## 6. Spacing, radius, garis

| Token | Nilai |
| --- | --- |
| Spacing | 4, 8, 12, 16, 24, 32 px |
| Gap antar panel | 16 px desktop, 12 px mobile |
| Padding panel | 16 px |
| Tinggi baris tabel | 40 px |
| Radius | 4 px untuk tombol, input, chip; 6 px untuk panel |
| Garis | 1px `--border` |
| Shadow | Tidak ada, kecuali dialog konfirmasi (menandai lapisan di atas halaman) |

Alasan: kabinet dan panel perangkat bersudut tegas; radius kecil dan garis tipis menjaga kepadatan data tanpa terasa kaku.

## 7. Layout

- App shell: top bar, sidebar, area konten.
- **Top bar:** `UPMS` dan nama site, serial number, status link (`Online`/`Offline` dengan bentuk status), jumlah alarm aktif, jam perangkat, indikator remote aktif (accent), toggle tema, nama user dan `Keluar`.
- **Sidebar:** navigasi teks tanpa ikon. Halaman aktif ditandai latar `--bg` dan teks tebal. Tidak ada garis warna di tepi kiri.
- **Konten:** lebar maksimal 1280 px, grid 12 kolom di desktop.
- **Breakpoint:** di bawah 768 px sidebar menjadi menu yang dibuka dari top bar; top bar menampilkan site, status link, dan alarm saja.
- Satu fokus per halaman: di dashboard fokusnya status alarm dan link, di halaman device fokusnya readout utama.

## 8. Komponen

| Komponen | Spesifikasi |
| --- | --- |
| Readout | Label 13 px `--text-muted`; angka Plex Mono 28 px `--text`; satuan 15 px `--text-muted`; status di kanan atas |
| Status chip | Bentuk SVG (lingkaran, segitiga, kotak) dan teks; latar `--ok-bg`/`--warn-bg`/`--alarm-bg`; radius 4 px |
| Tabel | Header sticky, baris 40 px, angka rata kanan dengan digit tabular, zebra tidak dipakai (garis 1px cukup) |
| Tombol utama | `--primary`, teks `--on-primary`, tinggi 40 px (44 px di layar sentuh) |
| Tombol sekunder | Garis 1px `--border`, teks `--text` |
| Tombol berisiko | Reboot, hapus user: membuka dialog konfirmasi yang menyebut aksi dan targetnya |
| Input | Label terlihat di atas field, tinggi 40 px, error di bawah field dengan warna `--alarm` dan ikon segitiga |
| Tabs | Untuk sub-bagian Config; tab aktif bergaris bawah 2px `--primary` |
| Dialog | Untuk konfirmasi saja; bisa ditutup dengan Escape; focus berpindah ke tombol batal |
| Banner perubahan | Bar `--accent` di atas form saat ada perubahan belum disimpan, berisi `Simpan config` dan `Batalkan perubahan` |

- Ikon hanya untuk bentuk status. Navigasi dan tombol memakai teks.
- `cursor: pointer` untuk semua elemen interaktif; `not-allowed` untuk yang disabled.
- Hover, active, focus, dan disabled berbeda selain lewat warna (garis, ketebalan, opacity).

## 9. State

| State | Tampilan |
| --- | --- |
| Memuat | Teks `Memuat` di area data; ukuran area tetap agar layout tidak bergeser |
| Kosong | `Tidak ada data` di tengah area |
| Gagal | `Gagal memuat` dan tombol `Muat ulang` |
| Data basi | Bila data lebih tua dari 3 kali interval polling: readout redup dan label `Data terakhir HH:MM:SS` |
| Offline | Top bar menampilkan `Offline` dengan bentuk warning; halaman tetap bisa dipakai karena web berjalan lokal |
| Device tidak merespons | Readout `Tidak merespons` dengan status alarm |

## 10. Motion

- Hover dan focus: transisi 150 ms.
- Nilai readout berubah: latar disorot singkat 600 ms agar perubahan terlihat.
- Tidak ada animasi masuk, scroll reveal, atau loading spinner berputar terus.
- Semua motion berhenti di `prefers-reduced-motion: reduce`.

## 11. Grafik

- Line chart untuk tren tegangan, arus, suhu, kelembapan, dan SOC di halaman Data log.
- Threshold sebagai garis putus-putus berlabel; titik alarm ditandai bentuk kotak, tidak hanya warna.
- Lebih dari 1.000 titik: render canvas dengan downsampling.
- Selalu ada tabel data di bawah grafik sebagai fallback yang bisa dibaca keyboard dan screen reader.
- Grafik SVG dibuat di server (downsampling min/max sampai 600 titik), tanpa library chart.

## 12. Halaman

| Halaman | Isi |
| --- | --- |
| Login | Field username dan password, tombol `Masuk`, pesan `Username atau password salah` |
| Dashboard | Alarm aktif, status link dan modem, readout utama (tegangan DC, arus beban, SOC, suhu), status DI, waktu kirim terakhir ke NMS |
| BMS | Readout per pack, tabel tegangan sel dan suhu, status komunikasi |
| Rectifier | Readout output, tabel modul, alarm rectifier |
| Sensor dan DI | Suhu, kelembapan, status pintu, baterai dicuri, 48 V |
| Alarm | Tabel alarm aktif dan riwayat, filter waktu dan device |
| Data log | Grafik tren, tabel data, filter waktu dan device, `Export CSV` |
| Event log | Tabel event (reboot, reset modem, remote, safe state) dengan waktu dan alasan |
| Config | Tabs: MQTT, Network, Site, Threshold, Device (Waktu dan Remote tidak dibuat karena belum ada setting yang bisa diubah dari web untuk keduanya) |
| User | Tabel user, tambah dan ubah user, role |
| System | Status service, versi software, `Reboot perangkat`, status remote dengan `Buka remote 30 menit` dan `Tutup remote` |

Hanya halaman yang benar-benar ada yang masuk sidebar.

## 13. Accessibility

- Semua kontrol bisa dipakai dengan keyboard: Tab, Shift+Tab, Enter, Space, Escape.
- Focus ring 2 px `--primary` dengan offset 2 px; tidak pernah dihapus.
- `<html lang="id">`, `<title>` unik per halaman, landmark `header`, `nav`, `main`, satu `h1` per halaman.
- Setiap field punya `<label>` terlihat; tombol hanya-ikon tidak dipakai.
- Target sentuh minimal 44 px di layar sentuh.
- Tidak ada `user-scalable=no`.
- Status, alarm, dan threshold tidak pernah hanya dibedakan warna.

## 14. Alasan keputusan

| Keputusan | Alasan |
| --- | --- |
| Navy dan oranye | Warna Starcom; navy tenang untuk alat kerja, oranye cukup kuat untuk satu accent |
| Light default | Dipakai di site dengan cahaya terang |
| IBM Plex Sans dan Mono | Karakter teknik, angka dan huruf mudah dibedakan, digit tabular |
| Readout panel meter | Mengikuti cara teknisi membaca alat ukur; menjadi identitas visual |
| Sidebar teks tanpa ikon | Label jelas lebih cepat dibaca daripada ikon generik |
| Radius kecil, garis tipis, tanpa shadow | Kepadatan data tanpa kesan melayang |
| Tanpa animasi masuk | Tidak membantu membaca data |
| Status dengan bentuk | Tetap terbaca bagi pengguna buta warna dan di layar yang silau |
