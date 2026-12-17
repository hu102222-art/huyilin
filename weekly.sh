#!/bin/sh
set -eu
cd "$(dirname "$0")"
stamp=$(TZ=Asia/Shanghai date +%F)
exec python3 radar.py --out "reports/$stamp.md" --ris "reports/$stamp.ris" --state reports/seen.json
