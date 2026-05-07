#!/usr/bin/env python3
"""
Koryo TV 24/7 YouTube Streamer
==============================
Streams movies and music videos from vod.koryo.tv to YouTube RTMP.
Auto-restarts on failure, skips news content, loops infinitely.

Usage:
    export YOUTUBE_STREAM_KEY="your-youtube-stream-key"
    python3 koryo_streamer.py

For permanent background operation, use the systemd service file.
"""

import os
import sys
import json
import time
import random
import signal
import logging
import subprocess
import threading
import requests
from datetime import datetime, timedelta
from pathlib import Path

# ============== CONFIGURATION ==============
YOUTUBE_STREAM_KEY = os.environ.get("YOUTUBE_STREAM_KEY", "")
YOUTUBE_RTMP_URL = os.environ.get("YOUTUBE_RTMP_URL", "rtmp://a.rtmp.youtube.com/live2")
KORYO_API_BASE = "https://vod.koryo.tv/api/v1"
VIDEO_QUALITY = os.environ.get("VIDEO_QUALITY", "720p")  # 1080p, 720p, 480p
BITRATE = os.environ.get("BITRATE", "4000k")
MAX_RETRIES = int(os.environ.get("MAX_RETRIES", "999999"))  # Virtually infinite
RESTART_DELAY = int(os.environ.get("RESTART_DELAY", "5"))   # Seconds before restart
LOOP_FOREVER = os.environ.get("LOOP_FOREVER", "true").lower() == "true"
SHUFFLE = os.environ.get("SHUFFLE", "true").lower() == "true"
LOG_FILE = os.environ.get("LOG_FILE", "/var/log/koryo_streamer.log")
STATE_FILE = os.environ.get("STATE_FILE", "/tmp/koryo_streamer_state.json")
PID_FILE = os.environ.get("PID_FILE", "/tmp/koryo_streamer.pid")
FFMPEG_PATH = os.environ.get("FFMPEG_PATH", "ffmpeg")

# News detection patterns
NEWS_PATTERNS = [
    "korean central television",
    "8 pm report",
    "8pm report",
    " - report",
]

# ============== SETUP LOGGING ==============
log_format = '%(asctime)s [%(levelname)s] %(message)s'
handlers = [logging.StreamHandler(sys.stdout)]

# Try to add file handler, fallback to stdout-only if no permission
if LOG_FILE:
    try:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        file_handler = logging.FileHandler(LOG_FILE, mode='a')
        file_handler.setFormatter(logging.Formatter(log_format))
        handlers.append(file_handler)
    except PermissionError:
        pass

logging.basicConfig(
    level=logging.INFO,
    format=log_format,
    handlers=handlers
)
logger = logging.getLogger('KoryoStreamer')


# ============== SIGNAL HANDLING ==============
shutdown_requested = threading.Event()


def signal_handler(signum, frame):
    logger.info(f"Received signal {signum}, initiating graceful shutdown...")
    shutdown_requested.set()


signal.signal(signal.SIGTERM, signal_handler)
signal.signal(signal.SIGINT, signal_handler)


# ============== VIDEO FETCHING ==============
def is_news(title):
    """Check if a video title is news content."""
    title_lower = title.lower()
    for pattern in NEWS_PATTERNS:
        if pattern in title_lower:
            return True
    # Date-only patterns like "- May 6, 2026" are typically news
    import re
    if re.search(r'\-\s+(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4}', title):
        if 'film' not in title_lower and 'music video' not in title_lower and 'performance' not in title_lower:
            return True
    return False


def fetch_video_list():
    """Fetch and filter videos from Koryo TV API."""
    logger.info("Fetching video catalog from Koryo TV API...")
    all_media = []
    page = 1

    while True:
        try:
            resp = requests.get(
                f"{KORYO_API_BASE}/media",
                params={"limit": 100, "page": page},
                timeout=30
            )
            resp.raise_for_status()
            data = resp.json()
            results = data.get("results", [])
            if not results:
                break
            all_media.extend(results)
            if not data.get("next"):
                break
            page += 1
        except Exception as e:
            logger.error(f"Failed to fetch page {page}: {e}")
            break

    logger.info(f"Total videos fetched: {len(all_media)}")

    # Filter out news
    filtered = [m for m in all_media if not is_news(m.get("title", ""))]
    logger.info(f"After filtering news: {len(filtered)} videos")

    # Sort by views (most popular first)
    filtered.sort(key=lambda x: x.get("views", 0), reverse=True)

    return filtered


