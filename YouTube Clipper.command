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

# Check for updates from GitHub (skips silently if offline)
VERSION_FILE="${DIR}/.version"
REMOTE_SHA="$(curl -fsSL -m 4 "https://api.github.com/repos/${REPO}/commits/main" 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('sha',''))" 2>/dev/null || true)"

if [ -n "$REMOTE_SHA" ]; then
  if [ ! -f "$VERSION_FILE" ]; then
    echo "$REMOTE_SHA" > "$VERSION_FILE"
  else
    LOCAL_SHA="$(cat "$VERSION_FILE" 2>/dev/null || true)"
    if [ "$LOCAL_SHA" != "$REMOTE_SHA" ]; then
      echo "A new update for YouTube Clipper is available!"
      read -r -p "Update now? (Your saved clips in downloads/ will be kept) [Y/n]: " REPLY
      REPLY="${REPLY:-Y}"
      if [[ "$REPLY" =~ ^[Yy]$ ]]; then
        echo "Downloading update..."
        TMP_DIR="$(mktemp -d)"
        if curl -fsSL -m 30 "https://github.com/${REPO}/archive/refs/heads/main.zip" -o "${TMP_DIR}/main.zip" && unzip -q "${TMP_DIR}/main.zip" -d "${TMP_DIR}"; then
          SRC="${TMP_DIR}/youtube-clipper-main"
          for f in server.py index.html README.md start.sh "YouTube Clipper.command" "YouTube Clipper.bat"; do
            [ -f "${SRC}/${f}" ] && cp "${SRC}/${f}" "${DIR}/${f}"
          done
          chmod +x "${DIR}/YouTube Clipper.command" "${DIR}/server.py" "${DIR}/start.sh" 2>/dev/null || true
          echo "$REMOTE_SHA" > "$VERSION_FILE"
          rm -rf "$TMP_DIR"
          echo "Updated! Launching latest version..."
          echo ""
        else
          rm -rf "$TMP_DIR"
          echo "Update download failed — continuing with current version."
          echo ""
        fi
      fi
    fi
  fi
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
