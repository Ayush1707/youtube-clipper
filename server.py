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
import tempfile
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

BASE_DIR = Path(__file__).resolve().parent
DOWNLOADS_DIR = BASE_DIR / "downloads"
DOWNLOADS_DIR.mkdir(exist_ok=True)

PORT = int(os.environ.get("PORT", "8765"))
MAX_CLIP_SECONDS = int(os.environ.get("MAX_CLIP_SECONDS", "1800"))  # 30 min max per clip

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


class ClipError(Exception):
    """A clip could not be produced; the message is shown to the user."""


class FragmentUnavailable(Exception):
    """The stream has no DASH fragments, so the normal download path must be used."""


def get_live_status(yt_dlp: str, url: str) -> str | None:
    try:
        proc = subprocess.run(
            [yt_dlp, "--no-playlist", "--skip-download", "--print", "live_status", url],
            capture_output=True, text=True, env=ENV, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return None
    if proc.returncode != 0:
        return None
    lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    return lines[-1] if lines else None


def fetch_url(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(dest, "wb") as f:
        shutil.copyfileobj(resp, f)


def probe_fragment(path: Path) -> tuple[float, float]:
    """Return (start_time, duration_field) for a downloaded fragment, as reported by ffprobe."""
    proc = subprocess.run(
        [find_bin("ffprobe") or "ffprobe", "-v", "error", "-show_entries",
         "format=start_time,duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, env=ENV, timeout=30,
    )
    parts = [p for p in proc.stdout.strip().split(",") if p]
    if proc.returncode != 0 or len(parts) < 2:
        raise ClipError("Could not read a downloaded stream fragment.")
    return float(parts[0]), float(parts[1])


def fragment_length(start: float, field: float) -> float:
    """Fragments are ~5 s; ffprobe may report the end time instead of the duration."""
    for candidate in (field - start, field):
        if 1.0 <= candidate <= 30.0:
            return candidate
    return 5.0


def clip_from_fragments(yt_dlp: str, url: str, start_sec: float, end_sec: float,
                        quality: str, out_path: Path) -> None:
    """Clip a post-live (manifestless) replay by fetching its DASH fragments directly.

    yt-dlp's --download-sections cannot cut these streams, so we read the fragment
    list from yt-dlp's metadata and stitch/trim the needed fragments with ffmpeg.
    Raises FragmentUnavailable if the stream isn't fragment-based, ClipError on failure.
    """
    audio_only = quality == "audio"
    if audio_only:
        fmt = "bestaudio[protocol!*=m3u8]/bestaudio"
    else:
        height = {"1080": "[height<=1080]", "720": "[height<=720]"}.get(quality, "")
        fmt = f"bestvideo{height}+bestaudio/best{height}"

    proc = subprocess.run(
        [yt_dlp, "--no-playlist", "--skip-download", "--dump-json", "-f", fmt, url],
        capture_output=True, text=True, env=ENV, timeout=120,
    )
    if proc.returncode != 0:
        raise ClipError("Could not read stream details for this video.")
    info = json.loads(proc.stdout)
    selected = info.get("requested_formats") or [info]

    audio = next((f for f in selected
                  if f.get("vcodec") in (None, "none") and f.get("acodec") not in (None, "none")), None)
    video = None if audio_only else next(
        (f for f in selected if f.get("vcodec") not in (None, "none")), None)

    if not audio or not audio.get("fragments") or (not audio_only and (not video or not video.get("fragments"))):
        raise FragmentUnavailable()

    audio_frags = audio["fragments"]
    video_frags = video["fragments"] if video else None
    total = min(len(audio_frags), len(video_frags) if video_frags else len(audio_frags))
    ref_frags = video_frags or audio_frags

    tmp = Path(tempfile.mkdtemp(prefix="clipfrag_"))
    try:
        # Find which fragment holds start_sec, with one fragment of margin on each side
        ref_index = min(total - 1, max(0, int(start_sec // 5)))
        sample = tmp / "sample"
        fetch_url(ref_frags[ref_index]["url"], sample)
        sample_start, sample_field = probe_fragment(sample)
        frag_len = fragment_length(sample_start, sample_field)
        shift = round((start_sec - sample_start) / frag_len)
        first = max(0, ref_index + shift - 1)
        last = min(total - 1, first + int((end_sec - start_sec) // frag_len) + 3)

        a_paths, v_paths = [], []
        for idx in range(first, last + 1):
            ap = tmp / f"a_{idx}"
            fetch_url(audio_frags[idx]["url"], ap)
            a_paths.append(ap)
            if video_frags:
                vp = tmp / f"v_{idx}"
                fetch_url(video_frags[idx]["url"], vp)
                v_paths.append(vp)

        a_start = probe_fragment(a_paths[0])[0]
        v_start = probe_fragment(v_paths[0])[0] if v_paths else a_start

        clip_len = end_sec - start_sec
        cmd = [find_bin("ffmpeg") or "ffmpeg", "-y", "-loglevel", "error"]
        for p in v_paths:
            cmd += ["-i", str(p)]
        for p in a_paths:
            cmd += ["-i", str(p)]

        n_v, n_a = len(v_paths), len(a_paths)
        filters = []
        if v_paths:
            v_in = "".join(f"[{i}:v:0]" for i in range(n_v))
            filters.append(
                f"{v_in}concat=n={n_v}:v=1:a=0,"
                f"trim=start={max(0.0, start_sec - v_start):.3f}:duration={clip_len:.3f},"
                f"setpts=PTS-STARTPTS[v]"
            )
        a_in = "".join(f"[{n_v + i}:a:0]" for i in range(n_a))
        filters.append(
            f"{a_in}concat=n={n_a}:v=0:a=1,"
            f"atrim=start={max(0.0, start_sec - a_start):.3f}:duration={clip_len:.3f},"
            f"asetpts=PTS-STARTPTS[a]"
        )
        cmd += ["-filter_complex", ";".join(filters), "-map", "[a]"]
        if v_paths:
            cmd += ["-map", "[v]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-preset", "fast", "-crf", "20", "-c:a", "aac", "-b:a", "128k",
                    "-movflags", "+faststart"]
        else:
            cmd += ["-vn", "-c:a", "libmp3lame", "-q:a", "0"]
        cmd.append(str(out_path))

        run = subprocess.run(cmd, capture_output=True, text=True, env=ENV, timeout=900)
        if run.returncode != 0:
            out_path.unlink(missing_ok=True)
            raise ClipError("Could not assemble the clip from the stream fragments.")

        # Verify the output really has the expected media and length
        ffprobe = find_bin("ffprobe") or "ffprobe"
        kinds = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out_path)],
            capture_output=True, text=True, env=ENV, timeout=30,
        ).stdout.split()
        dur_out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out_path)],
            capture_output=True, text=True, env=ENV, timeout=30,
        ).stdout.strip()
        expected = "audio" if audio_only else "video"
        if expected not in kinds or not dur_out or abs(float(dur_out) - clip_len) > 1.0:
            out_path.unlink(missing_ok=True)
            raise ClipError("The clip came out incomplete. The stream may not be available yet — try again later.")
    except (ClipError, FragmentUnavailable):
        raise
    except Exception as exc:
        raise ClipError(f"Could not download the stream fragments: {exc}") from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
                    # Clipped straight from the stream fragments, so downloads work now
                    ready_to_download = True
                    status_level = "warning"
                    status_label = "Replay still processing"
                    status_message = (
                        "This livestream just ended. Clips are cut directly from the stream, "
                        "so you can download now. If a clip fails, try again in a few minutes."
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

    def send_clip_result(self, output_file: Path) -> None:
        self.send_json(
            {
                "filename": output_file.name,
                "size_bytes": output_file.stat().st_size,
                "download_url": f"/downloads/{quote(output_file.name)}",
                "saved_path": str(output_file),
            }
        )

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

        if (end_sec - start_sec) > MAX_CLIP_SECONDS:
            max_min = MAX_CLIP_SECONDS // 60
            self.send_json(
                {"error": f"Clip length cannot exceed {max_min} minutes."}, 400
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

        # yt-dlp's section download can't cut post-live replays, so clip those from fragments
        if get_live_status(yt_dlp, url) == "post_live":
            ext = "mp3" if quality == "audio" else "mp4"
            fragment_out = DOWNLOADS_DIR / f"{base_name}.{ext}"
            try:
                clip_from_fragments(yt_dlp, url, start_sec, end_sec, quality, fragment_out)
            except FragmentUnavailable:
                pass  # no fragment streams for this format; use the normal path below
            except ClipError as exc:
                self.send_json({"error": str(exc)}, 500)
                return
            else:
                self.send_clip_result(fragment_out)
                return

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

        self.send_clip_result(output_file)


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
