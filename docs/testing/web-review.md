# Review web (W-16 sampai W-19)

15 Desember 2026. Dijalankan di laptop dengan server dev (`create_app` + data seed di MariaDB test) dan browser pane, plus `tests/db/test_web.py` (29 test).

## W-16 Mobile

| Cek | Hasil |
| --- | --- |
| Scroll horizontal halaman di 375 px | Tidak ada di 14 halaman (dashboard, BMS, rectifier, sensor, alarm, data log, event log, 4 tab config, device, user, system); tabel lebar bergulir di dalam `.table-wrap` |
| Menu | Tombol `Menu` membuka dan menutup navigasi, `aria-expanded` berubah; `Tema` dan `Keluar` ada di menu |
| Target sentuh | Semua link, tombol, dan input yang terlihat minimal 44 px |

## W-17 Teks UI

Hanya label, nilai dan satuan, status, action, state, dan error field. Tidak ada paragraf, tooltip, atau teks bantuan. Action menyebut objeknya (`Simpan config`, `Reboot perangkat`, `Buka remote 30 menit`, `Hapus BMS ZTT 2`). Tidak ada em dash (dicek otomatis di test semua halaman).

## W-18 Accessibility

| Cek | Hasil |
| --- | --- |
| Keyboard | Skip link `Ke konten`, urutan Tab mengikuti tampilan, dialog konfirmasi fokus ke `Batal` dan tertutup dengan Escape |
| Focus | `:focus-visible` 2 px `--primary` offset 2 px, tidak pernah dihapus |
| Label | Setiap field punya `<label>` terlihat; input di tabel punya `aria-label` yang menyebut device atau user; error field terhubung lewat `aria-describedby` dan `aria-invalid` |
| Dokumen | `lang="id"`, `<title>` unik per halaman, landmark `header`, `nav`, `main`, satu `h1` per halaman |
| Status | Selalu bentuk SVG (lingkaran, segitiga, kotak) plus teks; titik di luar threshold pada grafik berbentuk kotak |
| Kontras | Semua token dari DESIGN.md bagian 4 (sudah diukur AA); komponen tidak memakai hex langsung |
| Motion | Hanya transisi 150 ms dan sorotan readout 600 ms; mati di `prefers-reduced-motion` |
| Tema | Light dan dark lengkap di semua halaman, pilihan tersimpan di cookie dan dirender server (tanpa kedip) |

## W-19 Security

| Cek | Hasil | Bukti |
| --- | --- | --- |
| Login | Password bcrypt; pesan sama untuk user salah dan password salah; 5 gagal dalam 60 detik per IP → 429 | `test_wrong_password_and_lockout` |
| Session | Cookie HMAC-SHA256 bertanda tangan, `HttpOnly`, `SameSite=Strict`, kedaluwarsa 12 jam; user nonaktif langsung tertolak | `test_pages_require_login`, `test_logout` |
| CSRF | Token per session di semua form POST; tanpa token → 403, tidak ada perubahan data | `test_csrf_is_required` |
| Role | Viewer hanya baca; operator config dan system; admin user | `test_viewer_cannot_change_or_see_users` |
| Validasi | Semua input dicek server (rentang angka, panjang, pola topic, brand device yang didukung) | `test_config_save_and_validation`, `test_device_add_update_delete` |
| Shell dan sudo | Web tidak menjalankan shell; aksi hardware lewat tabel `command`; satu-satunya proses yang dijalankan web adalah `systemctl is-active` dengan argumen tetap | `src/upms/web/system.py` |
| Database | Akun `upms_web` dengan GRANT per tabel (`tools/db_bootstrap.py`) | `test_db_bootstrap.py` |

| Header | CSP `self` tanpa inline script atau style, `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: same-origin`; tidak ada pelanggaran CSP di console saat click-through | `test_security_headers` |

Belum dicek: uji di Orange Pi.
