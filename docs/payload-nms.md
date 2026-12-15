# Payload MQTT ke NMS Mitratel (S-10)

Acuan perilaku dari source C legacy, untuk rewrite Python. Software baru harus menghasilkan payload dengan struktur yang identik.

Konvensi sitasi: path relatif ke `legacy/`. `upms/…` = `legacy/home-work/upms/…` (source persis binary `upms` yang berjalan), `upms_new/…` = `legacy/home-work/upms_new/…` (source `upms_mqtt` dan `upms_network`), `dump` = `legacy/upms-db-dump.sql`, `sys` = `legacy/system-scripts-crontab.txt`.

## 1. Alur

| Tahap | Proses | File | Sumber |
| --- | --- | --- | --- |
| 1 | `upms` menyusun array `data` (tanpa kurung `[ ]`) | `/dev/shm/parameter_json.mon` | `upms/upms_file.c:1883-2022` |
| 2 | `upms` membungkus dengan `ts` dan `host` | `/dev/shm/mqtt_data_json.mon` | `upms/upms_file.c:2025-2039` |
| 3 | `upms_mqtt` membaca file tahap 2 dan menjalankan `mosquitto_pub` lewat `popen` | `/dev/shm/mqtt_cmd_publish.mon` (salinan perintah lengkap) | `upms_new/upms_mqtt.c:75-88`, `upms_new/misc.c:255-280` |

- Tahap 1-2 dijalankan saat start (`upms/upms_main.c:922`) lalu tiap 10 detik (`upms/upms_main.c:1000-1011`). Nilai `ts` diambil saat file dibuat, bukan saat publish.
- `upms_mqtt` tidak menyusun JSON sendiri; kode penyusun di `mqtt_send_json_file` dikomentari (`upms_new/upms_mqtt.c:56-74`). Kalau `upms` mati, `upms_mqtt` tetap mengirim isi file terakhir, termasuk `ts` yang lama.
- `read_from_file` memakai satu `fgets`: hanya baris pertama yang terbaca, dan fungsi selalu mengembalikan 1 kalau file bisa dibuka (`upms_new/misc.c:399-413`). File kosong (sedang ditulis ulang oleh `upms`, `upms_new/misc.c:364-380` mode `w+`) tetap dikirim sebagai payload kosong.
- Buffer perintah 6000 byte (`upms_new/upms_mqtt.c:51`). Perkiraan payload maksimum (77 entry, 3 modul, 3 pack BMS) sekitar 5,0 KB; sisa ruang kurang dari 1 KB.

## 2. Cara kirim

| Aspek | Nilai | Sumber |
| --- | --- | --- |
| Klien | CLI `mosquitto_pub`, bukan library | `upms_new/upms_mqtt.c:76` |
| Perintah | `mosquitto_pub -d -h <ip_server> -p <mqtt_port> -u <mqtt_user> -P <mqtt_password> -t <mqtt_data_topic> -m '<payload>'` | `upms_new/upms_mqtt.c:76-82` |
| TLS | Tidak ada opsi TLS (`--cafile`, `--capath`, `--insecure`). Tanpa opsi itu `mosquitto_pub` memakai TCP polos walau port 8883 | `upms_new/upms_mqtt.c:76`; dokumentasi Mosquitto: TLS aktif lewat `--cafile`/`--capath` |
| QoS | 0 (tidak ada `-q`, default `mosquitto_pub`) | `upms_new/upms_mqtt.c:76` |
| Retain | Tidak (tidak ada `-r`) | `upms_new/upms_mqtt.c:76` |
| Client id | Tidak diset (tidak ada `-i`); dibuat otomatis oleh `mosquitto_pub`, MQTT v3.1.1 → `mosq-<acak>` | `upms_new/upms_mqtt.c:76` |
| Kutip shell | Payload diapit `'…'`; tidak ada escaping. Nilai yang mengandung `'` merusak perintah | `upms_new/upms_mqtt.c:76,82` |
| Escaping JSON | Tidak ada; string (host, SN, brand) disisipkan mentah dengan `%s` | `upms/upms_file.c:1938,1977,1996,1998,2029` |
| Deteksi sukses | Output stdout mengandung `sending PUBLISH` (dari `-d`) | `upms_new/upms_mqtt.c:89-96` |
| Timeout | Tidak ada; `popen` menunggu `mosquitto_pub` selesai | `upms_new/misc.c:262-279` |
| Credential di command line | Ya, terlihat di `ps` dan disimpan di `/dev/shm/mqtt_cmd_publish.mon`, yang bisa dibaca lewat web `datamqtt_pub.php` | `upms_new/upms_mqtt.c:83`, `web/datamqtt_pub.php:4,21` |

## 3. Broker, topic, credential

`db_get_network_config` menjalankan `SELECT * FROM network` dan mengambil baris pertama berdasarkan indeks kolom (`upms_new/upms_db.c:73-93`; sama di `upms/upms_db.c:73-93`).

