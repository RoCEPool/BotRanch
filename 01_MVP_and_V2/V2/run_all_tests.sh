#!/bin/bash
set -e
cd "$(dirname "$0")"
python3 render_preview_1080p.py --output BotRanch_V2_Demo_1080p.mp4 --duration 30 --fps 30
python3 test_runner_v2.py 2>&1 | tee test_results.txt
ffprobe -v error -show_entries format=duration,size,bit_rate -show_entries stream=codec_name,width,height,r_frame_rate -of json BotRanch_V2_Demo_1080p.mp4 > video_probe_result.json
