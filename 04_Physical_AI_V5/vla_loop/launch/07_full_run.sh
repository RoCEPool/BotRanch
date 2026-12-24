#!/usr/bin/env bash
# Step 7: full closed-loop comparison on libero_object (10 tasks), checkpoint n_action_steps.
# Phases (resumable; rerun the .bat to continue): A x2 -> gate calibration -> B,C,D,E x1 -> B,C,D,E x2.
W=/mnt/d/BotRanch_work; LOG=$W/07.log; OUT=$W/full_run
exec >> "$LOG" 2>&1
echo "$(date '+%F %T') START step 7"
mkdir -p $OUT; touch $OUT/RUNNING
# close the leftover step-5 console (only the cmd.exe started for 05_probe.bat)
powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='cmd.exe'\" | Where-Object { \$_.CommandLine -like '*05_probe.bat*' } | ForEach-Object { Stop-Process -Id \$_.ProcessId -Force }" 2>&1 | tr -d '\r'
# keep Windows awake while RUNNING exists (no power setting is changed; ends with the run)
powershell.exe -NoProfile -WindowStyle Hidden -Command "\$s=Add-Type -PassThru -Name P -Namespace W -MemberDefinition '[DllImport(\"kernel32.dll\")] public static extern uint SetThreadExecutionState(uint f);'; \$null=\$s::SetThreadExecutionState(0x80000001); while (Test-Path 'D:\\BotRanch_work\\full_run\\RUNNING') { Start-Sleep 30 }" >/dev/null 2>&1 &
cd /root/botranch && . venv/bin/activate
export MUJOCO_GL=egl PYTHONUNBUFFERED=1 HF_HUB_DISABLE_PROGRESS_BARS=1 TQDM_DISABLE=1
pgrep -x ollama >/dev/null || (nohup ollama serve > /root/botranch/ollama.log 2>&1 &)
sleep 3
cp $W/run_vla_loop.py /root/botranch/vla_loop/
R="python -u vla_loop/run_vla_loop.py --out $OUT"
echo "$(date '+%F %T') phase 1: A x2";         $R --groups A --episodes 2
echo "$(date '+%F %T') phase 2: B,C,D,E x1";   $R --groups B,C,D,E --episodes 1
echo "$(date '+%F %T') phase 3: B,C,D,E x2";   $R --groups B,C,D,E --episodes 2
rm -f $OUT/RUNNING
echo "$(date '+%F %T') DONE step 7"