| Field C | Kolom `network` | Indeks | Nilai di dump | Dipakai |
| --- | --- | --- | --- | --- |
| `ipServer` | `ip_server` | 3 | `mqtt-nms.mitratel.co.id` | `-h` |
| `mqtt_user` | `mqtt_user` | 4 | `hariff` | `-u` |
| `mqtt_password` | `mqtt_password` | 5 | (ada, plaintext) | `-P` |
| `mqtt_data_topic` | `mqtt_data_topic` | 6 | `zabbix/hariff` | `-t` |
| `mqtt_alarm_topic` | `mqtt_alarm_topic` | 7 | `/alarm/parameter` | tidak dipakai |
| `host_id` | `host_id` | 8 | `PST-TEST001` | `"host"` di payload |
| `data_interval` | `data_interval` | 10 | `2` (menit) | interval kirim |
| `alarm_interval` | `alarm_interval` | 11 | `15` | tidak dibaca |
| `mqtt_port` | `mqtt_port` | 12 | `8883` | `-p` |

Sumber skema dan nilai: `dump:971-985`, `dump:995`.

- Tabel `config_network` (`dump:251-273`, isi `dump:283`: `mqtt-poc.mitratel.bangunindo.com`, user `kjs`, topic `zabbix/kjs`, host `KJS-TEST`) tidak dibaca oleh `db_get_network_config`.
- Web menulis ke tabel `network` (kolom `ip_server`, `host_id`, `mqtt_data_topic`, `mqtt_user`, `mqtt_password`, `mqtt_port`, `data_interval`): `web/application/controllers/config.php:440-450`, `web/application/models/config_model.php:219-231`. Interval diisi dalam menit (`web/application/views/v_Config_Network.php:177-178`).
- `upms_mqtt` membaca ulang tabel tiap menit (`upms_new/upms_mqtt.c:217`); `upms` membaca ulang tiap 30 detik untuk `host_id` (`upms/upms_main.c:1018-1021`).
- Tabel `config_mqtt_name` (`dump:224-240`) berisi daftar key dengan status Enable/Disable dan dibaca oleh `upms` (`upms/upms_main.c:908`), tetapi tidak dipakai saat menyusun payload; key di payload di-hardcode.

## 4. Jadwal kirim

| Pemicu | Perilaku | Sumber |
| --- | --- | --- |
| Start `upms_mqtt` | Tunggu 20 detik, kirim sekali | `upms_new/upms_mqtt.c:168-169` |
| Periodik | Hitung pergantian menit; kirim saat hitungan ≥ `data_interval`, lalu reset. Selaras dengan waktu start proses, bukan jam dinding | `upms_new/upms_mqtt.c:199-224` |
| Alarm | `upms` menulis `/dev/shm/thereIs_mqtt_alarm` saat status berubah. `upms_mqtt` mengecek tiap detik (loop 400 ms), menghapus file, lalu kirim langsung kalau detik < 40; kalau tidak, hitungan diset ke `data_interval` sehingga terkirim pada pergantian menit berikutnya. Setelah itu jeda 5 detik | `upms_new/upms_mqtt.c:175-197`, `upms/upms_main.c:365-370` |
| Perubahan yang memicu alarm | `di_alarm[0..2]`, `temp_alarm[0]`, `hum_alarm[0]`, `statusValue[0..11]` rectifier (tidak termasuk `monitor_system` dan `smu_comlost`) | `upms/upms_main.c:326-371` |
| Argumen `send` | `upms_mqtt send` kirim sekali lalu keluar | `upms_new/upms_mqtt.c:160-167` |
| Restart | `upms_mqtt` keluar setelah 1440 menit atau RAM bebas < 470 MB selama > 40 menit; cron `check_mqtt.sh` tiap menit menyalakan ulang | `upms_new/upms_mqtt.c:206,209-215`, `sys:25`, `sys:251-260` |

- Payload alarm bisa belum memuat status baru: JSON dibuat ulang hanya tiap 10 detik (`upms/upms_main.c:1000-1011`), sedangkan alarm dicek tiap 2 detik (`upms/upms_main.c:967-985`).
- `legacy/home-spms/config/mqtt_send_interval.conf` berisi `5`. Tidak ada source di `legacy/` yang membacanya; `upms_mqtt` memakai `network.data_interval`.

Status kirim yang ditulis `upms_mqtt`:

| File | Isi | Sumber |
| --- | --- | --- |
| `/dev/shm/mqtt_pub_status.log` | `HH:MM:SS OK` / `HH:MM:SS ERROR` | `upms_new/upms_mqtt.c:227-228,242-243` |
| `/dev/shm/upms_server/mqtt_status.mon` | `YYYYMMDDhhmmss OK` / `YYYYMMDDhhmmss ERROR <tak terdefinisi> \n` (`%d` tanpa argumen) | `upms_new/upms_mqtt.c:229-230,244-245` |
| `/dev/shm/upms_server/mqtt_send_status.txt` | `OK \n` / `ERROR <n> \n` | `upms_new/upms_mqtt.c:231,252-253` |
| `/home/spms/log/modem_network.log` | `MQTT: OK`, `MQTT: ERROR` (gagal ke-3), `RESET by MQTT Error !` (gagal ke-5, lalu di hitungan 65/300/600/1200 selama masih error) | `upms_new/upms_mqtt.c:232-236,246-261,265-282` |

