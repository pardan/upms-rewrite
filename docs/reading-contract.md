# Isi `latest_reading.data` per jenis device

Kontrak antara driver (D-02..D-05) dan pembentuk payload NMS (`src/upms/payload/snapshot.py`). Driver hanya menulis bacaan yang berhasil; device dianggap lost kalau `latest_reading.ts` lebih tua dari 4 × `poll_interval_s`, atau device disable.

## sensor (TH)

| Key | Tipe | Unit |
| --- | --- | --- |
| `temp_c` | float | °C |
| `hum_pct` | float | %RH |

Status (0 normal, 1 < min, 2 > max, 3 lost) dihitung dari setting `env.temp_min`, `env.temp_max`, `env.hum_min`, `env.hum_max` (default 20, 50, 40, 90).

## di

| Key | Tipe | Isi |
| --- | --- | --- |
| `door` | int | Level DI1 setelah invert |
| `door_alarm` | int | 0/1 |
| `batt_stolen` | int | Level DI2 setelah invert |
| `batt_stolen_alarm` | int | 0/1 |
| `v48` | int | DI4 (`DI_48V_OFF`), 1 = 48 V hilang (dipakai untuk DC Absent di `check_monitor_system`) |

## rectifier

Brand diambil dari `device.brand`.

| Key | Tipe | Unit |
| --- | --- | --- |
| `bus_volt`, `rect_curr`, `batt_curr`, `load_curr` | float | V, A |
| `load_consumption` | float | Skala per brand seperti software lama |
| `ac_curr`, `ac_volt` | float | A, V |
| `ac_phases` | list `[volt, curr]` | Hanya fase yang ada, maksimal 3 |
| `dc_power`, `ac_power` | float | W |
| `status` | object | Semua key di `RECTIFIER_STATUS_KEYS`, nilai int kode brand |
| `modules` | list `{slot, sn, status}` | Slot 1..3 yang dikirim |

## bms

Satu device per pack; `device.address` = nomor pack (1..3); brand dari `device.brand`.

| Key | Tipe | Unit |
| --- | --- | --- |
| `sn` | string | |
| `volt`, `curr` | float | V, A |
| `rem_capacity_mah`, `capacity_mah` | float | mAh |
| `soc`, `soh` | float | % |
| `amb_temp`, `mos_temp` | float | °C |
| `protocol` | string, opsional | `v3` untuk ZTT protokol v3 (format angka berbeda) |

## Setting yang dipakai payload

| Key | Isi |
| --- | --- |
| `nms.topic` | Topic MQTT data |
| `nms.host_id` | Nilai `host` di payload |
