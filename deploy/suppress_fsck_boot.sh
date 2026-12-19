#!/bin/bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run this command with sudo." >&2
  exit 1
fi

if grep -q '^quiet_boot="0"$' /etc/grub.d/10_linux; then
  sed -i 's/^quiet_boot="0"$/quiet_boot="1"/' /etc/grub.d/10_linux
fi

FSCK_FUNCTIONS=/usr/share/initramfs-tools/scripts/functions
if grep -q 'spinner="-C"' "$FSCK_FUNCTIONS"; then
  sed -i 's/spinner="-C"/spinner=""/' "$FSCK_FUNCTIONS"
fi

python3 - "$FSCK_FUNCTIONS" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
text = path.read_text()
pattern = re.compile(
    r'\s*log_begin_msg "Checking \$NAME file system"\n'
    r'\s+logsave -a \$FSCK_LOGFILE fsck ([^\n]+)\n'
    r'\s+FSCKCODE=\$\?\n'
    r'\s+log_end_msg\n'
)
text = pattern.sub(
    lambda match: (
        '            FSCKCODE=0\n'
        '            fsck ' + match.group(1)
        + ' >>"$FSCK_LOGFILE" 2>&1\n'
        '            FSCKCODE=$?\n'
    ),
    text,
)
path.write_text(text)
PY

mkdir -p /etc/default/grub.d
if [[ -f /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg ]]; then
  install -m 0644 /opt/bobs-burgers/deploy/grub/50_bobs-burgers.cfg \
    /etc/default/grub.d/50_bobs-burgers.cfg
fi

update-grub
update-initramfs -u -k all

echo "Filesystem check text suppressed; fsck remains enabled and logs to /run/initramfs/fsck.log."
