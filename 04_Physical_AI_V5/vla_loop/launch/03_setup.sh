#!/usr/bin/env bash
# BotRanch step 3, inside WSL2 Ubuntu: system packages, Python env, LeRobot + LIBERO, GPU check, weights.
# Everything is logged to /mnt/d/BotRanch_work/03_setup.log; 03_status.txt holds the current stage.
W=/mnt/d/BotRanch_work
LOG=$W/03_setup.log
ST=$W/03_status.txt
exec > >(tee -a "$LOG") 2>&1
stage() { echo "$(date '+%F %T') $*" | tee -a "$ST"; }
fail() { stage "FAILED: $*"; exit 1; }
stage "START setup"
uname -a; nproc; free -g | sed -n 2p; df -h / | tail -1
stage "nvidia-smi"; nvidia-smi || stage "WARN nvidia-smi not working inside WSL"

stage "apt packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y || fail "apt update"
apt-get install -y git curl ca-certificates build-essential cmake pkg-config python3-venv python3-dev \
  ffmpeg libgl1 libglib2.0-0 libegl1 libgles2 libosmesa6 libosmesa6-dev libglfw3 patchelf zstd || fail "apt install"

R=/root/botranch
mkdir -p $R && cd $R
stage "python venv"
[ -d venv ] || python3 -m venv venv || fail "venv"
. venv/bin/activate
python --version
pip install -q --upgrade pip wheel setuptools

stage "clone lerobot"
[ -d lerobot ] || git clone --depth 1 https://github.com/huggingface/lerobot.git || fail "clone lerobot"
( cd lerobot && git log -1 --format='lerobot commit %H %cd' && sed -n '/optional-dependencies/,/^\[tool/p' pyproject.toml | head -80 )

stage "pip install lerobot[smolvla,libero] (several GB, slow)"
( cd lerobot && pip install -e ".[smolvla,libero]" ) || fail "pip install lerobot extras"

stage "versions"
python - <<'PY'
import torch, importlib
print("torch", torch.__version__, "cuda", torch.cuda.is_available())
if torch.cuda.is_available():
    print(torch.cuda.get_device_name(0), round(torch.cuda.get_device_properties(0).total_memory/2**30,2), "GiB")
for m in ("lerobot","mujoco","robosuite","libero","transformers","gymnasium"):
    try:
        x = importlib.import_module(m); print(m, getattr(x,"__version__","ok"))
    except Exception as e:
        print(m, "IMPORT FAILED", type(e).__name__, e)
PY
pip list 2>/dev/null | grep -iE "^(torch|lerobot|mujoco|robosuite|libero|hf-libero|transformers|numpy|gymnasium|egl)" 

stage "lerobot entry points"
ls venv/bin | grep -i lerobot
(lerobot-eval --help 2>&1 || python -m lerobot.scripts.eval --help 2>&1) | head -60
ls lerobot/src/lerobot/envs 2>/dev/null; ls lerobot/src/lerobot/scripts 2>/dev/null | head -40

stage "download SmolVLA LIBERO weights"
python - <<'PY'
from huggingface_hub import snapshot_download
p = snapshot_download("HuggingFaceVLA/smolvla_libero")
import os
print(p); 
for r,_,fs in os.walk(p):
    for f in fs: print(" ", f, os.path.getsize(os.path.join(r,f)))
PY
[ $? -eq 0 ] || fail "weights download"

stage "ollama"
command -v ollama >/dev/null || (curl -fsSL https://ollama.com/install.sh | sh) || stage "WARN ollama install failed"
ollama --version

stage "DONE setup"
