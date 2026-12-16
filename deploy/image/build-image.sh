#!/bin/bash
# Builds a UPMS image from the official Orange Pi OS server image. Run as root on a Linux host
# (aarch64, or x86_64 with qemu-user-static and binfmt for aarch64).
# Usage: build-image.sh BASE_IMG RELEASE_TGZ OUT_IMG
# Env: ROOT_PASSWORD_HASH (required), FRPC_BIN, ROOT_AUTHORIZED_KEYS (optional files),
# ROOT_SIZE_MIB (4096), DATA_SIZE_MIB (512)
set -euo pipefail

BASE=$1
RELEASE=$2
OUT=$3
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT_SIZE_MIB=${ROOT_SIZE_MIB:-4096}
DATA_SIZE_MIB=${DATA_SIZE_MIB:-512}
: "${ROOT_PASSWORD_HASH:?set ROOT_PASSWORD_HASH (openssl passwd -6)}"

SECTOR=512
MIB_SECTORS=$((1024 * 1024 / SECTOR))
cp --sparse=always "$BASE" "$OUT"
root_start=$(sfdisk -d "$OUT" | sed -n 's/.*: start= *\([0-9]*\),.*/\1/p' | head -n 1)
root_end=$((root_start + ROOT_SIZE_MIB * MIB_SECTORS - 1))
data_start=$((root_end + 1))
data_end=$((data_start + DATA_SIZE_MIB * MIB_SECTORS - 1))
truncate -s $(((data_end + 1) * SECTOR)) "$OUT"
parted -s "$OUT" resizepart 1 "${root_end}s" mkpart primary ext4 "${data_start}s" "${data_end}s"

LOOP=$(losetup -fP --show "$OUT")
MNT=$(mktemp -d)
cleanup() {
  set +e
  for path in run sys proc dev/pts dev data; do
    mountpoint -q "$MNT/$path" && umount "$MNT/$path"
  done
  mountpoint -q "$MNT" && umount "$MNT"
  losetup -d "$LOOP"
  rmdir "$MNT"
}
trap cleanup EXIT

e2fsck -fy "${LOOP}p1" > /dev/null || [ $? -le 1 ]
resize2fs "${LOOP}p1" > /dev/null
mkfs.ext4 -q -L upms-data "${LOOP}p2"

mount "${LOOP}p1" "$MNT"
mkdir -p "$MNT/data"
mount "${LOOP}p2" "$MNT/data"
mount --bind /dev "$MNT/dev"
mount --bind /dev/pts "$MNT/dev/pts"
mount -t proc proc "$MNT/proc"
mount -t sysfs sys "$MNT/sys"
mount -t tmpfs tmpfs "$MNT/run"

WORK="$MNT/tmp/upms-image"
rm -rf "$WORK"
mkdir -p "$WORK"
cp -a "$HERE/setup-os.sh" "$HERE/rootfs" "$HERE/seed" "$WORK/"
cp "$RELEASE" "$WORK/release.tar.gz"
[ -z "${FRPC_BIN:-}" ] || cp "$FRPC_BIN" "$WORK/frpc"
[ -z "${ROOT_AUTHORIZED_KEYS:-}" ] || cp "$ROOT_AUTHORIZED_KEYS" "$WORK/authorized_keys"

resolv="$MNT/etc/resolv.conf"
resolv_backup="$WORK/resolv.conf.orig"
cp -a "$resolv" "$resolv_backup" 2> /dev/null || true
rm -f "$resolv"
cp /etc/resolv.conf "$resolv"

chroot "$MNT" env ROOT_PASSWORD_HASH="$ROOT_PASSWORD_HASH" \
  FRPC_BIN="${FRPC_BIN:+/tmp/upms-image/frpc}" \
  ROOT_AUTHORIZED_KEYS="${ROOT_AUTHORIZED_KEYS:+/tmp/upms-image/authorized_keys}" \
  /bin/bash /tmp/upms-image/setup-os.sh /tmp/upms-image/release.tar.gz

rm -f "$resolv"
if [ -e "$resolv_backup" ] || [ -L "$resolv_backup" ]; then mv "$resolv_backup" "$resolv"; fi
rm -rf "$WORK"
echo "$OUT"
