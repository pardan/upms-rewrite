# Protokol perintah DMT (S-11)

Hasil analisis statis binary `remotectl_sub` dan `remotectl_site` (aarch64, tidak di-strip) yang diambil read-only dari `backup-opi/opi-zero3-UPMS-996.img` (partisi ext4 offset 4 MiB, `/home/spms/app/`, tanggal file 3 Des 2025). Tidak ada source; isi di bawah berasal dari strings, tabel simbol, dan disassembly `parse_mqtt_cmd`, `main`, `get_http_remote_command`, `send_mqtt_remote_status`.

## Kanal

| Kanal | Program | Detail |
| --- | --- | --- |
| MQTT perintah | `remotectl_sub` | `mosquitto_sub -C 1 -h 103.82.242.39 -p 1883 -u spms -q 2 -t dmt/spms/site/<web port>`; satu pesan per pemanggilan, lalu diulang |
| MQTT status | keduanya | `mosquitto_pub -t dmt/spms/remote_status`, QoS 0 |
| MQTT parameter | keduanya | `send_mqtt_parameter`, default topic `dmt/spms/parameter` |
| HTTP perintah | `remotectl_site` | `curl -m 2 -X POST http://103.82.242.39/trap_remotectl_command.php -d "port=<web port>"`; balasan teks dicari dengan `strstr` untuk `remote`, `connect`, `disconnect`, `duration` lalu angka |
| HTTP status | keduanya | `trap_remotectl_status.php` dengan `port`, `remote`, `duration`, `status` |

`<web port>` = `port_web` (19000) + 3 digit SN (struct offset 0x120, sama dengan yang dicetak sebagai `web_remote_port`). Untuk UPMS-996: `dmt/spms/site/19765`.

## Format perintah MQTT

Parser jsmn; objek JSON datar. Setiap kunci dicocokkan dengan `jsoneq`, nilainya diambil sebagai teks token berikutnya (`%.*s`), jadi nilai harus string atau angka, bukan array.

| Kunci | Nilai | Arti |
| --- | --- | --- |
| `set` | `"reboot"` | Reboot board (`system("reboot")` setelah jeda) |
| `remote` | `"connect"` / `"disconnect"` | Buka atau tutup tunnel frp |
| `duration` | angka (menit) | Lama tunnel untuk `connect` (`atoi`) |
| `ipserver` | string | Alamat server frp untuk koneksi ini |
| `portserver` | angka | Port server frp |
| `get` | `"parameter"` | Kirim data parameter ke broker |
| `user`, `password`, `host`, `topic`, `port` | string / angka | Broker tujuan untuk `get parameter` |
| `server` | `"saved"` | Simpan `ipserver`/`portserver` sebagai config permanen |
| `get_array`, `remote_array` | array | Hanya dicetak ke log, tidak dipakai |

Contoh:

```
{"set": "reboot"}
{"remote": "connect", "duration": 30}
{"remote": "disconnect"}
{"get": "parameter"}
```

Binary juga berisi teks `{"set": ["reboot",2], "remote": ["disconnect",30]}`. Dengan parser di atas bentuk array ini tidak cocok dengan `"reboot"`/`"connect"`, jadi diduga sisa contoh lama.

Setelah parsing, `main` menulis `connect#<menit>#<ipserver>#<portserver>#` atau `disconnect#<menit>#` ke `/dev/shm/remote/remote_conf` dan `/dev/shm/remote/command_remote_connection` (dengan `system("echo ...")`); `check_remote_command_from_server` membaca file itu dan menjalankan `site_remote` (frpc) dengan config `/tmp/<nama>.ini` berisi `[ssh<port>]` dan `[web<port>]`.

## Format status

```
{"port": <web port>, "remote": "connect"|"disconnect", "duration": <menit>, "status": "online"|"offline"}
```

## Keputusan untuk `upms-remote`

| Hal | Software lama | Software baru | Alasan |
| --- | --- | --- | --- |
| `set: reboot` | Reboot langsung | Masuk tabel `command`, dieksekusi `upms-power` | Satu pintu untuk aksi berisiko |
| `remote: connect` + `duration` | Durasi bebas | 1 sampai 120 menit; tanpa `duration` dipakai 30 | Batas atas mencegah tunnel terbuka lama |
| `ipserver`, `portserver`, `server: saved` | Server frp diganti dari pesan | Diabaikan; server frp hanya dari `upms.toml` | Pesan tanpa autentikasi tidak boleh membelokkan tunnel SSH ke server lain |
| `get: parameter` dengan `host`/`user`/`password`/`topic` | Kirim ke broker mana pun yang disebut pesan | Kirim payload NMS ke `dmt/spms/parameter` di broker DMT saja; field broker diabaikan | Mencegah data dan credential terkirim ke broker asing |
| HTTP polling `trap_remotectl_command.php` | Dipakai `remotectl_site` | Tidak dibuat | Jalur MQTT sudah cukup; balasan HTTP tidak berstruktur |
| Status | `online` / `offline` | Sama | Kompatibel dengan server DMT |
