# YouTube Clipper

Download any timestamp range (clip) from a YouTube video on your computer — without downloading the whole video.

---

## Quick Start (3 Steps — No Coding Required)

1. Click the green **`<> Code`** button at the top of this page → **Download ZIP**, then unzip the folder.
2. Open the unzipped folder and double-click:
   - **Mac:** `YouTube Clipper.command`
     *(If macOS says it can't be opened, right-click it → **Open** → **Open**.)*
   - **Windows:** `YouTube Clipper.bat`
     *(If Windows asks, click **More info → Run anyway**.)*
3. On the first run, it automatically installs everything it needs (`yt-dlp`, `ffmpeg`, and Python on Windows), then opens YouTube Clipper in your browser.

---

## How to Use

1. **Paste a YouTube link** — the tool automatically checks if the video is ready to download (or still being processed by YouTube).
2. **Enter Start Time and End Time** (for example `1:15` to `1:45` or `27:01` to `27:11`).
3. **Pick Quality** (`1080p MP4` is selected by default) and click **Download Clip**.
4. Your clip downloads in the browser and is also saved in the `downloads/` folder.

To stop the tool, just close the terminal window (or press **`Ctrl + C`**).

---

## Troubleshooting

- **Video says "Not ready — Processing by YouTube"?** That happens right after a livestream ends. Wait a bit and click **Check Status** again.
- **Port 8765 already in use?** Run `PORT=9000 ./start.sh` (Mac/Linux) or set `PORT=9000` before running `YouTube Clipper.bat` (Windows).
- **Downloads stop working after a few months?** YouTube updates periodically — run `brew upgrade yt-dlp` (Mac) or `winget upgrade yt-dlp.yt-dlp` (Windows).

<!-- TEMP update-test line, will be reverted -->
