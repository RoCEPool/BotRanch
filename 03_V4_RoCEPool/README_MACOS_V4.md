# BotRanch V4 - macOS

## Features
- Four 3-DOF robot arms; every link is 3 cm in diameter.
- Arms and control chamber are 12-faced by default; adjustable to 4-12 faces in YAML.
- Control chamber defaults to 15 cm diameter and 50 cm length; diameter adjustable from 15 to 50 cm.
- Two arms mount at the top (50 cm), two at mid-height (30 cm), on a fixed base.
- 360-degree camera orbit, XYZ trajectories for all four arms, joint angles, and a HUD showing the BotRanch double buffer and Compute(i)+Fetch(i+1).

## One-command run
```bash
cd 03_V4_RoCEPool
chmod +x run_v4_all.sh
./run_v4_all.sh
```

## Native Blender scene
```bash
brew install --cask blender
/Applications/Blender.app/Contents/MacOS/Blender --background --python blender_botranch_robot_v4.py
```
This writes the `.blend` file to `output/BotRanch_V4.blend`.

Native render:
```bash
/Applications/Blender.app/Contents/MacOS/Blender --background --python blender_botranch_robot_v4.py -- --render
```

## Changing the configuration
Edit `config/robot_config_v4.yaml`:
```yaml
robot:
  face_count: 12        # 4-12
control_chamber:
  diameter_m: 0.15      # 0.15-0.50 m
  face_count: 12        # 4-12
```
Out-of-range values are rejected by the automated tests.

Storage integration is described in [ROCEPOOL_INTEGRATION.md](ROCEPOOL_INTEGRATION.md).
