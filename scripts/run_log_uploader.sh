#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$HOME/.config/snowball/log-uploader.env"
if [[ ! -r "$ENV_FILE" ]]; then
  echo "[log-uploader] Missing $ENV_FILE" >&2
  exit 2
fi
set -a
source "$ENV_FILE"
set +a
exec /usr/local/bin/python3 "$ROOT/scripts/log_uploader.py" --log-dir "$ROOT/logs" --interval 900
