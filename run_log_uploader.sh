#!/bin/bash
set -eu

cd "$HOME/src/trading"
exec >> "$HOME/src/trading/log_uploader_launchd.log" 2>&1

echo "===== $(date) log uploader start ====="
export SSL_CERT_FILE="$(/usr/local/bin/python3 -m certifi)"

set -a
source "$HOME/.config/snowball/log-uploader.env"
set +a

exec /usr/local/bin/python3 \
  "$HOME/src/trading/log_uploader.py" \
  --log-dir "$HOME/src/trading/logs" \
  --once
