# Image UPMS

Dibangun dari image resmi `Orangepizero3_1.0.4_debian_bookworm_server_linux6.1.31` (Google Drive Orange Pi, folder `Debian/The image of the linux6.1 kernel version`). Folder `Backup` di sana berisi versi lama.

## Bahan

| Bahan | Cara mendapatkan |
| --- | --- |
| Image dasar `.img` | Ekstrak `.7z` resmi dengan `7z x` |
| Release `upms-<versi>.tar.gz` | `uv run python -m tools.build_release` |
| Hash password root | `openssl passwd -6` |
| File `authorized_keys` untuk root (opsional) | Public key teknisi, satu per baris |
| `frpc` linux arm64 (opsional) | Release resmi fatedier/frp, versi sama dengan server frp |

Host build: Linux sebagai root, aarch64 atau x86_64 dengan `qemu-user-static` dan binfmt aarch64 (WSL Ubuntu bisa). Butuh `parted`, `sfdisk`, `e2fsprogs`, `losetup`.

## Build

```
export ROOT_PASSWORD_HASH='...'
export FRPC_BIN=/path/frpc
export ROOT_AUTHORIZED_KEYS=/path/authorized_keys
deploy/image/build-image.sh Orangepizero3_1.0.4_debian_bookworm_server_linux6.1.31.img dist/upms-<versi>.tar.gz upms-<versi>.img
```

Hasil:

| Partisi | Isi |
| --- | --- |
| 1, ext4, 4 GiB (`ROOT_SIZE_MIB`) | Root, read-only lewat overlayroot (`tmpfs:recurse=0`) |
| 2, ext4 `upms-data`, 512 MiB (`DATA_SIZE_MIB`) | `/data`, diperbesar sampai akhir kartu saat boot pertama (`upms-data-grow`) |

`setup-os.sh` di dalam chroot: hapus paket yang tidak dipakai (docker, bluetooth, lirc, packagekit, dnsmasq, rpcbind, vnstat, iperf3, unattended-upgrades, rsyslog, haveged), pasang MariaDB, overlayroot, nftables, chrony, gpiod, overlay `ph-i2c3 ph-uart5`, install release ke `/opt/upms`, tautkan config dan unit dari `/opt/upms/current/deploy/`, siapkan `/data` (datadir MariaDB, journal, chrony, `upms.toml` contoh, koneksi LAN), set password root, hapus user `orangepi`.

## Boot pertama

1. `upms-data-grow` memperbesar `/data`.
2. `ssh` membuat host key di `/data/etc/ssh` kalau belum ada.
3. `upms-db-init` membuat database `upms`, akun per service, dan schema; password ditulis ke `/data/etc/secrets.toml`.
4. `upms-provision` butuh serial number di `/data/etc/provision.toml` (`serial_number = "..."`); service lain menunggu sampai ada.

Credential NMS, DMT, dan token frp diisi ke `/data/etc/secrets.toml` per perangkat (contoh: `deploy/etc/secrets.example.toml`).

## Jaringan

Koneksi NetworkManager disimpan di `/data/etc/NetworkManager/system-connections`, jadi `nmcli` tetap berlaku setelah reboot. Bawaan `lan` (`end0`): `192.168.137.100/24` gateway `192.168.137.1` metric 1000, dan `192.168.0.245/24` untuk SNMP rectifier. Modem HiLink mendapat DHCP dengan metric bawaan (lebih diutamakan).

## Update dan rollback di perangkat

```
/opt/upms/current/deploy/upms-update.sh install /data/upms-<versi>.tar.gz
/opt/upms/current/deploy/upms-update.sh rollback
```

Script menulis ke root asli lewat `overlayroot-chroot`, lalu reboot.

## Ubah sesuatu di root

```
overlayroot-chroot
```

Perubahan di luar itu hilang saat reboot.
