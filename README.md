# Koryo TV 24/7 YouTube Streamer

A production-grade streaming solution that extracts movies and music videos from **vod.koryo.tv** and streams them 24/7 to YouTube Live with auto-recovery from mid-stream failures.

## Features

- **173 Movies & Music Videos** automatically extracted, news content filtered out
- **Auto-Restart on Failure** - If the stream stops mid-video, it automatically continues within 5 seconds
- **Network Resilience** - FFmpeg reconnect settings handle network interruptions gracefully
- **Infinite Loop** - After playing all videos, it reshuffles and starts over
- **Resume Support** - Remembers position and resumes after restart
- **Health Monitoring** - Detects ffmpeg hangs and restarts automatically
- **systemd Integration** - Runs permanently as a system service
- **Concurrent API Fetching** - Fast video catalog building

## Quick Start

### 1. Install Dependencies

```bash
# Ubuntu / Debian
sudo apt update
sudo apt install -y ffmpeg python3 python3-pip curl
pip3 install requests

# CentOS / RHEL / Rocky Linux
sudo yum install -y epel-release
sudo yum install -y ffmpeg python3 python3-pip curl
pip3 install requests
```

### 2. Get Your YouTube Stream Key

1. Go to [YouTube Studio](https://studio.youtube.com/channel/livestreaming)
2. Click **"Go Live"** or **"Create" > "Go live"**
3. Copy the **Stream key** (looks like `xxxx-xxxx-xxxx-xxxx`)
4. The stream URL should be: `rtmp://a.rtmp.youtube.com/live2`

### 3. Download and Configure

```bash
# Create directory
sudo mkdir -p /opt/koryo-streamer
cd /opt/koryo-streamer

# Download files (use wget or upload manually)
# Place these files in /opt/koryo-streamer/:
#   - koryo_streamer.py
#   - .env

# Create config from example
sudo cp .env.example .env
sudo nano .env
# Edit YOUTUBE_STREAM_KEY with your actual key
```

### 4. Start Streaming

**Option A: Run directly (testing)**
```bash
export YOUTUBE_STREAM_KEY="your-key-here"
python3 koryo_streamer.py
```

**Option B: Run with wrapper script**
```bash
chmod +x stream.sh
export YOUTUBE_STREAM_KEY="your-key-here"
./stream.sh
```

**Option C: Run as systemd service (recommended for 24/7)**
```bash
# Copy service file
sudo cp koryo-stream.service /etc/systemd/system/

# Edit the service file to add your stream key
sudo nano /etc/systemd/system/koryo-stream.service
# Change: Environment="YOUTUBE_STREAM_KEY=YOUR_STREAM_KEY_HERE"
# To:     Environment="YOUTUBE_STREAM_KEY=xxxx-xxxx-xxxx-xxxx"

# Reload and start
sudo systemctl daemon-reload
sudo systemctl enable koryo-stream
sudo systemctl start koryo-stream

# Check status
sudo systemctl status koryo-stream

# View logs in real-time
sudo journalctl -u koryo-stream -f
```

## File Structure

```
/opt/koryo-streamer/
|-- koryo_streamer.py      # Main streaming engine
|-- stream.sh               # Easy-start wrapper script
|-- koryo-stream.service    # systemd service file
|-- .env.example            # Configuration template
|-- .env                    # Your actual config (created from example)
|-- README.md               # This file
```

## Configuration Options

| Variable | Default | Description |
|---|---|---|
| `YOUTUBE_STREAM_KEY` | *(required)* | Your YouTube stream key |
| `YOUTUBE_RTMP_URL` | `rtmp://a.rtmp.youtube.com/live2` | RTMP server URL |
| `VIDEO_QUALITY` | `720p` | Output resolution: 1080p, 720p, 480p |
| `BITRATE` | `4000k` | Video bitrate |
| `LOOP_FOREVER` | `true` | Loop playlist infinitely |
| `SHUFFLE` | `true` | Randomize video order |
| `RESTART_DELAY` | `5` | Seconds before retry on failure |
| `LOG_FILE` | `/var/log/koryo_streamer.log` | Log file path |

## How the Auto-Recovery Works

The solution uses **3 layers** of protection against mid-stream stops:

### Layer 1: FFmpeg Network Resilience
```
-reconnect 1               # Enable automatic reconnect
-reconnect_streamed 1      # Reconnect on streamed data
-reconnect_delay_max 10    # Max 10 seconds between retries
-reconnect_at_eof 1        # Reconnect at end of file
-timeout 30000000          # 30-second network timeout
-rw_timeout 30000000       # 30-second read/write timeout
```

### Layer 2: Python Process Monitor
The Python script monitors ffmpeg output every 5 seconds. If no output for 30 seconds, it kills and restarts ffmpeg automatically.

### Layer 3: systemd Auto-Restart
The systemd service has `Restart=always` with `RestartSec=5`, ensuring the entire process restarts if it ever crashes.

## Managing the Stream

```bash
# Check if stream is running
sudo systemctl status koryo-stream

# View live logs
sudo journalctl -u koryo-stream -f

# Restart the stream
sudo systemctl restart koryo-stream

# Stop the stream
sudo systemctl stop koryo-stream

# Start on boot
sudo systemctl enable koryo-stream

# Disable auto-start
sudo systemctl disable koryo-stream
```

## Video Catalog

The streamer automatically fetches **173 movies and music videos** from vod.koryo.tv, filtering out 36 news broadcast items. The playlist includes:

| Category | Count | Examples |
|---|---|---|
| Music Videos (HQ) | ~80 | "Friendly Father", "Youth", "Mother", "Our Faith" |
| Korean Films | ~40 | "72 Hours", "Days And Nights of Confrontation", "The New Year's Scenery" |
| Arts Festival Performances | ~25 | "34th April Spring Friendship Arts Festival" series |
| TV Stage Performances | ~15 | "TV Stage", "Mass Games", "New Year Celebration" |
| Documentaries/Memoirs | ~13 | Various documentary content |

Total runtime: **~170 hours** of content before looping.

## Troubleshooting

### Stream stops after a while
- Check logs: `sudo journalctl -u koryo-stream -n 100`
- The auto-restart should handle this automatically (check with `systemctl status`)
- Verify network: `ping vod.koryo.tv`

### "ffmpeg not found"
```bash
sudo apt install ffmpeg   # Debian/Ubuntu
sudo yum install ffmpeg   # CentOS/RHEL
```

### "No videos found"
- Check connectivity: `curl -I https://vod.koryo.tv`
- The site may be temporarily down - the script will keep retrying

### Stream key errors
- Verify key: `echo $YOUTUBE_STREAM_KEY`
- Get fresh key from YouTube Studio
- Check for extra spaces or quotes in the key

### High CPU usage
- Lower quality: `VIDEO_QUALITY=480p BITRATE=2000k`
- Use hardware encoding (edit script): `-c:v h264_nvenc` (NVIDIA) or `-c:v h264_vaapi` (Intel)

## License

This tool is for educational purposes. Respect the content owners' rights and YouTube's Terms of Service.
