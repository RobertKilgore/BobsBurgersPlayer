#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

PROJECT=/opt/bobs-burgers
if [[ ! -d "$PROJECT" ]]; then
  echo "Expected project directory not found: $PROJECT" >&2
  exit 1
fi

cd "$PROJECT"

rm -f "$PROJECT/data/editing_mode.marker"

install -d -m 0755 /home/bobs/.config/openbox
install -m 0644 deploy/openbox/autostart /home/bobs/.config/openbox/autostart
install -m 0644 deploy/openbox/rc.xml /home/bobs/.config/openbox/rc.xml
chown -R bobs:bobs /home/bobs/.config

install -d -m 0755 /etc/lightdm/lightdm.conf.d
install -m 0644 deploy/lightdm/90-bobs-burgers.conf /etc/lightdm/lightdm.conf.d/90-bobs-burgers.conf
install -d -m 0755 /etc/grub.d
install -m 0644 deploy/grub/50_bobs-burgers.cfg /etc/grub.d/50_bobs-burgers.cfg

install -d -m 0755 /etc/systemd/system/graphical.target.wants
install -m 0644 deploy/systemd/bobs-burgers.service /etc/systemd/system/bobs-burgers.service

systemctl daemon-reload
systemctl set-default graphical.target
systemctl disable lightdm >/dev/null 2>&1 || true
systemctl enable lightdm >/dev/null 2>&1

for unit in getty@tty1.service getty@tty2.service getty@tty3.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

for unit in plymouth-start.service plymouth-quit.service plymouth-quit-wait.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

systemctl daemon-reload
systemctl reset-failed bobs-burgers.service 2>/dev/null || true
systemctl unmask bobs-burgers.service 2>/dev/null || true
systemctl enable bobs-burgers.service

rm -f "$PROJECT/data/editing_mode.marker"
if ! systemctl restart bobs-burgers.service; then
  systemctl start bobs-burgers.service 2>/dev/null || true
fi

started=false
for attempt in 1 2 3 4 5; do
  if systemctl is-active --quiet bobs-burgers.service && [[ ! -e "$PROJECT/data/editing_mode.marker" ]]; then
    started=true
    break
  fi
  sleep 1
done

if [[ "$started" != true ]]; then
  echo "Kiosk service did not start correctly; it remains inactive." >&2
  systemctl status bobs-burgers.service --no-pager >&2 || true
  journalctl -u bobs-burgers.service -b --no-pager -n 40 >&2 || true
  exit 1
fi

update-grub
systemctl stop lightdm 2>/dev/null || true
loginctl terminate-seat seat0 2>/dev/null || true
systemctl start lightdm 2>/dev/null || systemctl start display-manager 2>/dev/null || true
echo "Kiosk mode restarted. MPV and the appliance supervisor will return shortly."
