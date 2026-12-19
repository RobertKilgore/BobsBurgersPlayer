#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

mkdir -p /etc/default/grub.d
cat >/etc/default/grub.d/50_bobs-burgers.cfg <<'EOF'
GRUB_TIMEOUT=0
GRUB_TIMEOUT_STYLE=hidden
GRUB_CMDLINE_LINUX_DEFAULT="quiet loglevel=3 vt.global_cursor_default=0 plymouth.enable=0 systemd.show_status=false video=efifb:off fbcon=map:1 fbcon=nodefer"
EOF

rm -f /etc/grub.d/50_bobs-burgers.cfg

for unit in plymouth-start.service plymouth-quit.service plymouth-quit-wait.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

update-grub
update-initramfs -u -k all

echo "EFI framebuffer suppression applied. Reboot to verify the blue-screen stage."