## 5. Struktur payload

Bentuk persis (satu baris, tanpa newline):

```
{ "ts": <ts>, "host": "<host_id>", "data": [ <entry>,<entry>,…,<entry> ] }
```

| Bagian | Format | Tipe JSON | Sumber |
| --- | --- | --- | --- |
| Pembuka | `{ "ts": %s, "host": "%s", "data": [ ` (spasi setelah `{`, setelah `:` dan `,`, setelah `[`) | | `upms/upms_file.c:2029` |
| `ts` | `tv_sec * 1000000000` dari `CLOCK_REALTIME`, dicetak `%llu`. Epoch UTC dalam nanodetik, 9 digit terakhir selalu `000000000` | number (tanpa kutip) | `upms/upms_file.c:2025-2026` |
| `host` | `network.host_id` | string | `upms/upms_file.c:2029` |
| Entry | `{"key": "<key>", "val": "<val>"}` (tanpa spasi setelah `{`; spasi setelah `:` dan setelah `,` antara key dan val) | object | `upms/upms_file.c:1884-2014` |
| Pemisah entry | `,` tanpa spasi | | `upms/upms_file.c:1884-2014` |
| Penutup | ` ] }` | | `upms/upms_file.c:2037` |
| `val` | Selalu string, termasuk angka dan kode status | string | `upms/upms_file.c:1884-2014` |

Penyambungan koma: entry terakhir blok tetap (`smu_comlost`) tidak diberi koma; blok modul dan BMS menambah `,` di depan kalau karakter terakhir bukan koma (`upms/upms_file.c:1965,1975-1976,1991-1992`). Hasilnya JSON valid.

### 5.1 Key tetap (selalu ada, urutan ini)

