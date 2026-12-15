#!/bin/sh
# Installs or rolls back a release on a device with a read-only (overlayroot) root, then reboots.
# Usage: upms-update.sh install ARTIFACT | upms-update.sh rollback [VERSION]
set -eu

LOWER=/media/root-ro
INSTALLER=/opt/upms/current/deploy/upms_release.py
action=$1
shift

if [ "$(findmnt -no FSTYPE /)" != overlay ]; then
  exec python3 "$INSTALLER" "$action" "$@"
fi

mount -o remount,rw "$LOWER"
trap 'mount -o remount,ro "$LOWER" 2>/dev/null || true' EXIT
if [ "$action" = install ]; then
  staged=/tmp/$(basename "$1")
  cp "$1" "$LOWER$staged"
  overlayroot-chroot python3 "$INSTALLER" --offline install "$staged"
  rm -f "$LOWER$staged"
else
  overlayroot-chroot python3 "$INSTALLER" --offline rollback "$@"
fi
sync
systemctl reboot
