#!/usr/bin/env bash
# Step 8: supplementary fault batch. Same gate calibration as the main run (its baseline episodes are copied in),
# but every (task, episode) gets its own fault sequence. Groups D (no gate) and E (gate), 10 tasks x 1 episode.
W=/mnt/d/BotRanch_work; LOG=$W/08.log; OUT=$W/full_run_faults2
exec >> "$LOG" 2>&1
echo "$(date '+%F %T') START step 8"
mkdir -p $OUT/episodes; cp -n $W/full_run/episodes/A_*.json $OUT/episodes/; cp -n $W/full_run/qwen_instructions.json $OUT/
touch $OUT/RUNNING
powershell.exe -NoProfile -WindowStyle Hidden -Command "\$s=Add-Type -PassThru -Name P -Namespace W -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint f);'; \$null=\$s::SetThreadExecutionState(0x80000001); while (Test-Path 'D:\\BotRanch_work\\full_run_faults2\\RUNNING') { Start-Sleep 30 }" >/dev/null 2>&1 &
cd /root/botranch && . venv/bin/activate
export MUJOCO_GL=egl PYTHONUNBUFFERED=1 HF_HUB_DISABLE_PROGRESS_BARS=1 TQDM_DISABLE=1
pgrep -x ollama >/dev/null || (nohup ollama serve > /root/botranch/ollama.log 2>&1 &)
sleep 3
cp $W/run_vla_loop.py /root/botranch/vla_loop/
python -u vla_loop/run_vla_loop.py --out $OUT --groups D,E --episodes 1 --fault-seed-base 500000
rm -f $OUT/RUNNING
echo "$(date '+%F %T') DONE step 8"