| # | key | Variabel | Format | Unit / skala | Nilai saat data tidak ada | Sumber |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | `environment.data.temp_rack` | `sIO->temp[0]` | `%0.1f` | °C, register Modbus / 10 (`upms/upms_sensor.c:315`) | `-9999.0` setelah > 5 kali gagal baca berturut-turut (`upms/upms_sensor.c:387-399`); `0.0` sejak start sampai itu (`upms/upms_main.c:884`) | `upms/upms_file.c:1884` |
| 2 | `environment_alarm.data.temp_rack_status` | `sIO->temp_alarm[0]` | `%d` | 0 normal, 1 < min, 2 > max, 3 lost. Min/max dari `config_env` (20/50, `dump:213`) | `3` | `upms/upms_file.c:1886`, `upms/upms_sensor.c:320-342,392-395` |
| 3 | `environment.data.hum_rack` | `sIO->hum[0]` | `%0.1f` | %RH, register / 10 (`upms/upms_sensor.c:316`) | `-9999.0`, awalnya `0.0` | `upms/upms_file.c:1888` |
| 4 | `environment_alarm.data.hum_rack_status` | `sIO->hum_alarm[0]` | `%d` | 0/1/2/3 seperti #2, min/max 40/90 | `3` | `upms/upms_file.c:1890`, `upms/upms_sensor.c:347-369` |
| 5 | `digital_input.data.door_cabinet` | `sIO->di[0]` | `%d` | Level pin DI1 setelah invert. Kalau `diSource[0]==1` diambil dari SMU rectifier | `0` kalau DI disable | `upms/upms_file.c:1892`, `upms/upms_sensor.c:466-485`, `upms/upms_main.c:972-976` |
| 6 | `digital_input.data.door_cabinet_alarm` | `sIO->di_alarm[0]` | `%d` | 0 normal, 1 alarm | `0` kalau disable | `upms/upms_file.c:1894`, `upms/upms_sensor.c:472-484` |
| 7 | `digital_input.data.batt_stolen` | `sIO->di[1]` | `%d` | DI2, sama seperti #5 (`diSource[1]`) | `0` | `upms/upms_file.c:1896`, `upms/upms_main.c:978-982` |
| 8 | `digital_input.data.batt_stolen_alarm` | `sIO->di_alarm[1]` | `%d` | 0/1 | `0` | `upms/upms_file.c:1898` |
| 9 | `digital_input.data.v48` | `sIO->di[3]` | `%d` | `digitalRead(DI4_PIN)`, input +48V, tanpa invert | – | `upms/upms_file.c:1901`, `upms/upms_sensor.c:487` |
| 10 | `rectifier.data.bus_volt` | `value[DC_VBUS]` | `%0.2f` | V | `0.00` (SMU lost → `clear_rect_parameter`) | `upms/upms_file.c:1904`, `upms/upms_main.c:182-189` |
| 11 | `rectifier.data.rect_curr` | `value[DC_RECT_CURR]` | `%0.2f` | A | `0.00` | `upms/upms_file.c:1906` |
| 12 | `rectifier.data.batt_curr` | `value[DC_BATT_CURR]` | `%0.2f` | A | `0.00` | `upms/upms_file.c:1908` |
| 13 | `rectifier.data.load_curr` | `value[DC_LOAD_CURR]` | `%0.2f` | A | `0.00` | `upms/upms_file.c:1910` |
| 14 | `rectifier.data.load_consumption` | `value[DC_LOAD_ENERGY]` | `%0.2f` | Skala beda per brand (lihat 6) | `0.00` | `upms/upms_file.c:1914` |
| 15 | `rectifier.data.ac_curr` | `value[AC_TOTAL_CURR]` | `%0.1f` | A | `0.0` | `upms/upms_file.c:1917` |
| 16 | `rectifier.data.ac_volt` | `value[AC_VOLT]` | `%0.1f` | V | `0.0` | `upms/upms_file.c:1919` |
| 17 | `rectifier.data.ac_volt_lN`, `rectifier.data.ac_curr_lN` | `value[L1_AC_VOLT+i]`, `value[L1_AC_CURR+i]` | `%0.1f` | V, A. Berpasangan per fase (volt lalu curr), N = 1..3, hanya kalau `acInputExist[i] > 0` | `0.0`; setelah `clear_rect_parameter` ketiga fase muncul (`acInputExist=1`) | `upms/upms_file.c:1923-1933`, `upms/upms_main.c:181` |
| 18 | `rectifier.data.dc_power` | `value[DC_POWER]` | `%0.1f` | W | `0.0` | `upms/upms_file.c:1934` |
| 19 | `rectifier.data.ac_power` | `value[POWER_AC]` | `%0.1f` | W | `0.0` | `upms/upms_file.c:1936` |
| 20 | `rectifier.data.brand_rect` | `valueStr[BRAND]` | `%s` | `HUAWEI`, `ZTE`, `DELTA`, `MEGMEET` (huruf besar) | Brand config di-uppercase kalau tidak dikenal | `upms/upms_file.c:1938`, `upms/upms_main.c:372-420,184-187` |
| 21 | `rectifier_alarm.data.ac_fail` | `statusValue[AC_INPUT_STATUS]` | `%d` | 0 normal | `6` | `upms/upms_file.c:1940`, `upms/upms_main.c:251`, `upms/upms.h:337` |
| 22 | `rectifier_alarm.data.rect_fail` | `statusValue[RECT_FAIL_STATUS]` | `%d` | 0 normal | `3` | `upms/upms_file.c:1942`, `upms/upms.h:338` |
| 23 | `rectifier_alarm.data.rect_comlost` | `statusValue[RECT_COMM_STATUS]` | `%d` | 0 normal | `3` | `upms/upms_file.c:1944`, `upms/upms.h:339` |
| 24 | `rectifier_alarm.data.overload_status` | `statusValue[OVERLOAD_STATUS]` | `%d` | 0 normal | `3` | `upms/upms_file.c:1946`, `upms/upms.h:340` |
| 25 | `rectifier_alarm.data.load_fuse` | `statusValue[LOAD_FUSE_STATUS]` | `%d` | 0 normal | `2` | `upms/upms_file.c:1948`, `upms/upms.h:341` |
| 26 | `rectifier_alarm.data.batt_fuse` | `statusValue[BATT_FUSE_STATUS]` | `%d` | 0 normal | `2` | `upms/upms_file.c:1950`, `upms/upms.h:342` |
| 27 | `rectifier_alarm.data.float_volt` | `statusValue[FLOAT_VOLT_STATUS]` | `%d` | 0 normal | `4` | `upms/upms_file.c:1952`, `upms/upms.h:343` |
| 28 | `rectifier_alarm.data.load_volt` | `statusValue[LOAD_VOLT_STATUS]` | `%d` | 0 normal | `3` | `upms/upms_file.c:1954`, `upms/upms.h:344` |
| 29 | `rectifier_alarm.data.lvd1` | `statusValue[LVD1_STATUS]` | `%d` | – | `3` | `upms/upms_file.c:1956`, `upms/upms.h:345` |
| 30 | `rectifier_alarm.data.lvd2` | `statusValue[LVD2_STATUS]` | `%d` | – | `3` | `upms/upms_file.c:1958`, `upms/upms.h:345` |
| 31 | `rectifier_alarm.data.batt_chg_status` | `statusValue[BATT_CHARGE_STATUS]` | `%d` | – | `7` | `upms/upms_file.c:1960`, `upms/upms.h:346` |
| 32 | `rectifier_alarm.data.monitor_system` | `statusValue[DC_ABSENT_STATUS]` | `%d` | 0 normal, 1 DC Absent (SMU lost dan `v48`=1), 2 SMU ComLost (SMU lost dan `v48`=0). Nilai awal 10 (`upms/upms_main.c:926`) selalu ditimpa sebelum JSON berikutnya | – | `upms/upms_file.c:1963`, `upms/upms_main.c:423-459,1009-1010` |
| 33 | `rectifier_alarm.data.smu_comlost` | `statusValue[SMU_COMLOST_STATUS]` | `%d` | 0 OK, 1 lost | `1` | `upms/upms_file.c:1965`, `upms/upms_main.c:263`, `upms/upms_rect_huawei.c:1320,1350` |

