#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

PROJECT=/opt/bobs-burgers
PYTHON_SOURCE="$PROJECT/player/mpv_ipc.py"

if [[ ! -f "$PROJECT/deploy/mpv-performance.conf" ]]; then
  echo "MPV performance config is missing." >&2
  exit 1
fi

python3 - "$PYTHON_SOURCE" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text()
old = '*(["--vo=gpu", "--gpu-context=x11egl"] if sys.platform.startswith("linux") else [])'
new = '*(["--vo=gpu", "--gpu-context=x11egl", "--include=/opt/bobs-burgers/deploy/mpv-performance.conf"] if sys.platform.startswith("linux") else [])'
if old not in text:
    raise SystemExit("Expected Linux MPV argument list not found")
path.write_text(text.replace(old, new, 1))
PY

python3 -m compileall -q "$PROJECT/player"
chown -R bobs:bobs "$PROJECT"
systemctl reset-failed bobs-burgers.service 2>/dev/null || true
systemctl restart bobs-burgers.service

echo "Linux MPV playback optimization applied."
