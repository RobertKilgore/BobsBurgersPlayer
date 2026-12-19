#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

for unit in \
  plymouth-start.service \
  plymouth-quit.service \
  plymouth-quit-wait.service \
  plymouth-poweroff.service \
  plymouth-reboot.service \
  plymouth-halt.service \
  plymouth-log.service \
  plymouth-read-write.service
do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

if grep -q '^quiet_boot="0"$' /etc/grub.d/10_linux; then
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
fi

mkdir -p /etc/default/grub.d
if [[ -f /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg ]]; then
  install -m 0644 /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg \
    /etc/default/grub.d/50_bobs-burgers.cfg
fi

update-grub

echo "Plymouth boot and shutdown units are masked."
