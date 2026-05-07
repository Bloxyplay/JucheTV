#!/bin/bash
# Koryo TV 24/7 YouTube Streamer
# ==============================
# Easy-start wrapper script for the Koryo TV streamer.
#
# Usage:
#   1. Set your YouTube stream key:
#      export YOUTUBE_STREAM_KEY="xxxx-xxxx-xxxx-xxxx"
#
#   2. Run this script:
#      ./stream.sh
#
#   3. Or run in background with nohup:
#      nohup ./stream.sh > stream.log 2>&1 &

set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo -e "${GREEN}============================================${NC}"
echo -e "${GREEN}  Koryo TV 24/7 YouTube Streamer${NC}"
echo -e "${GREEN}============================================${NC}"
echo ""

# Check dependencies
check_command() {
    if ! command -v "$1" &> /dev/null; then
        echo -e "${RED}ERROR: $1 is not installed.${NC}"
        return 1
    fi
    echo -e "${GREEN}✓ $1 found${NC}"
    return 0
}

echo "Checking dependencies..."
MISSING=0

if ! check_command "ffmpeg"; then
    MISSING=1
    echo -e "${YELLOW}  Install ffmpeg:${NC}"
    echo "    Ubuntu/Debian: sudo apt update && sudo apt install -y ffmpeg"
    echo "    CentOS/RHEL:   sudo yum install -y ffmpeg"
    echo "    macOS:         brew install ffmpeg"
fi

if ! check_command "python3"; then
    MISSING=1
    echo -e "${YELLOW}  Install Python 3:${NC}"
    echo "    Ubuntu/Debian: sudo apt update && sudo apt install -y python3 python3-pip"
    echo "    CentOS/RHEL:   sudo yum install -y python3"
fi

if ! python3 -c "import requests" 2>/dev/null; then
    MISSING=1
    echo -e "${RED}ERROR: Python 'requests' module not found.${NC}"
    echo -e "${YELLOW}  Install:${NC} pip3 install requests"
fi

if [ $MISSING -eq 1 ]; then
    echo ""
    echo -e "${RED}Please install missing dependencies and try again.${NC}"
    exit 1
fi

echo ""

# Check stream key
if [ -z "$YOUTUBE_STREAM_KEY" ]; then
    echo -e "${RED}ERROR: YOUTUBE_STREAM_KEY is not set!${NC}"
    echo ""
    echo "Get your stream key from YouTube Studio:"
    echo "  https://studio.youtube.com/channel/livestreaming"
    echo ""
    echo "Then set it with one of these methods:"
    echo "  1. export YOUTUBE_STREAM_KEY='your-key-here'"
    echo "  2. Add to ~/.bashrc: export YOUTUBE_STREAM_KEY='your-key-here'"
    echo "  3. Create a .env file (see .env.example)"
    echo ""
    exit 1
fi

echo -e "${GREEN}✓ Stream key configured${NC}"

# Check for .env file
if [ -f ".env" ]; then
    echo -e "${GREEN}✓ Loading configuration from .env file${NC}"
    export $(grep -v '^#' .env | xargs)
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STREAMER_SCRIPT="$SCRIPT_DIR/koryo_streamer.py"

if [ ! -f "$STREAMER_SCRIPT" ]; then
    echo -e "${RED}ERROR: koryo_streamer.py not found at $STREAMER_SCRIPT${NC}"
    exit 1
fi

echo ""
echo -e "${GREEN}Starting Koryo TV streamer...${NC}"
echo "  Quality: ${VIDEO_QUALITY:-720p}"
echo "  Bitrate: ${BITRATE:-4000k}"
echo "  Loop:    ${LOOP_FOREVER:-true}"
echo "  Shuffle: ${SHUFFLE:-true}"
echo ""

# Create log directory if needed
sudo mkdir -p /var/log 2>/dev/null || true

# Trap signals for clean shutdown
cleanup() {
    echo ""
    echo -e "${YELLOW}Shutting down streamer...${NC}"
    if [ -n "$PID" ]; then
        kill -TERM "$PID" 2>/dev/null || true
        wait "$PID" 2>/dev/null || true
    fi
    exit 0
}

trap cleanup SIGINT SIGTERM

# Start the streamer
python3 "$STREAMER_SCRIPT" &
PID=$!

echo -e "${GREEN}Streamer started (PID: $PID)${NC}"
echo "Logs: ${LOG_FILE:-/var/log/koryo_streamer.log}"
echo ""
echo "Press Ctrl+C to stop"
echo ""

# Wait for the process
wait "$PID"
