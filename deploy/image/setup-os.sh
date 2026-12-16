#!/bin/bash
# Runs as root inside the target root filesystem (chroot from build-image.sh).
# Usage: setup-os.sh RELEASE_TGZ
# Env: ROOT_PASSWORD_HASH (crypt hash, required), FRPC_BIN (optional path to frpc binary),
# ROOT_AUTHORIZED_KEYS (optional path to an authorized_keys file for root)
set -euo pipefail

RELEASE=$1
HERE=$(cd "$(dirname "$0")" && pwd)
: "${ROOT_PASSWORD_HASH:?set ROOT_PASSWORD_HASH (openssl passwd -6)}"
export DEBIAN_FRONTEND=noninteractive

REMOVE=(
  docker-ce docker-ce-cli containerd.io
  bluetooth bluez bluez-tools
  lirc packagekit gir1.2-packagekitglib-1.0
  dnsmasq rpcbind nfs-common vnstat iperf3 unattended-upgrades
  avahi-autoipd alsa-utils network-manager-openvpn rsyslog haveged orangepi-zsh
)
INSTALL=(
  mariadb-server overlayroot nftables chrony i2c-tools gpiod python3-venv
  cloud-guest-utils usb-modeswitch ca-certificates
)
REQUIRED=(
  orangepi-bsp-cli-orangepizero3 linux-image-next-sun50iw9 linux-u-boot-orangepizero3-next
  network-manager openssh-server "${INSTALL[@]}"
)

printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d
chmod 755 /usr/sbin/policy-rc.d
trap 'rm -f /usr/sbin/policy-rc.d' EXIT

installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }

apt-get update -q
present=()
for package in "${REMOVE[@]}"; do installed "$package" && present+=("$package"); done
[ ${#present[@]} -eq 0 ] || apt-get purge -y -q "${present[@]}"
apt-get install -y -q --no-install-recommends "${INSTALL[@]}"
apt-get autoremove --purge -y -q
for package in "${REQUIRED[@]}"; do
  installed "$package" || { echo "missing required package $package" >&2; exit 1; }
done
apt-get clean
rm -rf /var/lib/apt/lists/*

chown -R root:root "$HERE/rootfs" "$HERE/seed"
find "$HERE/rootfs" "$HERE/seed" -type d -exec chmod 755 {} +
find "$HERE/rootfs" "$HERE/seed" -type f -exec chmod 644 {} +
chmod 755 "$HERE"/rootfs/usr/local/sbin/*
cp -a "$HERE/rootfs/." /

sed -i '/^overlays=/d' /boot/orangepiEnv.txt
echo 'overlays=ph-i2c3 ph-uart5' >> /boot/orangepiEnv.txt

python3 - "$RELEASE" <<'PY'
import sys, tarfile
with tarfile.open(sys.argv[1]) as archive:
    archive.extract("deploy/upms_release.py", "/tmp/upms-installer")
PY
python3 /tmp/upms-installer/deploy/upms_release.py --offline install "$RELEASE"
rm -rf /tmp/upms-installer
DEPLOY=/opt/upms/current/deploy

mkdir -p /etc/sysusers.d
ln -sfn "$DEPLOY/sysusers.d/upms.conf" /etc/sysusers.d/upms.conf
systemd-sysusers
ln -sfn "$DEPLOY/udev/99-upms-gpio.rules" /etc/udev/rules.d/99-upms-gpio.rules
mkdir -p /etc/systemd/system.conf.d /etc/chrony/conf.d
ln -sfn "$DEPLOY/system.conf.d/upms-watchdog.conf" /etc/systemd/system.conf.d/upms-watchdog.conf
ln -sfn "$DEPLOY/mariadb/50-upms.cnf" /etc/mysql/mariadb.conf.d/50-upms.cnf
ln -sfn "$DEPLOY/ssh/sshd_config.d/50-upms.conf" /etc/ssh/sshd_config.d/50-upms.conf
ln -sfn "$DEPLOY/chrony/upms.conf" /etc/chrony/conf.d/upms.conf
printf '#!/usr/sbin/nft -f\ninclude "%s/nftables/upms.nft"\n' "$DEPLOY" > /etc/nftables.conf

for unit in "$DEPLOY"/systemd/*; do systemctl link "$unit"; done
systemctl enable upms.target upms-rtc.service upms-rtc-save.timer upms-data-grow.service \
  upms-mysql-init.service \
  nftables.service chrony.service mariadb.service
for link in /etc/systemd/system/*.wants/* /etc/systemd/system/*.requires/*; do
  target=$(readlink "$link")
  case $target in
    /opt/upms/releases/*/deploy/*) ln -sfn "$DEPLOY/${target#/opt/upms/releases/*/deploy/}" "$link" ;;
  esac
done
for unit in orangepi-ramlog.service orangepi-resize-filesystem.service orangepi-firstrun.service \
  orangepi-firstrun-config.service; do
  systemctl disable "$unit" 2>/dev/null || true
done

if [ -n "${FRPC_BIN:-}" ]; then
  install -m 755 "$FRPC_BIN" /usr/local/bin/frpc
fi

grep -q ' /data ' /etc/fstab || cat >> /etc/fstab <<'EOF'
LABEL=upms-data /data ext4 defaults,noatime,errors=remount-ro 0 2
/data/journal /var/log/journal none bind,x-systemd.requires-mounts-for=/data 0 0
EOF
sed -i 's/,commit=600//' /etc/fstab

mkdir -p /data/etc /data/journal /data/chrony /var/log/journal
chown root:systemd-journal /data/journal
chmod 2755 /data/journal
chown _chrony:_chrony /data/chrony
cp -a "$HERE/seed/." /data/
chmod 700 /data/etc/NetworkManager/system-connections
chmod 600 /data/etc/NetworkManager/system-connections/*
[ -f /data/etc/upms.toml ] || install -m 644 "$DEPLOY/etc/upms.example.toml" /data/etc/upms.toml

usermod -p "$ROOT_PASSWORD_HASH" root
if [ -n "${ROOT_AUTHORIZED_KEYS:-}" ]; then
  install -d -m 700 /root/.ssh
  install -m 600 "$ROOT_AUTHORIZED_KEYS" /root/.ssh/authorized_keys
fi
if id orangepi > /dev/null 2>&1; then userdel -r orangepi 2> /dev/null || userdel orangepi; fi
rm -f /root/.not_logged_in_yet /etc/sudoers.d/90-lab
truncate -s 0 /etc/machine-id
