#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $# -le 1 && ( $# -eq 0 || "$1" == --restart ) ]] || { echo '用法: ./update-config.sh [--restart]' >&2; exit 1; }
# Legacy entry point: successful refreshes already reload the running core safely.
if [[ -n "$(docker compose ps --status running -q updater 2>/dev/null || true)" ]]; then
  exec ./setup.sh --refresh
fi
exec ./setup.sh