Kode "tidak tersedia" (#21-31) diset oleh `clear_rect_parameter` saat SMU lost 3 kali berturut-turut atau brand salah config (`upms/upms_main.c:239-261`, `upms/upms_rect_huawei.c:1309-1316`). Arti kode selain 0 dan kode "tidak tersedia" tergantung driver brand.

### 5.2 Blok modul rectifier (0-3 modul)

Loop `i = 0..2`; muncul hanya kalau `rect_module_slot[i]` bernilai 1..254 (modul terdeteksi). Modul ke-4 dan seterusnya tidak pernah dikirim walau `config_mqtt_name` mendaftar `sn_rect4..6` (`dump:240`).

| key | Variabel | Format | Nilai default | Sumber |
| --- | --- | --- | --- | --- |
| `rectifier_module.data.sn_rect<i+1>` | `rect_module_sn[i]` | `%s` | `-` | `upms/upms_file.c:1977`, `upms/upms_main.c:226` |
| `rectifier_module.data.status_rect<i+1>` | `rect_module_statusValue[i]` | `%d` | `9` (N/A) | `upms/upms_file.c:1979`, `upms/upms_main.c:227`, `upms/upms.h:347` |

Kode status modul per brand: Huawei 0/1/7/8 atau nilai SNMP-1 (`upms/upms_rect_huawei.c:537-563`), Delta 0/1/3 (`upms/upms_rect_delta.c:689-710`), Megmeet nilai `fail` (`upms/upms_rect_megmeet.c:455`).

### 5.3 Blok BMS (1-3 pack)

Loop `i = 0..2`; pack muncul kalau `pack_exist[i]==1`. Kalau tidak ada pack yang terbaca sama sekali, pack 1 tetap dikirim dengan nilai kosong (`upms/upms_file.c:1984-1988`). Nomor pack mengikuti slot: kalau hanya pack 2 terbaca, yang muncul hanya `*_bms2`.

| key | Variabel | Format | Unit | Nilai saat pack lost / disable | Sumber |
| --- | --- | --- | --- | --- | --- |
| `battery_bank.data.com_bms<n>` | `value[i][BMS_COMLOST]` | `%0.0f` | 0 OK, 1 lost, 2 disable | `1` atau `2` | `upms/upms_file.c:1994`, `upms/upms_bms.c:2027,2041,2054,2066` |
| `battery_bank.data.sn_bms<n>` | `valueStr[i][BMS_SN]` | `%s` | – | `-` | `upms/upms_file.c:1996`, `upms/upms_main.c:304-308` |
| `battery_bank.data.brand_bms<n>` | `valueStr[i][BMS_BRAND]` | `%s` | `config_com_bms.brand` apa adanya (`ZTT`, `SHOTO`, …) | brand config; `Wrong Config` kalau brand tidak dikenal; `HUAWEI` kalau Huawei SMU lost dan `bms_state`=1 | `upms/upms_file.c:1998`, `upms/upms_main.c:298-303`, `upms/upms_bms.c:2019-2022`, `upms/upms_rect_huawei.c:1334` |
| `battery_bank.data.volt_bms<n>` | `valueStr[i][BMS_VOLT]` | per brand | V | `0` | `upms/upms_file.c:2000`, `upms/upms_main.c:309-313` |
| `battery_bank.data.curr_bms<n>` | `valueStr[i][BMS_CURR]` | per brand | A | `0` | `upms/upms_file.c:2002` |
| `battery_bank.data.rem_capacity_bms<n>` | `valueStr[i][BMS_REMAIN_CAP]` | `%0.0f` | mAh (Ah × 1000) | `0` | `upms/upms_file.c:2004`, `upms/upms_bms.c:2049-2050`, `dump:70` |
| `battery_bank.data.capacity_bms<n>` | `valueStr[i][BMS_FULL_CAP]` | `%0.0f` | mAh (Ah × 1000) | `0` | `upms/upms_file.c:2006`, `upms/upms_bms.c:2051-2052` |
| `battery_bank.data.soc_bms<n>` | `valueStr[i][BMS_SOC]` | per brand | % | `0` | `upms/upms_file.c:2008` |
| `battery_bank.data.soh_bms<n>` | `valueStr[i][BMS_SOH]` | per brand | % | `0` | `upms/upms_file.c:2010` |
| `battery_bank.data.amb_temp_bms<n>` | `valueStr[i][BMS_TEMP_AMBIENT]` | per brand | °C | `0` | `upms/upms_file.c:2012` |
| `battery_bank.data.mos_temp_bms<n>` | `valueStr[i][BMS_TEMP_MOS]` | per brand | °C | `0` | `upms/upms_file.c:2014` |

- Field BMS dikirim dari string yang sudah diformat driver (`valueStr`), bukan dari `value`. Nilai kosong adalah `"0"` tanpa desimal (`upms/upms_main.c:309-313`), bukan `-9999`.
- Pack dianggap lost setelah > 3 kali gagal baca (siklus 4 detik) (`upms/upms_bms.c:2032-2043`, `upms/upms_main.c:988-991`).
- `cycle` tidak dikirim (entry `brand_bms` kedua di akhir juga sudah dikomentari, `upms/upms_file.c:2016-2017`).

## 6. Perbedaan per brand

Rectifier (dipilih dari `config_com_rect.brand`, `dump:108-127`; isi dump `HUAWEI`):

| Hal | HUAWEI | ZTE | MEGMEET | DELTA | Sumber |
| --- | --- | --- | --- | --- | --- |
| Fase AC yang muncul | Fase dengan nilai SNMP ≠ 0x7FFFFFFF | Per fase dicek | Per fase dicek (volt dan curr) | Selalu L1-L3 (`acInputExist` tidak pernah diubah) | `upms/upms_rect_huawei.c:358-366`, `upms/upms_rect_zte.c:1461-1507`, `upms/upms_rect_megmeet.c:245-277` |
| `load_consumption` | Nilai SNMP mentah | SNMP / 10000 | Nilai SNMP mentah | SNMP / 1000 | `upms/upms_rect_huawei.c:897`, `upms/upms_rect_zte.c:1631`, `upms/upms_rect_megmeet.c:205`, `upms/upms_rect_delta.c:589` |
| `ac_power` | SNMP; fallback `ac_curr × volt × 0.98` | SNMP / 10 | – | `dc_power` + acak 10,5-15,5 (nilai sintetis); `ac_curr` = `ac_power / ac_volt` | `upms/upms_rect_huawei.c:437-443`, `upms/upms_rect_zte.c:1562-1563`, `upms/upms_rect_delta.c:509-514` |
| `dc_power` | Total modul → distribusi → `rect_curr × bus_volt` | – | Sama seperti Huawei plus koreksi arus baterai | SNMP | `upms/upms_rect_huawei.c:871-873`, `upms/upms_rect_megmeet.c:975-990`, `upms/upms_rect_delta.c:351` |

Format string BMS per driver (`config_com_bms.brand`, `dump:81-97`; isi dump tiga pack `ZTT`):

| Brand | volt | curr | soc | soh | amb_temp | mos_temp | Sumber |
| --- | --- | --- | --- | --- | --- | --- | --- |
| ZTT (protokol v1) | `%0.2f` | `%0.2f` | `%0.1f` | `%0.1f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:745-794` |
| ZTT (fallback v3, kalau v1 memberi volt/kapasitas 0) | `%0.2f` | `%0.1f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:518-593,870-886` |
| SHOTO, ABC (keduanya `read_bms_shoto`) | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:351-412,2000-2008` |
| MATRIX | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:954-985` |
| EXICOM | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:1145-1171` |
| SACREDSUN | `%0.2f` | `%0.2f` | `%0.1f` | `%0.1f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:1439-1498` |
| RITAR | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:1561-1595` |
| SUNWODA | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:1644-1674` |
| ZTE | `%0.2f` | `%0.2f` | `%0.0f` | `%0.0f` | `%0.1f` | `%0.1f` | `upms/upms_bms.c:1707-1735` |
| NARADA | stub, selalu lost | | | | | | `upms/upms_bms.c:1862-1866` |

## 7. `upms_create_json.c` (upms_new vs upms_abc)

- Kedua file identik (diff kosong, 86 baris). Isinya bukan program: header `#include` lalu contoh perintah `mosquitto_pub` mentah ke `mqtt-nms.mitratel.co.id:8883`, topic `zabbix/kjs`, host `KJS-SUL348`, credential plaintext (`upms_new/upms_create_json.c:26-76`).
- Bentuk sama dengan builder sekarang (`ts` nanodetik tanpa kutip, `host`, array `data` berisi `{"key","val"}`), tetapi versi lama:

| Beda | Contoh lama | Builder sekarang |
| --- | --- | --- |
| Key yang belum ada | tanpa `v48`, `load_consumption`, `monitor_system`, `smu_comlost` | ada (ditambahkan 28-02-2025, `upms/upms_file.c:1900,1913,1962`) |
| `brand_rect` | `Huawei` | `HUAWEI` |
| `brand_bms1` | `Lithium ZTT`, muncul dua kali (setelah `sn_bms1` dan di akhir) | brand config, sekali |
| `capacity_bms1` | `107270.0` | `%0.0f` |
| Posisi `-d` | di akhir perintah | setelah `mosquitto_pub` |

Sumber: `upms_new/upms_create_json.c:26-76`.

## 8. Contoh payload (REKONSTRUKSI dari kode, bukan hasil capture)

Asumsi: config sesuai dump (host `PST-TEST001`, rectifier `HUAWEI`, BMS 3 pack `ZTT` enable), kondisi test bench tanpa perangkat: SMU Huawei lost, sensor TH lost, ketiga pack BMS lost, DI1/DI2/DI4 = 0, `ts` = 15 Des 2026 00:00:00 UTC. Hasil: 49 entry, 2684 byte, lolos `json.loads`.

Perintah (password disensor):

```
mosquitto_pub -d -h mqtt-nms.mitratel.co.id -p 8883 -u hariff -P <mqtt_password> -t zabbix/hariff -m '<payload>'
```

Payload persis (satu baris):

```
{ "ts": 1797292800000000000, "host": "PST-TEST001", "data": [ {"key": "environment.data.temp_rack", "val": "-9999.0"},{"key": "environment_alarm.data.temp_rack_status", "val": "3"},{"key": "environment.data.hum_rack", "val": "-9999.0"},{"key": "environment_alarm.data.hum_rack_status", "val": "3"},{"key": "digital_input.data.door_cabinet", "val": "0"},{"key": "digital_input.data.door_cabinet_alarm", "val": "0"},{"key": "digital_input.data.batt_stolen", "val": "0"},{"key": "digital_input.data.batt_stolen_alarm", "val": "0"},{"key": "digital_input.data.v48", "val": "0"},{"key": "rectifier.data.bus_volt", "val": "0.00"},{"key": "rectifier.data.rect_curr", "val": "0.00"},{"key": "rectifier.data.batt_curr", "val": "0.00"},{"key": "rectifier.data.load_curr", "val": "0.00"},{"key": "rectifier.data.load_consumption", "val": "0.00"},{"key": "rectifier.data.ac_curr", "val": "0.0"},{"key": "rectifier.data.ac_volt", "val": "0.0"},{"key": "rectifier.data.ac_volt_l1", "val": "0.0"},{"key": "rectifier.data.ac_curr_l1", "val": "0.0"},{"key": "rectifier.data.ac_volt_l2", "val": "0.0"},{"key": "rectifier.data.ac_curr_l2", "val": "0.0"},{"key": "rectifier.data.ac_volt_l3", "val": "0.0"},{"key": "rectifier.data.ac_curr_l3", "val": "0.0"},{"key": "rectifier.data.dc_power", "val": "0.0"},{"key": "rectifier.data.ac_power", "val": "0.0"},{"key": "rectifier.data.brand_rect", "val": "HUAWEI"},{"key": "rectifier_alarm.data.ac_fail", "val": "6"},{"key": "rectifier_alarm.data.rect_fail", "val": "3"},{"key": "rectifier_alarm.data.rect_comlost", "val": "3"},{"key": "rectifier_alarm.data.overload_status", "val": "3"},{"key": "rectifier_alarm.data.load_fuse", "val": "2"},{"key": "rectifier_alarm.data.batt_fuse", "val": "2"},{"key": "rectifier_alarm.data.float_volt", "val": "4"},{"key": "rectifier_alarm.data.load_volt", "val": "3"},{"key": "rectifier_alarm.data.lvd1", "val": "3"},{"key": "rectifier_alarm.data.lvd2", "val": "3"},{"key": "rectifier_alarm.data.batt_chg_status", "val": "7"},{"key": "rectifier_alarm.data.monitor_system", "val": "2"},{"key": "rectifier_alarm.data.smu_comlost", "val": "1"},{"key": "battery_bank.data.com_bms1", "val": "1"},{"key": "battery_bank.data.sn_bms1", "val": "-"},{"key": "battery_bank.data.brand_bms1", "val": "ZTT"},{"key": "battery_bank.data.volt_bms1", "val": "0"},{"key": "battery_bank.data.curr_bms1", "val": "0"},{"key": "battery_bank.data.rem_capacity_bms1", "val": "0"},{"key": "battery_bank.data.capacity_bms1", "val": "0"},{"key": "battery_bank.data.soc_bms1", "val": "0"},{"key": "battery_bank.data.soh_bms1", "val": "0"},{"key": "battery_bank.data.amb_temp_bms1", "val": "0"},{"key": "battery_bank.data.mos_temp_bms1", "val": "0"} ] }
```

Asal nilai: `-9999.0`/`3` dari `upms/upms_sensor.c:392-399`; nilai rectifier dan kode 6/3/2/4/7 dari `upms/upms_main.c:182-261`; `monitor_system` 2 dari `upms/upms_main.c:438-446`; tiga fase muncul karena `upms/upms_main.c:181`; tidak ada entry modul karena `rect_module_slot=0` (`upms/upms_main.c:222`); pack 1 dengan nilai kosong dari `upms/upms_main.c:271-321` dan `upms/upms_file.c:1988`.

## 9. Publikasi lain ke server DMT (103.82.242.39)

Bukan bagian payload NMS. IP diambil dari `config_remote_server.ip_server` (`dump:400`, `upms_new/upms_db.c:662-670`). Port per unit dihitung dari SN (`upms_new/misc.c:220-239`, `upms_new/upms_network_v10C.c:1194-1196`).

| Kanal | Isi | Pemicu | Proses | Sumber |
| --- | --- | --- | --- | --- |
| HTTP POST `http://<ip>/trap_upms.php` (curl `-m 5`) | `port=<p>` + isi `/dev/shm/upms_server/trap_data.mon`: `&rect=…&module1..6=…&alarm=…&alarmDesc=…&bmsPack1..3=…&env=…&system=…&modem=…&mqtt=…` (nilai dipisah `:`) | Tiap 300 detik dan saat alarm | `upms_network` | `upms_new/upms_network_v10C.c:1265-1283,1330-1370,2703-2706`; format `upms/upms_file.c:1733-1853` |
| HTTP POST `http://<ip>/trap_mqtt.php` | `port=<p>&mqtt=` + isi `/dev/shm/mqtt_upms_json.mon`, yaitu perintah `mosquitto_pub` lengkap (termasuk credential NMS) berisi JSON versi panjang: `ts` sebagai string, `host`, `site_id`, `sn`, `sw_ver`, `site_name`, `site_addr`, `phone`, `uptime`, `update_ver`, `port` (number), lalu `data` yang sama plus entry `modem.data.*` | Saat `/dev/shm/thereIs_trap_alarm` ada | `upms_network` | `upms_new/upms_network_v10C.c:1220-1250,2697-2702`; format `upms/upms_file.c:2042-2126` |
| HTTP POST `http://<ip>:80/trap_kuota_10000.php` | `port`, `ussd`, `dtime`, `msg` | Saat kuota modem ZTE terbaca | `upms_network` | `upms_new/upms_network_v10C.c:1421-1452,901-910` |
| HTTP `curl <ip>:<port>/ping_mysite.php` | Cek balik lewat tunnel | Periodik | `upms_network` | `upms_new/upms_network_v10C.c:194-267` |
| MQTT `103.82.242.39:1883` topic `dmt/spms/remote_status` dan topic `%s` (publish), `dmt/spms/site/<port>` (subscribe, QoS 2, user `spms`) | Status/perintah remote | – | `remotectl_site`, `remotectl_sub` (tanpa source, hanya strings binary) | `sys:914-979` |
| HTTP POST `trap_remotectl_command.php`, `trap_remotectl_status.php` | `port`, `remote`, `duration`, `status` | – | `remotectl_site`, `remotectl_sub` | `sys:915-916,947-948` |

Catatan:
- `trap_mqtt.php`: isi file mengandung `"` di dalam argumen `-d "…"` yang juga diapit `"`, sehingga parsing shell perlu dicek (`upms_new/upms_network_v10C.c:1244-1251`).
- Fallback entry modem di JSON versi panjang tidak memberi koma setelah `rssi`, `download`, `upload`, sehingga JSON tidak valid kalau `modem_json.mon` tidak ada (`upms/upms_file.c:2113-2120`).
- `upms_new/mqtt_upms_server.c` publish `/dev/shm/upms_datajson.mon` ke `dmt/spms` dan `dmt/spms/parameter` di `103.82.242.39:1883` (`upms_new/mqtt_upms_server.c:114-125,159-167`), tetapi tidak ada binary-nya di `/home/spms/app` (`sys:603-650`).

## 10. Belum pasti

| # | Hal | Cara cek di test bench |
| --- | --- | --- |
| 1 | Broker 8883 menerima MQTT tanpa TLS, atau publish selama ini gagal. Kode tidak memakai opsi TLS dan tidak ada config klien di board (catatan 23 Nov di `MEMORY.md`); catatan observasi lain menyebut "MQTT TLS" hanya dari SYN ke port 8883 | `tcpdump` saat publish: cek ClientHello vs CONNECT polos; cek output `-d` (`CONNACK`) |
| 2 | Versi `mosquitto_pub` di board dan format client id (`mosq-…` atau `mosqpub|<pid>-<host>`) | `mosquitto_pub --help`, `tcpdump` CONNECT |
| 3 | Apakah NMS butuh `ts` dalam nanodetik dan menerima `val` string untuk angka | Konfirmasi ke Mitratel atau lihat item Zabbix |
| 4 | Arti kode status rectifier selain 0 dan kode N/A, per brand | Uji per brand dengan rekaman SNMP |
| 5 | Unit `load_consumption` (Wh/kWh) per brand | Bandingkan dengan display SMU |
| 6 | Efek `config_com_rect.bms_state`=Enable: driver rectifier juga mengisi `sBms`, sementara `get_bms_from_rs485` tetap jalan tiap 4 detik (`upms/upms_main.c:988-991`); mana yang menang di payload | Bench dengan BMS via rectifier |
| 7 | Siapa yang membaca `mqtt_send_interval.conf` (isi 5); diduga `remotectl` tanpa source | `strings` binary `remotectl_*`, `strace` saat perintah remote |
| 8 | `tempZero=1` mengaktifkan suhu/kelembapan simulasi (`upms/upms_sensor.c:301-307`); nilai di dump `config_env.zero=0`, perlu dipastikan pemetaan kolom ke `tempZero` | Baca `db_get_configIO`, uji dengan sensor dicabut |
| 9 | Payload kosong terkirim kalau `upms_mqtt` membaca file saat `upms` sedang menulis | Log `mqtt_cmd_publish.mon` jangka panjang |
| 10 | Nilai `door_cabinet`/`batt_stolen` saat `diSource`=1 (dari SMU) di Huawei | Bench dengan SMU Huawei |
