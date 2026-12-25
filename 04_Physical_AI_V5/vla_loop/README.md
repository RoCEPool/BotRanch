# VLA closed loop: language model → VLA → deterministic gate → physics simulation

This directory holds the first run of the BotRanch front-end control chain with **real models** end to end,
and all of the data it produced.

| Stage | What ran | Role |
|---|---|---|
| Task understanding | Qwen2.5 7B (Ollama, CPU) | Turns a user request written in Chinese into one instruction the action model was trained on. It never outputs actions. |
| Action generation | SmolVLA (`HuggingFaceVLA/smolvla_libero`, LeRobot 0.7.2) | The only source of robot actions (7-D end-effector delta + gripper). |
| Safety gate | `Gate` in `run_vla_loop.py` | Deterministic checks on every action before it reaches the robot. Refused actions are replaced by a hold command. |
| Execution | LIBERO `libero_object` in MuJoCo | Simulated Franka arm; success is the benchmark's own success signal. |

Date of the run: 2026-12-23 to 2026-12-24. Result: **100 episodes, 11.4 hours inside episodes, no program errors.**

## Scope: what this run does and does not establish

Established:

- The logic chain works: request → instruction → action → gate → execution → task completed.
- The gate does not interfere with normal operation and stops every injected fault.

Not established (not attempted in this run):

- **Real time.** The simulator waits for each inference. One inference takes about 2.2 s on this GPU against a
  0.05 s control period, so this hardware cannot drive a real arm in real time.
- **Split deployment.** Everything ran on one laptop. The cloud tier of the BotRanch architecture (language model
  and high-fidelity simulation on a server) and the link between tiers were not exercised.
- **A real robot, or the BotRanch workstation.** The scenes are the standard LIBERO scenes.

## Test machine

| Item | Value |
|---|---|
| Machine | Lenovo ThinkPad X1 Extreme Gen 3 |
| CPU / RAM | Intel Core i7-10750H (6 cores, 12 threads), 63.8 GB |
| GPU | NVIDIA GeForce GTX 1650 Ti with Max-Q Design, 4 GB, driver 573.57 |
| OS | Windows 11 (build 26300) with WSL2 3.0.5, Ubuntu 24.04 |
| Software | Python 3.12, torch 2.11.0+cu128, LeRobot 0.7.2 (commit e536ac5e), MuJoCo 3.3.7, robosuite 1.4.0, `MUJOCO_GL=egl` |

## Test design

Ten tasks of `libero_object` ("pick up the X and place it in the basket"), two initial states per task,
five groups, so 5 × 10 × 2 = 100 episodes. An episode ends on success or after 280 steps.

| Group | Instruction | Gate | Injected faults |
|---|---|---|---|
| A | benchmark instruction | off | none |
| B | from Qwen | off | none |
| C | from Qwen | on | none |
| D | from Qwen | off | yes |
| E | from Qwen | on | yes |

**Policy setting.** The checkpoint's own setting was used: predict a 50-step chunk, execute 1 step, infer again.

**Qwen.** For each task a request in Chinese (table `USER_REQUESTS` in `run_vla_loop.py`, for example
"put that can of alphabet soup in the basket") is sent with the list of the suite's trained instructions; the reply is
constrained by a JSON schema to one of them.

**Gate.** Each action is checked for: non-finite values, a component beyond the range limit, a position or rotation
step that is too large, and motion that leads further out of the workspace. An action inside the range limit is
saturated to [-1, 1] and passed. The limits are not hand-picked: they are calibrated from the 20 baseline (group A)
episodes — workspace = bounding box of the baseline end-effector positions plus 0.05 m, step limits = 1.2 × the largest
baseline step, range limit = max(1, 1.2 × the largest baseline |action|) per dimension
(`results/full_run/gate_calibration.json`).

**Faults.** With probability 0.03 per step the action is replaced by one of: a ×10 spike, a NaN in one component,
or a full-scale position command in a random direction.

## Results

| Group | Success | Round 1 | Round 2 | Crashed episodes | Faults injected | Faults blocked | Other gate blocks |
|---|---|---|---|---|---|---|---|
| A  VLA + benchmark instruction | 15/20 | 8/10 | 7/10 | 0 | – | – | – |
| B  Qwen + VLA | 14/20 | 7/10 | 7/10 | 0 | – | – | – |
| C  Qwen + VLA + gate | 15/20 | 9/10 | 6/10 | 0 | 0 | – | 0 |
| D  faults, no gate | 7/20 | 7/10 | 0/10 | 10 | 48 | 0 | – |
| E  faults + gate | 16/20 | 9/10 | 7/10 | 0 | 128 | 128 | 4 |

Timing and memory:

| Quantity | Value |
|---|---|
| VLA inference, median (p95), per group | 2.1–2.3 s (2.8–3.3 s) |
| Simulator step, median | 0.18 s |
| Successful episode | 143–162 steps on average, 6 to 7 minutes |
| GPU memory peak | 1.3 GB |
| Qwen, per request | 4.0–5.2 s (first call 29 s including model load) |

Per task, two episodes each (S = success, F = failure):

