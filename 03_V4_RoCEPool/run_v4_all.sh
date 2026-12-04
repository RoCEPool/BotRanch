#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt
python3 render_preview_v4.py
python3 tests/test_runner_v4.py |& tee output/test_results_v4.txt
printf '\nBlender scene only:\n  blender --background --python blender_botranch_robot_v4.py\n'
printf 'Blender native render:\n  blender --background --python blender_botranch_robot_v4.py -- --render\n'
