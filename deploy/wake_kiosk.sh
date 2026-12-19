#!/bin/bash
set -e

pkill -TERM -x light-locker 2>/dev/null || true
pkill -TERM -u lightdm lightdm-gtk-greeter 2>/dev/null || true

while read -r session uid user seat rest; do
  if [[ "$seat" == "seat0" && "$user" == "lightdm" ]]; then
    loginctl terminate-session "$session" 2>/dev/null || true
  fi
done < <(loginctl list-sessions --no-legend)

bobs_session=""
while read -r session uid user seat rest; do
  if [[ "$user" == "bobs" && "$seat" == "seat0" ]]; then
    bobs_session="$session"
    break
  fi
done < <(loginctl list-sessions --no-legend)

if [[ -n "$bobs_session" ]]; then
  loginctl activate "$bobs_session"
  exit 0
fi

systemctl restart lightdm
