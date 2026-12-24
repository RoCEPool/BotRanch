#!/usr/bin/env bash
# Step 5: start Ollama, pull Qwen, then a short timed probe of the closed loop (task 0, 1 episode, 60 steps).
W=/mnt/d/BotRanch_work; LOG=$W/05.log
: > "$LOG"; exec >> "$LOG" 2>&1
echo "$(date '+%F %T') START step 5"
cd /root/botranch && . venv/bin/activate
export MUJOCO_GL=egl PYTHONUNBUFFERED=1 HF_HUB_DISABLE_PROGRESS_BARS=1 TQDM_DISABLE=1
python - <<'PY'
import json, glob, os
p = glob.glob("/root/.cache/huggingface/hub/models--HuggingFaceVLA--smolvla_libero/snapshots/*/config.json")[0]
c = json.load(open(p)); print("checkpoint config:", {k: c.get(k) for k in ("type","chunk_size","n_action_steps","num_steps","vlm_model_name","resize_imgs_with_padding")})
PY
pgrep -x ollama >/dev/null || (nohup ollama serve > /root/botranch/ollama.log 2>&1 &)
sleep 5; ollama --version
echo "$(date '+%F %T') pulling qwen2.5:7b"
ollama pull qwen2.5:7b 2>&1 | tr '\r' '\n' | grep -E "success|error|100%" | tail -5
ollama list
mkdir -p /root/botranch/vla_loop && cp $W/run_vla_loop.py /root/botranch/vla_loop/
OUT=$W/probe_out; mkdir -p $OUT
echo "$(date '+%F %T') probe A (checkpoint n_action_steps)"
python -u vla_loop/run_vla_loop.py --out $OUT/a_default --groups A --task-ids 0 --episodes 1 --max-steps 60
echo "$(date '+%F %T') probe A (n_action_steps=10)"
python -u vla_loop/run_vla_loop.py --out $OUT/a_n10 --groups A --task-ids 0 --episodes 1 --max-steps 60 --n-action-steps 10
echo "$(date '+%F %T') probe B (Qwen instruction, n_action_steps=10)"
python -u vla_loop/run_vla_loop.py --out $OUT/b_n10 --groups B --task-ids 0,4,5 --episodes 1 --max-steps 20 --n-action-steps 10
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
echo "$(date '+%F %T') DONE step 5"
