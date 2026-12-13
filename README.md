# YouTube Clipper

A lightweight local web tool to download a specific timestamp range (clip) from any YouTube video — without downloading the entire video.

---

## 1. Prerequisites

You only need three free tools installed once on your computer:

- **Python 3** (pre-installed on macOS)
- **yt-dlp** (fetches the YouTube stream)
- **ffmpeg** (cuts the exact timestamp range)

### macOS (recommended via Homebrew)
```bash
brew install yt-dlp ffmpeg
```

### Windows (via winget)
```powershell
winget install yt-dlp.yt-dlp
winget install Gyan.FFmpeg
```
*(Restart your terminal after installing so `yt-dlp` and `ffmpeg` are on your PATH.)*

### Linux (Ubuntu / Debian)
```bash
sudo apt update && sudo apt install -y ffmpeg python3
pip install -U yt-dlp
```

---

## 2. How to Start the Tool

1. Unzip `yt-clipper.zip` anywhere on your computer.
2. Open a terminal inside the `yt-clipper` folder.

**On macOS / Linux:**
```bash
chmod +x start.sh
./start.sh
```
This starts the local server at `http://127.0.0.1:8765` and opens it in your browser automatically.

**On Windows (or manual start on any OS):**
```bash
python3 server.py
```
*(Use `python server.py` if `python3` isn't mapped on Windows.)*  
Then open `http://127.0.0.1:8765` in your browser.

---

## 3. How to Download a Clip

1. **Paste the YouTube URL** into the **YouTube URL** field.
   - *(Optional)* Click **Preview** to see the video title, thumbnail, and total duration.
2. **Enter Start Time and End Time** in `MM:SS`, `HH:MM:SS`, or seconds (for example `1:15` to `1:45`, or `2:12:33` to `2:12:43`).
3. **Choose Format & Quality** (`1080p (MP4)` is selected by default; you can also pick `Best Video`, `720p`, or `Audio Only (MP3)`).
4. **Frame-accurate cuts** (checked by default) ensures the clip starts and ends on the exact second you asked for.
5. Click **Download Clip**.
   - The file will download automatically in your browser.
   - A copy is also saved inside the `downloads/` folder next to `server.py`, and appears under **Recent Clips** on the page.

---

## 4. How to Stop the Tool

Go back to the terminal window where it is running and press **`Ctrl + C`**.

---

## 5. Tips & Troubleshooting

- **Port 8765 already in use?** Start on a different port:
  ```bash
  PORT=9000 ./start.sh
  ```
- **Very long videos / livestream replays (several hours):** Seeking deep into multi-hour videos can take 1–2 minutes, and YouTube occasionally resets the connection. The tool automatically retries up to 3 times.
- **`yt-dlp` stops working after a few months?** YouTube updates its site periodically. Update `yt-dlp` with:
  ```bash
  brew upgrade yt-dlp   # macOS
  # or: yt-dlp -U
  ```