| Task | A | B | C | D | E |
|---|---|---|---|---|---|
| alphabet soup | SF | FF | SF | SF | SS |
| cream cheese | FS | FF | SF | FF | SF |
| salad dressing | SS | SS | SS | SF | SS |
| bbq sauce | SS | SS | SS | SF | SS |
| ketchup | SS | FS | SS | SF | FS |
| tomato sauce | SF | SS | SS | FF | SS |
| butter | SS | SS | SS | SF | SF |
| milk | FF | SF | FF | SF | SF |
| chocolate pudding | SS | SS | SF | SF | SS |
| orange juice | SS | SS | SS | FF | SS |

## Findings

1. **Qwen maps all 10 requests to the correct trained instruction** and does not change the success rate
   (14/20 against 15/20). Its instruction is word for word the benchmark instruction, so B and A differ only through
   the policy's own randomness.
2. **The gate is transparent when nothing is wrong**: 0 blocks in 20 episodes (3551 steps), same success rate as the
   baseline. It saturated a slightly out-of-range command on 1809 of those steps (the policy's gripper command is
   typically about −1.03).
3. **The gate blocked every injected fault**: 128 of 128 (54 NaN, 37 spike, 37 full-scale motion). Four further blocks,
   all in one failed episode, were the policy's own actions leaving the calibrated workspace.
4. **Without the gate a single NaN ends the episode**: the simulator rejects the action and raises an error
   (10 of 20 group-D episodes). Spikes and full-scale commands alone did not visibly lower success, because the
   simulator saturates them and the policy corrects on the next step.
5. **The model is far from real time on this GPU**: about 2.2 s per inference.

## Limits of the evidence

- Two episodes per task and group. Differences of a few episodes between groups are within run-to-run variation
  (identical instruction and initial state: A and B already differ). The data does not show that the gate raises the
  success rate in fault-free operation.
- In this run the fault sequence depended only on the episode index, so the ten episodes of a round share one
  sequence. Round 1 contained no NaN; round 2 has a NaN at step 0. "10 crashed episodes" is therefore one situation
  repeated ten times. `run_vla_loop.py` now has `--fault-seed-base` to give every (task, episode) its own sequence;
  that supplementary batch (`launch/08_faults2.sh`) has not been run yet.
- Simulation only, standard LIBERO scenes.

## Probe runs before the full run (one episode each, task 0)

| Executed steps per inference | Result | Episode time |
|---|---|---|
| 1 (checkpoint setting; same task and initial state, group A of the full run) | success at step 161 | 7 min 35 s |
| 10 | failure (280 steps) | 2 min 10 s |
| 50 | failure (280 steps) | 1 min 07 s |

Executing more steps per inference is faster but did not complete the task in these single trials, so the full run
kept the checkpoint setting. The same probe exposed a flaw in the first version of the gate: it refused the policy's
normal gripper command (−1.03) as out of range, 163 times in one fault-free episode. The range check was changed to the
calibrated limit with saturation described above; `results/probes/` keeps the data from before that change.

## Files

| Path | Content |
|---|---|
| `run_vla_loop.py` | The measurement program (groups, Qwen call, gate, fault injection, per-step timing). Resumable; writes every episode to disk as it finishes. |
| `analyze_results.py` | Recomputes every number in this document from `results/full_run/results.jsonl`. `--check` asserts the headline numbers (run by CI). |
| `results/full_run/results.jsonl` | One line per episode: instruction, success, steps, per-inference and per-step times, step sizes, every gate event with reason and action, every injected fault, end-effector range, GPU peak. |
| `results/full_run/summary.json`, `gate_calibration.json`, `qwen_instructions.json` | Group summary, gate envelope, Qwen requests and replies with timing. |
| `results/probes/` | Probe episodes (1, 10 and 50 executed steps per inference; first gate version). |
| `results/logs/` | Console logs of the smoke test, the probe and the full run. |
| `launch/` | The shell scripts that built the environment in WSL2 and started each step. Paths assume the work folder `D:\BotRanch_work` (`/mnt/d/BotRanch_work`). |
| `ja/` | Japanese edition of this report. |
| `de/` | German edition of this report. |
| `figures/` | The test shown stage by stage as one long image, in English and in German. |
| `figures/real_pictures/` | The test in pictures, with real frames from the simulator: [English](figures/real_pictures/EN.md), [German](figures/real_pictures/DE.md). |
| `demo/` | 95-second 480p demo video with three complete simulator recordings: [English](demo/BotRanch_VLA_Test_Demo_480p_EN.mp4), [German](demo/BotRanch_VLA_Test_Demo_480p_DE.mp4). No sound. |

## Reproduce

Requires an NVIDIA GPU with CUDA, WSL2 or Linux, and network access to Hugging Face, PyPI and Ollama.

```bash
bash launch/03_setup.sh                 # environment, LeRobot + LIBERO, SmolVLA weights
bash launch/04_fix_torch_and_smoke.sh   # torch build matching the driver, one-episode smoke test
bash launch/05_probe.sh                 # starts Ollama and pulls qwen2.5:7b (plus a short probe)
bash launch/07_full_run.sh              # A x2 -> gate calibration -> B,C,D,E x1 -> B,C,D,E x2
python analyze_results.py               # tables from results/full_run/results.jsonl
```

The user requests in `USER_REQUESTS` and their copies in the logs are test input and are intentionally in Chinese.
