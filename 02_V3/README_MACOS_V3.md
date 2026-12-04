# BotRanch V3

## 1. Set the face count
Edit `config/robot_config.yaml`:
`face_count: 12`, allowed range 4-12. With 12 faces each face covers 30 degrees horizontally.

## 2. Generate the validation video and run the tests
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pyyaml numpy opencv-python
brew install ffmpeg
./run_v3_all.sh
```

## 3. Build the Blender model
With Blender 4.x installed:
```bash
blender --background --python blender_botranch_robot_v3.py -- --config config/robot_config.yaml
```
This writes `output/BotRanch_V3.blend`.

## 4. Render the native Blender animation
```bash
blender --background --python blender_botranch_robot_v3.py -- --config config/robot_config.yaml --render
```

The arm links are Blender cylinders built with `vertices=face_count`, so the cross-section has the configured 4-12 equal flat faces. The camera orbits 360 degrees horizontally during the animation so every face is visible.