def fetch_video_details(token):
    """Fetch MP4 URL for a single video."""
    try:
        resp = requests.get(f"{KORYO_API_BASE}/media/{token}", timeout=15)
        resp.raise_for_status()
        detail = resp.json()

        mp4_url = detail.get("original_media_url", "")
        if not mp4_url:
            encodings = detail.get("encodings_info", {})
            orig = encodings.get("0-original", {})
            h264 = orig.get("h264", {})
            mp4_url = h264.get("url", "")

        if mp4_url and mp4_url.startswith("/"):
            mp4_url = f"https://vod.koryo.tv{mp4_url}"

        return {
            "title": detail.get("title", "Unknown"),
            "token": token,
            "views": detail.get("views", 0),
            "duration": detail.get("duration", 0),
            "mp4_url": mp4_url,
        }
    except Exception as e:
        logger.error(f"Failed to fetch details for {token}: {e}")
        return None


def build_playlist():
    """Build a complete playlist with MP4 URLs."""
    media_list = fetch_video_list()

    if not media_list:
        logger.error("No videos found!")
        return []

    logger.info(f"Fetching MP4 URLs for {len(media_list)} videos...")
    playlist = []

    from concurrent.futures import ThreadPoolExecutor, as_completed

    def fetch_one(m):
        return fetch_video_details(m["friendly_token"])

    with ThreadPoolExecutor(max_workers=15) as executor:
        futures = {executor.submit(fetch_one, m): m for m in media_list}
        completed = 0
        for future in as_completed(futures):
            result = future.result()
            if result and result.get("mp4_url"):
                playlist.append(result)
            completed += 1
            if completed % 25 == 0:
                logger.info(f"  Processed {completed}/{len(media_list)}...")

    logger.info(f"Playlist ready: {len(playlist)} videos")
    if playlist:
        total_hours = sum(v["duration"] for v in playlist) / 3600
        logger.info(f"Total content duration: {total_hours:.1f} hours")

    return playlist


# ============== STATE MANAGEMENT ==============
def save_state(current_index, video_title):
    """Save current playback position for resume."""
    try:
        state = {
            "current_index": current_index,
            "video_title": video_title,
            "timestamp": datetime.now().isoformat(),
        }
        with open(STATE_FILE, "w") as f:
            json.dump(state, f)
    except Exception as e:
        logger.debug(f"Could not save state: {e}")


def load_state():
    """Load last playback position."""
    try:
        if os.path.exists(STATE_FILE):
            with open(STATE_FILE, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return {"current_index": 0}


def write_pid():
    """Write PID file for process management."""
    try:
        with open(PID_FILE, "w") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass


# ============== STREAMING ENGINE ==============
def get_ffmpeg_command(video_url, stream_key):
    """Build ffmpeg command with resilient streaming options."""
    rtmp_url = f"{YOUTUBE_RTMP_URL}/{stream_key}"

    # Resolution and bitrate settings
    quality_map = {
        "1080p": ("1920x1080", "6000k", "128k"),
        "720p":  ("1280x720", "4000k", "128k"),
        "480p":  ("854x480", "2000k", "96k"),
    }
    resolution, vbitrate, abitrate = quality_map.get(VIDEO_QUALITY, quality_map["720p"])

    cmd = [
        FFMPEG_PATH,
        "-hide_banner",
        "-loglevel", "warning",
        "-stats",
        # Input resilience - critical for mid-stream continuity
        "-reconnect", "1",
        "-reconnect_streamed", "1",
        "-reconnect_delay_max", "10",
        "-reconnect_at_eof", "1",
        "-timeout", "30000000",  # 30 seconds in microseconds
        "-rw_timeout", "30000000",
        # Read input at native frame rate (critical for streaming)
        "-re",
        "-fflags", "+genpts+discardcorrupt+igndts",
        "-i", video_url,
        # Video encoding
        "-c:v", "libx264",
        "-preset", "fast",
        "-profile:v", "high",
        "-level", "4.1",
        "-b:v", vbitrate,
        "-maxrate", vbitrate,
        "-bufsize", str(int(vbitrate.replace("k", "")) * 2) + "k",
        "-g", "60",
        "-keyint_min", "60",
        "-sc_threshold", "0",
        "-r", "30",
        "-s", resolution,
        "-pix_fmt", "yuv420p",
        # Audio encoding
        "-c:a", "aac",
        "-b:a", abitrate,
        "-ar", "44100",
        "-ac", "2",
        # Output format
        "-f", "flv",
        "-flvflags", "no_duration_filesize",
        rtmp_url,
    ]
    return cmd


def stream_video(video_info, stream_key):
    """Stream a single video. Returns True if completed, False if interrupted."""
    title = video_info["title"]
    url = video_info["mp4_url"]
    duration = video_info.get("duration", 0)
    mins = duration // 60
    secs = duration % 60

    logger.info(f"Now streaming: {title}")
    logger.info(f"Duration: {mins}m{secs}s | URL: {url[:80]}...")

    cmd = get_ffmpeg_command(url, stream_key)

    # Write current command to a file for debugging
    try:
        with open("/tmp/koryo_last_ffmpeg_cmd.sh", "w") as f:
            f.write("#!/bin/bash\n")
            f.write(" ".join(f'"{c}"' for c in cmd))
            f.write("\n")
        os.chmod("/tmp/koryo_last_ffmpeg_cmd.sh", 0o755)
    except Exception:
        pass

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
        preexec_fn=os.setsid,
    )

    last_activity = time.time()

    try:
        while process.poll() is None:
            # Check for shutdown request
            if shutdown_requested.is_set():
                logger.info("Shutdown requested, stopping ffmpeg...")
                os.killpg(os.getpgid(process.pid), signal.SIGTERM)
                process.wait(timeout=10)
                return False

            # Read output with timeout to detect hangs
            import select
            ready, _, _ = select.select([process.stdout], [], [], 5.0)
            if ready:
                line = process.stdout.readline()
                if line:
                    last_activity = time.time()
                    # Log key ffmpeg stats
                    if "frame=" in line or "speed=" in line:
                        logger.debug(line.strip())
                else:
                    # EOF on stdout - process may be ending
                    pass
            else:
                # No output for 5 seconds - check if still alive
                if time.time() - last_activity > 30:
                    logger.warning("No ffmpeg output for 30 seconds, restarting...")
                    os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                    process.wait(timeout=5)
                    return False

        # Process ended naturally
        rc = process.returncode
        if rc == 0:
            logger.info(f"Finished streaming: {title}")
            return True
        else:
            logger.warning(f"ffmpeg exited with code {rc} for: {title}")
            return False

    except Exception as e:
        logger.error(f"Error during streaming: {e}")
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except Exception:
            pass
        return False


