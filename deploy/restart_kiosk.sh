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
install -d -m 0755 /etc/default/grub.d
install -m 0644 deploy/grub/50_bobs-burgers.cfg /etc/default/grub.d/50_bobs-burgers.cfg
rm -f /etc/grub.d/50_bobs-burgers.cfg

if grep -q '^quiet_boot="0"$' /etc/grub.d/10_linux; then
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
fi

FSCK_FUNCTIONS=/usr/share/initramfs-tools/scripts/functions
if grep -q 'logsave -a -s \$FSCK_LOGFILE fsck' "$FSCK_FUNCTIONS"; then
  sed -i 's/logsave -a -s \$FSCK_LOGFILE fsck/logsave -a \$FSCK_LOGFILE fsck/g' "$FSCK_FUNCTIONS"
fi

install -d -m 0755 /etc/systemd/system/graphical.target.wants
sed "s/@BOBS_UID@/$(id -u bobs)/g" deploy/systemd/bobs-burgers.service \
  > /etc/systemd/system/bobs-burgers.service
chmod 0644 /etc/systemd/system/bobs-burgers.service

systemctl daemon-reload
systemctl set-default graphical.target
systemctl disable NetworkManager-wait-online.service >/dev/null 2>&1 || true

for unit in plymouth-start.service plymouth-quit.service plymouth-quit-wait.service; do
  systemctl disable "$unit" >/dev/null 2>&1 || true
  systemctl mask "$unit" >/dev/null 2>&1 || true
done

for unit in getty@tty1.service getty@tty2.service getty@tty3.service; do
  systemctl unmask "$unit" >/dev/null 2>&1 || true
  systemctl enable "$unit" >/dev/null 2>&1 || true
  systemctl start "$unit" >/dev/null 2>&1 || true
done
rm -f /etc/X11/xorg.conf.d/90-no-vt-switch.conf

rm -f "$PROJECT/data/editing_mode.marker"
systemctl restart lightdm

x_ready=false
for attempt in $(seq 1 30); do
  if [[ -S /tmp/.X11-unix/X0 && -e /home/bobs/.Xauthority ]] \
    && loginctl list-sessions --no-legend | awk '$3 == "bobs" && $4 == "seat0" { found = 1 } END { exit !found }'; then
    x_ready=true
    break
  fi
  sleep 1
done

if [[ "$x_ready" != true ]]; then
  echo "LightDM did not create an X11 session; kiosk service was not started." >&2
  exit 1
fi

systemctl reset-failed bobs-burgers.service 2>/dev/null || true
systemctl unmask bobs-burgers.service 2>/dev/null || true
systemctl enable bobs-burgers.service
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

install -m 0755 "$PROJECT/deploy/wake_kiosk.sh" /usr/local/sbin/bobs-burgers-wake-kiosk
cat >/etc/sudoers.d/bobs-burgers-recovery <<'EOF'
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-recover
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-restart-kiosk
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-wake-kiosk
EOF
chmod 0440 /etc/sudoers.d/bobs-burgers-recovery

update-grub
update-initramfs -u -k all
if [[ "$started" != true ]]; then
  echo "Kiosk service did not start correctly; it remains inactive." >&2
  systemctl status bobs-burgers.service --no-pager >&2 || true
  journalctl -u bobs-burgers.service -b --no-pager -n 40 >&2 || true
  exit 1
fi

echo "Kiosk mode restarted. MPV and the appliance supervisor will return shortly."

install -d -m 0755 /etc/systemd/logind.conf.d
install -m 0644 deploy/logind.conf.d/90-bobs-burgers.conf /etc/systemd/logind.conf.d/90-bobs-burgers.conf
systemctl restart systemd-logind
