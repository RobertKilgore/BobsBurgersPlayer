#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

for unit in plymouth-start.service plymouth-quit.service plymouth-quit-wait.service plymouth-poweroff.service plymouth-reboot.service plymouth-halt.service plymouth-log.service plymouth-read-write.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

sed -i 's/^[[:space:]]*GRUB_CMDLINE_LINUX_DEFAULT=.*/GRUB_CMDLINE_LINUX_DEFAULT="quiet loglevel=3 vt.global_cursor_default=0 plymouth.enable=0 systemd.show_status=false video=efifb:off fbcon=map:1 fbcon=nodefer"/' /etc/default/grub
sed -i 's/^GRUB_TIMEOUT=.*/GRUB_TIMEOUT=0/' /etc/default/grub
sed -i 's/^GRUB_TIMEOUT_STYLE=.*/GRUB_TIMEOUT_STYLE=hidden/' /etc/default/grub
sed -i 's/^#*GRUB_TERMINAL=.*/GRUB_TERMINAL=console/' /etc/default/grub
sed -i 's/^GRUB_GFXMODE=.*/#GRUB_GFXMODE=/' /etc/default/grub

mkdir -p /etc/default/grub.d
cat >/etc/default/grub.d/50_bobs-burgers.cfg <<'EOF'
GRUB_TIMEOUT=0
GRUB_TIMEOUT_STYLE=hidden
GRUB_TERMINAL=console
GRUB_GFXMODE=
GRUB_CMDLINE_LINUX_DEFAULT="quiet loglevel=3 vt.global_cursor_default=0 plymouth.enable=0 systemd.show_status=false video=efifb:off fbcon=map:1 fbcon=nodefer"
EOF

if grep -q '^quiet_boot="0"$' /etc/grub.d/10_linux; then
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
fi

PLYMOUTH_HOOK=/usr/share/initramfs-tools/scripts/init-premount/plymouth
if [[ -f "$PLYMOUTH_HOOK" ]]; then
  sed -i 's/SPLASH="true"/SPLASH="false"/' "$PLYMOUTH_HOOK"
  sed -i 's|/usr/bin/plymouth --show-splash|: # /usr/bin/plymouth --show-splash|' "$PLYMOUTH_HOOK"
fi

update-grub
update-initramfs -u -k all

echo "All boot/shutdown splash units are masked and console-only boot is configured. Reboot to verify."
