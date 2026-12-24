#!/usr/bin/env bash
W=/mnt/d/BotRanch_work
LOG=$W/04.log; ST=$W/04_status.txt
: > "$LOG"; : > "$ST"
exec > >(tee -a "$LOG") 2>&1
stage() { echo "$(date '+%F %T') $*" | tee -a "$ST"; }
cd /root/botranch && . venv/bin/activate
stage "START step 4"
grep -n '"torch\|torchvision\|torchcodec' lerobot/pyproject.toml | head
check() { python - <<'PY'
import torch,sys
ok = torch.cuda.is_available()
print("torch", torch.__version__, "cuda", ok)
if ok:
    x = torch.randn(1024,1024,device="cuda"); print("gpu matmul ok", float((x@x).mean()), torch.cuda.get_device_name(0))
sys.exit(0 if ok else 1)
PY
}
if ! check; then
  for idx in cu128 cu126; do
    stage "try torch from $idx"
    pip download --no-deps -d /tmp/probe --index-url https://download.pytorch.org/whl/$idx torch 2>&1 | tail -2
    pip install --force-reinstall --index-url https://download.pytorch.org/whl/$idx torch torchvision 2>&1 | tail -4
    if check; then stage "torch OK with $idx"; break; fi
  done
fi
check || { stage "FAILED: no CUDA-capable torch"; exit 1; }
pip check 2>&1 | head -20
pip list 2>/dev/null | grep -iE "^(torch|numpy|torchcodec|nvidia-cu)" | head -20

stage "eval options"
lerobot-eval --env.type=libero --policy.type=smolvla --help 2>&1 | sed -n '/EnvConfig/,$p' | grep -E "^\s+--(env|eval|policy)\.(task|task_ids|obs_type|camera|episode_length|max_episode|n_action_steps|device|num_steps|chunk|init_states|control|fps)" | head -60
python - <<'PY'
import inspect
from lerobot.envs import configs
src = inspect.getsource(configs)
i = src.find("class LiberoEnv"); print(src[i:i+3500])
PY

stage "smoke test: 1 episode, libero_object"
export MUJOCO_GL=egl
OUT=/root/botranch/smoke_out; rm -rf $OUT
run() { timeout 1500 lerobot-eval --policy.path=HuggingFaceVLA/smolvla_libero --policy.device=cuda \
  --env.type=libero --env.task=libero_object --eval.n_episodes=1 --eval.batch_size=1 --output_dir=$OUT "$@"; }
( time run ) 2>&1 | tail -60
rc=${PIPESTATUS[0]}
if [ ! -f $OUT/eval_info.json ]; then
  stage "egl run did not produce results; retry with osmesa"
  export MUJOCO_GL=osmesa; rm -rf $OUT
  ( time run ) 2>&1 | tail -60
fi
ls -R $OUT 2>/dev/null | head -30
[ -f $OUT/eval_info.json ] && python -c "
import json;d=json.load(open('$OUT/eval_info.json'));print(json.dumps(d.get('overall',d.get('aggregated',d)),indent=1)[:1500])"
nvidia-smi --query-gpu=memory.used,memory.total --format=csv
stage "DONE step 4 (MUJOCO_GL=$MUJOCO_GL)"