# ============== MAIN STREAMING LOOP ==============
def main():
    logger.info("=" * 60)
    logger.info("Koryo TV 24/7 YouTube Streamer Starting")
    logger.info("=" * 60)

    # Check stream key
    stream_key = YOUTUBE_STREAM_KEY
    if not stream_key:
        logger.error("YOUTUBE_STREAM_KEY environment variable not set!")
        logger.error("Set it with: export YOUTUBE_STREAM_KEY='xxxx-xxxx-xxxx-xxxx'")
        sys.exit(1)

    # Write PID
    write_pid()

    # Build playlist
    logger.info("Building playlist from Koryo TV API...")
    playlist = build_playlist()

    if not playlist:
        logger.error("No videos to stream! Exiting.")
        sys.exit(1)

    # Save playlist for reference
    try:
        with open("/tmp/koryo_playlist.json", "w", encoding="utf-8") as f:
            json.dump(playlist, f, ensure_ascii=False, indent=2)
        logger.info("Playlist saved to /tmp/koryo_playlist.json")
    except Exception:
        pass

    # Shuffle if requested
    if SHUFFLE:
        random.shuffle(playlist)
        logger.info("Playlist shuffled")

    # Load state (resume position)
    state = load_state()
    start_index = state.get("current_index", 0) % len(playlist)
    logger.info(f"Starting from video #{start_index + 1}")

    # Main streaming loop
    retry_count = 0
    current_index = start_index

    while retry_count < MAX_RETRIES and not shutdown_requested.is_set():
        video = playlist[current_index]

        # Save state before starting
        save_state(current_index, video["title"])

        # Stream the video
        success = stream_video(video, stream_key)

        if success:
            # Move to next video
            retry_count = 0
            current_index = (current_index + 1) % len(playlist)

            # If we've looped through all videos
            if current_index == 0:
                if LOOP_FOREVER:
                    if SHUFFLE:
                        random.shuffle(playlist)
                        logger.info("Reshuffled playlist for next loop")
                    logger.info("=" * 60)
                    logger.info("Playlist loop completed. Starting next loop...")
                    logger.info("=" * 60)
                else:
                    logger.info("Playlist completed. Exiting (LOOP_FOREVER=false).")
                    break
        else:
            # Stream failed - retry same video after delay
            retry_count += 1
            logger.warning(
                f"Stream attempt {retry_count}/{MAX_RETRIES} failed. "
                f"Retrying in {RESTART_DELAY} seconds..."
            )
            time.sleep(RESTART_DELAY)
            # Continue with same current_index (retry same video)

    if shutdown_requested.is_set():
        logger.info("Graceful shutdown complete.")
    else:
        logger.info("Maximum retries reached. Exiting.")

    # Cleanup
    try:
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
    except Exception:
        pass

    logger.info("Streamer stopped.")


if __name__ == "__main__":
    main()
