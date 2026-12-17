#!/bin/bash
set -u

PROJECTS=("/opt/bobs-burgers" "/opt/BobsBurgersPlayer")
MARKER=""

for project in "${PROJECTS[@]}"; do
    if [ -d "$project" ]; then
        MARKER="$project/data/editing_mode.marker"
        mkdir -p "$(dirname "$MARKER")"
        break
    fi
done

if [ -z "$MARKER" ]; then
    MARKER="/opt/bobs-burgers/data/editing_mode.marker"
    mkdir -p "$(dirname "$MARKER")"
fi

printf 'Recovery requested. Remove this file to resume kiosk playback.\n' > "$MARKER"

systemctl disable --now bobs-burgers.service 2>/dev/null || true
systemctl stop bobs-burgers.service 2>/dev/null || true
systemctl kill --kill-who=all bobs-burgers.service 2>/dev/null || true

pkill -TERM -u bobs mpv 2>/dev/null || true
sleep 1
pkill -KILL -u bobs mpv 2>/dev/null || true

rm -f /etc/lightdm/lightdm.conf.d/90-bobs-burgers.conf
rm -f /etc/grub.d/50_bobs-burgers.cfg

systemctl unmask getty@tty1.service getty@tty2.service getty@tty3.service \
    plymouth-start.service plymouth-quit.service plymouth-quit-wait.service \
    lightdm.service 2>/dev/null || true

systemctl enable getty@tty1.service 2>/dev/null || true
systemctl enable plymouth-start.service plymouth-quit.service plymouth-quit-wait.service 2>/dev/null || true
systemctl set-default graphical.target
systemctl enable lightdm 2>/dev/null || true

update-grub 2>/dev/null || true
update-initramfs -u 2>/dev/null || true

systemctl stop lightdm 2>/dev/null || true
loginctl terminate-seat seat0 2>/dev/null || true
systemctl set-default graphical.target
systemctl start lightdm 2>/dev/null || systemctl start display-manager 2>/dev/null || true
