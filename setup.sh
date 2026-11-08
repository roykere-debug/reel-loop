#!/usr/bin/env bash
# One command: installs what is missing, then opens a demo dashboard.
# Safe to re-run. The dashboard itself needs only python3.
set -e
cd "$(dirname "$0")"
has() { command -v "$1" >/dev/null 2>&1; }
missing=()
has ffmpeg || missing+=(ffmpeg)
has yt-dlp || missing+=(yt-dlp)
has whisper || missing+=(openai-whisper)
if [ ${#missing[@]} -gt 0 ]; then
  if has brew; then
    brew install "${missing[@]}"
  else
    echo "missing: ${missing[*]}"
    echo "  sudo apt-get install -y ffmpeg && pip install yt-dlp openai-whisper"
    exit 1
  fi
fi
python3 tools/what_works.py --demo
