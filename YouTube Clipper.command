#!/usr/bin/env bash
set -e

DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-8765}"
REPO="Ayush1707/youtube-clipper"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

echo "=========================================="
echo "         YouTube Clipper (macOS)          "
echo "=========================================="
echo ""

# Check for updates directly from GitHub ZIP (no API rate limit, skips if offline)
echo "Checking for updates..."
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

UPDATED=0
if curl -fsSL -m 8 "https://github.com/${REPO}/archive/refs/heads/main.zip" -o "${TMP_DIR}/main.zip" 2>/dev/null \
   && unzip -q "${TMP_DIR}/main.zip" -d "${TMP_DIR}" 2>/dev/null; then
  SRC="${TMP_DIR}/youtube-clipper-main"
  APP_FILES=(server.py index.html README.md start.sh "YouTube Clipper.command" "YouTube Clipper.bat")
  HAS_UPDATE=0
  for f in "${APP_FILES[@]}"; do
    if [ -f "${SRC}/${f}" ]; then
      if [ ! -f "${DIR}/${f}" ] || ! cmp -s "${SRC}/${f}" "${DIR}/${f}"; then
        HAS_UPDATE=1
        break
      fi
    fi
  done

  if [ "$HAS_UPDATE" -eq 1 ]; then
    echo ""
    echo ">>> A new update for YouTube Clipper is available! <<<"
    read -r -p "Update now? (Your saved clips in downloads/ will be kept) [Y/n]: " REPLY
    REPLY="${REPLY:-Y}"
    if [[ "$REPLY" =~ ^[Yy]$ ]]; then
      for f in "${APP_FILES[@]}"; do
        [ -f "${SRC}/${f}" ] && cp "${SRC}/${f}" "${DIR}/${f}"
      done
      chmod +x "${DIR}/YouTube Clipper.command" "${DIR}/server.py" "${DIR}/start.sh" 2>/dev/null || true
      UPDATED=1
      echo "Updated successfully!"
      echo ""
    else
      echo "Skipped update — continuing with current version."
      echo ""
    fi
  else
    echo "You're on the latest version."
    echo ""
  fi
else
  echo "Could not check for updates (offline) — continuing."
  echo ""
fi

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

# If we just updated and an old server is running on this port, restart it
if [ "$UPDATED" -eq 1 ]; then
  OLD_PIDS="$(lsof -tiTCP:${PORT} -sTCP:LISTEN 2>/dev/null || true)"
  if [ -n "$OLD_PIDS" ]; then
    kill $OLD_PIDS 2>/dev/null || true
    sleep 1
  fi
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
