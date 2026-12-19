#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

PROJECT=/opt/bobs-burgers
if [[ ! -d "$PROJECT" ]]; then
  echo "Project directory not found: $PROJECT" >&2
  exit 1
fi

install -m 0644 "$PROJECT/deploy/mpv-performance.conf" /etc/mpv.conf
systemctl restart bobs-burgers.service

echo "MPV software-playback optimization profile applied."
