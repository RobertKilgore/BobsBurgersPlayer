#!/bin/bash
set -e

for session in $(loginctl list-sessions --no-legend | awk '$3 == "bobs" && $4 == "seat0" { print $1 }'); do
  loginctl activate "$session" 2>/dev/null || true
  exit 0
done

exit 1
