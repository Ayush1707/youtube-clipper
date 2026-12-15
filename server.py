#!/usr/bin/env python3
"""Local web server for clipping YouTube videos by start/end timestamps."""

from __future__ import annotations

import json
import mimetypes
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

PORT = int(os.environ.get("PORT", "8765"))

# Ensure Homebrew binaries are discoverable regardless of shell PATH
EXTRA_PATHS = ["/opt/homebrew/bin", "/usr/local/bin"]
ENV = os.environ.copy()
ENV["PATH"] = ":".join(EXTRA_PATHS + [ENV.get("PATH", "")])


def find_bin(name: str) -> str | None:
    return shutil.which(name, path=ENV["PATH"])


def parse_timestamp(value: str) -> float:
    """Parse HH:MM:SS, MM:SS, or SS (with optional decimals) into seconds."""
    text = value.strip()
    if not text:
        raise ValueError("Timestamp cannot be empty.")

    parts = text.split(":")
    if len(parts) > 3:
        raise ValueError(f"Invalid timestamp format: {value!r}")

    try:
        nums = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp format: {value!r}") from exc

    if any(n < 0 for n in nums):
        raise ValueError("Timestamps cannot be negative.")

    if len(nums) == 1:
        return nums[0]
    if len(nums) == 2:
        minutes, seconds = nums
        return minutes * 60 + seconds
    hours, minutes, seconds = nums
    return hours * 3600 + minutes * 60 + seconds


def format_ts_for_filename(seconds: float) -> str:
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h:02d}h{m:02d}m{s:02d}s"
    return f"{m:02d}m{s:02d}s"


