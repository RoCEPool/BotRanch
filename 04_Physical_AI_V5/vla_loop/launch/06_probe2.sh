#!/usr/bin/env bash
# Step 6: second probe after the observation-key fix. Timing split, n_action_steps choice, gate and fault paths.
W=/mnt/d/BotRanch_work; LOG=$W/06.log
: > "$LOG"; exec >> "$LOG" 2>&1
echo "$(date '+%F %T') START step 6"
cd /root/botranch && . venv/bin/activate
export MUJOCO_GL=egl PYTHONUNBUFFERED=1 HF_HUB_DISABLE_PROGRESS_BARS=1 TQDM_DISABLE=1
pgrep -x ollama >/dev/null || (nohup ollama serve > /root/botranch/ollama.log 2>&1 &)
cp $W/run_vla_loop.py /root/botranch/vla_loop/
OUT=$W/probe2_out; rm -rf $OUT; mkdir -p $OUT
echo "$(date '+%F %T') probe 1: A, checkpoint n_action_steps, 30 steps (timing only)"
python -u vla_loop/run_vla_loop.py --out $OUT/a_default --groups A --task-ids 0 --episodes 1 --max-steps 30
echo "$(date '+%F %T') probe 2: A,C,E full episode, n_action_steps=10"
python -u vla_loop/run_vla_loop.py --out $OUT/n10 --groups A,C,E --task-ids 0 --episodes 1 --n-action-steps 10
echo "$(date '+%F %T') probe 3: A full episode, n_action_steps=50"
python -u vla_loop/run_vla_loop.py --out $OUT/n50 --groups A --task-ids 0 --episodes 1 --n-action-steps 50
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
echo "$(date '+%F %T') DONE step 6"
