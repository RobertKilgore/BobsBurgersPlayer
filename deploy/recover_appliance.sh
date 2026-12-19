#!/bin/bash
set -u

if [[ "${BOBS_BURGERS_RECOVERY_DETACHED:-0}" != 1 ]] && grep -qE '(^|/)bobs-burgers\.service($|/)' /proc/self/cgroup; then
    exec systemd-run --quiet --collect \
        --unit="bobs-burgers-recover-$$" \
        --setenv=BOBS_BURGERS_RECOVERY_DETACHED=1 \
        "$0"
fi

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
rm -f /etc/default/grub.d/50_bobs-burgers.cfg
rm -f /etc/grub.d/50_bobs-burgers.cfg
rm -f /etc/X11/xorg.conf.d/90-no-vt-switch.conf

systemctl unmask getty@tty1.service getty@tty2.service getty@tty3.service \
    plymouth-start.service plymouth-quit.service plymouth-quit-wait.service \
    lightdm.service 2>/dev/null || true

systemctl enable getty@tty1.service 2>/dev/null || true
systemctl enable plymouth-start.service plymouth-quit.service plymouth-quit-wait.service 2>/dev/null || true
systemctl set-default graphical.target
systemctl enable lightdm 2>/dev/null || true
update-grub 2>/dev/null || true
systemctl restart lightdm 2>/dev/null || systemctl start lightdm 2>/dev/null || true

for attempt in $(seq 1 30); do
    if systemctl is-active --quiet lightdm && [ -S /tmp/.X11-unix/X0 ]; then
        break
    fi
    sleep 1
done
