# BotRanch V2

## Quick test (no Blender needed; produces a 1080p validation video of the same trajectory)
```bash
python3 -m venv venv
source venv/bin/activate
pip install pillow
./run_all_tests.sh
```

## Blender render
```bash
/Applications/Blender.app/Contents/MacOS/Blender -b -P blender_botranch_robot_demo.py -- --output BotRanch_Blender_Demo.mp4 --duration 30
```
The output is a `.blend` scene and a 1080p/30 fps MP4. The Blender script models a three-joint arm 0.03 m in diameter and updates the joints and end-effector position every frame.
