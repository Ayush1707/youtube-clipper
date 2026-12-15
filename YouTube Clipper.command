#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-8765}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "=========================================="
echo "         YouTube Clipper (macOS)          "
echo "=========================================="
echo ""

# Check & auto-install yt-dlp and ffmpeg if missing
MISSING=()
command -v yt-dlp >/dev/null 2>&1 || MISSING+=("yt-dlp")
command -v ffmpeg >/dev/null 2>&1 || MISSING+=("ffmpeg")

if [ ${#MISSING[@]} -gt 0 ]; then
  echo "First-time setup: installing ${MISSING[*]}..."
  echo "(This only happens once and may take a couple of minutes.)"
  echo ""

  if ! command -v brew >/dev/null 2>&1; then
    echo "Installing Homebrew (macOS package manager)..."
    /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
  fi

  brew install "${MISSING[@]}"
  echo ""
  echo "Setup complete!"
  echo ""
fi

# If already running on this port, just open the browser
if curl -s -m 2 "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then
  echo "YouTube Clipper is already running — opening in your browser..."
  open "http://127.0.0.1:${PORT}"
  exit 0
fi

echo "Starting YouTube Clipper at http://127.0.0.1:${PORT}"
echo "Keep this window open while using the tool. Press Ctrl+C (or close this window) to stop."
echo ""

(sleep 1 && open "http://127.0.0.1:${PORT}") &
exec python3 "${DIR}/server.py"