def sanitize_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/*?:"<>|]+', "", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:80] or "clip"


def is_valid_url(url: str) -> bool:
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


class ClipperHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        sys.stderr.write(f"[{self.log_date_time_string()}] {format % args}\n")

    def send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path in ("/", "/index.html"):
            index_path = BASE_DIR / "index.html"
            content = index_path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
            return

        if parsed.path == "/api/health":
            self.send_json(
                {
                    "ok": True,
                    "yt_dlp": bool(find_bin("yt-dlp")),
                    "ffmpeg": bool(find_bin("ffmpeg")),
                    "downloads_dir": str(DOWNLOADS_DIR),
                }
            )
            return

        if parsed.path == "/api/downloads":
            files = []
            for p in sorted(
                DOWNLOADS_DIR.iterdir(),
                key=lambda x: x.stat().st_mtime,
                reverse=True,
            ):
                if p.is_file() and not p.name.startswith("."):
                    stat = p.stat()
                    files.append(
                        {
                            "filename": p.name,
                            "size_bytes": stat.st_size,
                            "modified": stat.st_mtime,
                            "download_url": f"/downloads/{quote(p.name)}",
                        }
                    )
            self.send_json({"files": files[:30]})
            return

        if parsed.path == "/api/info":
            params = parse_qs(parsed.query)
            url = (params.get("url") or [""])[0].strip()
            if not is_valid_url(url):
                self.send_json({"error": "Please enter a valid YouTube URL."}, 400)
                return

            yt_dlp = find_bin("yt-dlp")
            if not yt_dlp:
                self.send_json({"error": "yt-dlp is not installed."}, 500)
                return

            try:
                proc = subprocess.run(
                    [yt_dlp, "--dump-json", "--no-playlist", url],
                    capture_output=True,
                    text=True,
                    env=ENV,
                    timeout=30,
                )
                if proc.returncode != 0:
                    msg = (proc.stderr or proc.stdout or "Failed to fetch video info.").strip()
                    self.send_json({"error": msg.splitlines()[-1]}, 400)
                    return

                info = json.loads(proc.stdout)
                live_status = info.get("live_status")
                is_live = bool(info.get("is_live"))

                if live_status == "post_live":
                    ready_to_download = False
                    status_level = "not_ready"
                    status_label = "Not ready — Processing by YouTube"
                    status_message = (
                        "This livestream recently ended and YouTube is still processing it. "
                        "Clips may fail or come out empty — try again later."
                    )
                elif live_status == "is_upcoming":
                    ready_to_download = False
                    status_level = "not_ready"
                    status_label = "Not ready — Upcoming"
                    status_message = "This video hasn't started yet and cannot be downloaded."
                elif live_status == "is_live" or is_live:
                    ready_to_download = False
                    status_level = "warning"
                    status_label = "Live Stream"
                    status_message = (
                        "This video is currently live. Clipping specific timestamps may fail "
                        "until the stream ends and finishes processing."
                    )
                else:
                    ready_to_download = True
                    status_level = "ready"
                    status_label = "Ready to download"
                    status_message = "Video is fully processed and ready to clip."

                self.send_json(
                    {
                        "title": info.get("title", "Unknown title"),
                        "duration": info.get("duration"),
                        "thumbnail": info.get("thumbnail"),
                        "uploader": info.get("uploader"),
                        "live_status": live_status,
                        "ready_to_download": ready_to_download,
                        "status_level": status_level,
                        "status_label": status_label,
                        "status_message": status_message,
                    }
                )
            except subprocess.TimeoutExpired:
                self.send_json({"error": "Timed out fetching video info."}, 504)
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
            return

        if parsed.path.startswith("/downloads/"):
            raw_name = unquote(parsed.path[len("/downloads/"):])
            safe_name = Path(raw_name).name
            file_path = DOWNLOADS_DIR / safe_name
            if not file_path.is_file():
                self.send_json({"error": "File not found."}, 404)
                return

            mime, _ = mimetypes.guess_type(str(file_path))
            size = file_path.stat().st_size
            self.send_response(200)
            self.send_header("Content-Type", mime or "application/octet-stream")
            self.send_header("Content-Length", str(size))
            # HTTP headers must be latin-1; use an ASCII fallback plus RFC 5987 UTF-8 name
            ascii_name = safe_name.encode("ascii", "ignore").decode("ascii").strip() or "clip.mp4"
            utf8_name = quote(safe_name)
            self.send_header(
                "Content-Disposition",
                f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{utf8_name}",
            )
            self.end_headers()
            with file_path.open("rb") as f:
                shutil.copyfileobj(f, self.wfile)
            return

        self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/clip":
            self.send_json({"error": "Not found"}, 404)
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length)
            data = json.loads(raw_body.decode("utf-8"))
        except Exception:
            self.send_json({"error": "Invalid JSON body."}, 400)
            return

        url = str(data.get("url", "")).strip()
        start_raw = str(data.get("start", "")).strip()
        end_raw = str(data.get("end", "")).strip()
        quality = str(data.get("quality", "best")).strip()
        exact_cuts = bool(data.get("exact_cuts", True))

        if not is_valid_url(url):
            self.send_json({"error": "Please enter a valid YouTube URL."}, 400)
            return

        try:
            start_sec = parse_timestamp(start_raw)
            end_sec = parse_timestamp(end_raw)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return

        if end_sec <= start_sec:
            self.send_json(
                {"error": "End time must be greater than start time."}, 400
            )
            return

        yt_dlp = find_bin("yt-dlp")
        ffmpeg = find_bin("ffmpeg")
        if not yt_dlp or not ffmpeg:
            self.send_json(
                {"error": "yt-dlp and ffmpeg must both be installed."}, 500
            )
            return

        # Fetch title quickly for a clean filename
        title = "youtube_clip"
        try:
            title_proc = subprocess.run(
                [yt_dlp, "--print", "%(title)s", "--no-playlist", url],
                capture_output=True,
                text=True,
                env=ENV,
                timeout=20,
            )
            if title_proc.returncode == 0 and title_proc.stdout.strip():
                title = sanitize_filename(title_proc.stdout.strip().splitlines()[0])
        except Exception:
            pass

        ts_tag = f"{format_ts_for_filename(start_sec)}-{format_ts_for_filename(end_sec)}"
        unique_suffix = int(time.time())
        base_name = f"{title}_{ts_tag}_{unique_suffix}"
        out_template = str(DOWNLOADS_DIR / f"{base_name}.%(ext)s")

        cmd = [
            yt_dlp,
            "--no-playlist",
            "--no-part",
            "--ffmpeg-location",
            ffmpeg,
            "--download-sections",
            f"*{start_sec}-{end_sec}",
            "--downloader-args",
            "ffmpeg_i:-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
        ]

        if exact_cuts:
            cmd.append("--force-keyframes-at-cuts")

        if quality == "audio":
            cmd.extend(["-x", "--audio-format", "mp3", "--audio-quality", "0"])
            # Plain DASH audio avoids HLS, which YouTube resets often on long streams
            fmt = "bestaudio[protocol!*=m3u8]/bestaudio"
            cmd.extend(["-f", fmt])
        else:
            # Prefer non-HLS (DASH/https) streams: HLS (m3u8) is what hangs/resets
            # on long livestream replays. Fall back to anything if none exist.
            if quality == "1080":
                height = "[height<=1080]"
            elif quality == "720":
                height = "[height<=720]"
            else:
                height = ""
            fmt = (
                f"bestvideo{height}[ext=mp4][protocol!*=m3u8]+bestaudio[ext=m4a][protocol!*=m3u8]"
                f"/bestvideo{height}[protocol!*=m3u8]+bestaudio[protocol!*=m3u8]"
                f"/best{height}[protocol!*=m3u8]"
                f"/bestvideo{height}+bestaudio/best{height}"
            )
            cmd.extend(["-f", fmt, "--merge-output-format", "mp4"])

        cmd.extend(["-o", out_template, url])

        ATTEMPT_TIMEOUT = 240  # seconds per attempt; kills the whole process group
        MAX_ATTEMPTS = 3
        RETRYABLE = ("code 202", "Connection reset", "timed out", "Connection refused", "HTTP Error 5")

        last_err = "Download failed."
        succeeded = False
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                # New session so we can kill yt-dlp AND its ffmpeg child on timeout
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=ENV,
                    start_new_session=True,
                )
                try:
                    stdout, stderr = proc.communicate(timeout=ATTEMPT_TIMEOUT)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.communicate()
                    last_err = f"Attempt {attempt} timed out after {ATTEMPT_TIMEOUT}s (YouTube stream stalled)."
                    sys.stderr.write(last_err + "\n")
                    # Clean up partial files from this attempt before retrying
                    for stray in DOWNLOADS_DIR.glob(f"{base_name}.*"):
                        stray.unlink(missing_ok=True)
                    if attempt < MAX_ATTEMPTS:
                        time.sleep(2 * attempt)
                        continue
                    break
            except Exception as exc:
                self.send_json({"error": str(exc)}, 500)
                return

            if proc.returncode == 0:
                succeeded = True
                break

            raw_err = (stderr or stdout or "Download failed.").strip()
            sys.stderr.write(f"yt-dlp attempt {attempt} failed:\n{raw_err}\n")
            err_lines = [line.strip() for line in raw_err.splitlines() if line.strip()]
            last_err = " | ".join(err_lines[-3:]) if err_lines else "Download failed."

            for stray in DOWNLOADS_DIR.glob(f"{base_name}.*"):
                stray.unlink(missing_ok=True)

            if attempt < MAX_ATTEMPTS and any(tok in raw_err for tok in RETRYABLE):
                sys.stderr.write(f"Retrying (attempt {attempt + 1}/{MAX_ATTEMPTS})...\n")
                time.sleep(2 * attempt)
                continue
            break

        if not succeeded:
            self.send_json(
                {"error": f"{last_err} (tried {attempt} time(s))"},
                500,
            )
            return

        # Locate the generated file
        matches = list(DOWNLOADS_DIR.glob(f"{base_name}.*"))
        if not matches:
            self.send_json(
                {"error": "Clip finished but output file could not be found."}, 500
            )
            return

        output_file = matches[0]

        # Reject empty output (e.g. live stream time not yet available)
        expected_kind = "audio" if quality == "audio" else "video"
        has_media = False
        if output_file.stat().st_size > 5000:
            probe = subprocess.run(
                [find_bin("ffprobe") or "ffprobe", "-v", "error",
                 "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(output_file)],
                capture_output=True, text=True, env=ENV, timeout=30,
            )
            kinds = set(probe.stdout.split())
            has_media = expected_kind in kinds
        if not has_media:
            for stray in DOWNLOADS_DIR.glob(f"{base_name}.*"):
                stray.unlink(missing_ok=True)
            self.send_json(
                {"error": f"The clip came out empty (no {expected_kind}). If this is a live stream, "
                          "the requested time may not be recorded yet. Try again later "
                          "or pick an earlier time."},
                500,
            )
            return

        self.send_json(
            {
                "filename": output_file.name,
                "size_bytes": output_file.stat().st_size,
                "download_url": f"/downloads/{quote(output_file.name)}",
                "saved_path": str(output_file),
            }
        )


def main() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), ClipperHandler)
    print(f"YouTube Clipper running at http://127.0.0.1:{PORT}")
    print(f"Clips are saved to: {DOWNLOADS_DIR}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
