#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this installer with sudo." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y mpv python3 python3-venv openbox lightdm unclutter plymouth plymouth-themes

if ! id bobs >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash bobs
fi
usermod -aG video,audio,render,input bobs

install -d -m 0755 /opt/bobs-burgers
mkdir -p /tmp/bobs-burgers-copy
cp -a . /tmp/bobs-burgers-copy/
rm -rf /tmp/bobs-burgers-copy/.git /tmp/bobs-burgers-copy/.venv /tmp/bobs-burgers-copy/__pycache__
rm -rf /tmp/bobs-burgers-copy/data
cp -a /tmp/bobs-burgers-copy/. /opt/bobs-burgers/
rm -rf /tmp/bobs-burgers-copy
python3 -m venv /opt/bobs-burgers/.venv
chown -R bobs:bobs /opt/bobs-burgers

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

systemctl set-default graphical.target
systemctl disable lightdm >/dev/null 2>&1 || true
systemctl enable lightdm
systemctl disable NetworkManager-wait-online.service >/dev/null 2>&1 || true

for unit in getty@tty1.service getty@tty2.service getty@tty3.service; do
  systemctl unmask "$unit" >/dev/null 2>&1 || true
  systemctl enable "$unit" >/dev/null 2>&1 || true
  systemctl start "$unit" >/dev/null 2>&1 || true
done
rm -f /etc/X11/xorg.conf.d/90-no-vt-switch.conf

systemctl disable plymouth-start.service plymouth-quit.service plymouth-quit-wait.service >/dev/null 2>&1 || true
systemctl mask plymouth-start.service plymouth-quit.service plymouth-quit-wait.service >/dev/null 2>&1 || true

sed "s/@BOBS_UID@/$(id -u bobs)/g" deploy/systemd/bobs-burgers.service \
  > /etc/systemd/system/bobs-burgers.service
chmod 0644 /etc/systemd/system/bobs-burgers.service
systemctl daemon-reload
systemctl enable bobs-burgers.service

mkdir -p /media/bobs-burgers
chown bobs:bobs /media/bobs-burgers

install -m 0755 deploy/recover_appliance.sh /usr/local/sbin/bobs-burgers-recover
install -m 0755 deploy/restart_kiosk.sh /usr/local/sbin/bobs-burgers-restart-kiosk
install -m 0755 deploy/wake_kiosk.sh /usr/local/sbin/bobs-burgers-wake-kiosk
cat >/etc/sudoers.d/bobs-burgers-recovery <<'EOF'
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-recover
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-restart-kiosk
bobs ALL=(root) NOPASSWD: /usr/local/sbin/bobs-burgers-wake-kiosk
EOF
chmod 0440 /etc/sudoers.d/bobs-burgers-recovery

install -d -m 0755 /etc/systemd/logind.conf.d
install -m 0644 deploy/logind.conf.d/90-bobs-burgers.conf /etc/systemd/logind.conf.d/90-bobs-burgers.conf
systemctl restart systemd-logind

update-grub
update-initramfs -u -k all

echo "Bob's Burgers appliance installed."
echo "Place local media under /media/bobs-burgers and generate data/library.json before rebooting."
