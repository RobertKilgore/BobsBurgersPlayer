#!/bin/bash
set -e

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
