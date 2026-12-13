#!/usr/bin/env bash
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-8765}"
(sleep 1 && open "http://127.0.0.1:${PORT}") &
exec python3 "${DIR}/server.py"
