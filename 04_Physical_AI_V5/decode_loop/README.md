# Phase 1 continuous decoding closed loop (software reference)

This package implements the interfaces and control flow of the Phase 1 design in
[`../docs/`](../docs/): after the AMR arrives, the arm picks the workpiece and
places it at a fixed workstation.

| File | Role in the design |
|---|---|
| `protocol.py` | Task input, action candidate, execution feedback and plan revocation messages; action vocabulary; token grammar; preconditions |
| `decoder.py` | On-device decoder: one host submission, token loop, grammar-constrained greedy selection, per-token commit, bounded output queue with back-pressure, cancellation |
| `workstation.py` | Simulated workstation (the physical facts) and the action execution controller |
| `coordinator.py` | Task coordinator: snapshot, submission, execution gate, feedback handling, plan revocation and replanning |
| `run_cases.py` | Repeats the normal and exception cases and prints an acceptance report |

## Run

```bash
cd 04_Physical_AI_V5
python -m pytest -q tests/test_decode_loop.py
python -m decode_loop.run_cases --cycles 200
```

## What the tests cover

- Low level: 128 tokens generated continuously after a single submission with
  no further host start; early EOS; back-pressure pausing at a commit boundary
  without losing order; cancellation; deterministic output.
- Normal pick and place, closed only when the controller confirms the
  workpiece is at the place position and the gripper is open.
- Exceptions: grip failure (plan invalidated, bounded retries), workpiece
  missing (nothing reaches the controller), AMR leaving and returning,
  duplicate and late feedback, timeout with the action executed, lost command,
  controller restart, task cancellation.
- An action from a revoked plan is rejected by the controller. The count of
  stale actions executed is zero in every case.

## What this is not

- **The default decoder is not a model.** `ReferencePolicyModel` is a
  table-driven policy that produces logits for the reference plan, so that the
  loop, grammar, commit and queue logic can be exercised anywhere.
- **A real model can be plugged in, but no result is recorded yet.**
  `llm_decoder.py` drives the same loop from a locally served model: one
  streaming request per plan, decoding constrained to the action schema by the
  server, actions published as they complete. `../run_real_models.sh` runs
  every case on it and writes `real_model_report.json`. The adapter is tested
  against a scripted stand-in server only; how well a given model plans is
  whatever that report shows on the machine that runs it.
- **Not a device.** There is no FPGA or ASIC, no KV memory, no DMA and no
  eXiom path here. `kv_committed` only tracks the commit position.
- **Not a workstation.** The scene is a small state machine, not Blender and
  not a physical cell. Milestones B (Blender closed loop), C (target device)
  and D (long-duration run) of the design remain open.
- Latencies printed by `run_cases` are wall-clock times of this Python
  reference on the host that runs it. They are not acceptance figures.
