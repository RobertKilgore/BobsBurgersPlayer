#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

GRUB_DROPIN=/etc/default/grub.d/50_bobs-burgers.cfg
if grep -q '^quiet_boot="0"$' /etc/grub.d/10_linux; then
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
fi

FSCK_FUNCTIONS=/usr/share/initramfs-tools/scripts/functions
if grep -q 'spinner="-C"' "$FSCK_FUNCTIONS"; then
  sed -i 's/spinner="-C"/spinner=""/' "$FSCK_FUNCTIONS"
fi

mkdir -p /etc/default/grub.d
if [[ -f /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg ]]; then
  install -m 0644 /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg "$GRUB_DROPIN"
fi

update-grub
update-initramfs -u -k all

echo "Boot progress suppression applied. Reboot to verify."
