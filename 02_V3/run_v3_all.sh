#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 render_preview_v3.py
python3 tests/test_runner_v3.py | tee output/test_results_v3.txt
ffprobe -v error -show_streams -show_format -of json output/BotRanch_V3_Demo_1080p.mp4 > output/video_probe_v3.json
