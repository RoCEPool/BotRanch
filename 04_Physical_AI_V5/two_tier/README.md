# Two-tier edge/cloud control plane (software reference)

This package implements the control boundary of the two-tier architecture
design in [`../../06_Design_Documents_and_Business_Plan/`](../../06_Design_Documents_and_Business_Plan/):
the cloud plans and suggests, the edge verifies and executes, and the cloud can
never issue joint commands.

| File | Role in the design |
|---|---|
| `contract.py` | Task graph, canonical encoding, HMAC-SHA256 signature, scene version, rejection reason codes |
| `twin.py` | Digital-twin evaluation of a plan using the V5 physical runtime |
| `cloud_planner.py` | Cloud tier: candidate plans, simulation filtering, evidence, signed publication, idempotent telemetry intake |
| `edge_runtime.py` | Edge tier: gate, local policy, local feasibility check, safety controller, offline behaviour, queues |
| `run_demo.py` | One pass through the flow, printing each edge decision |

## Run

```bash
cd 04_Physical_AI_V5
python -m pytest -q tests/test_two_tier.py
python -m two_tier.run_demo
```

## What the tests cover

The blocking tests of the design, section 11.1:

- A cloud task that carries a joint command, or an unknown step, is rejected
  even when correctly signed.
- A scene version that does not match the site forces a replan.
- With the data plane down, the control path and emergency stop keep working
  and bulk data queues, then drains in order.
- Expired, replayed, wrongly signed, tampered and permission-widening tasks
  are rejected, each with its reason code.
- Late or unstructured local model output never reaches the actuator; the rule
  path takes over, and repeated anomalies isolate the model.
- When the local safety check disagrees with the cloud evidence, the safety
  check wins.

Also: the normal flow, cloud disconnection (no new cloud tasks, local loop
continues, telemetry backfilled once), and an audit record for every decision.

## What this is not

- **The default planners are not models.** `CloudPlanner` enumerates
  candidate plans and `EdgePolicy` passes approved steps through.
- **Real models can be plugged in, but no result is recorded yet.**
  `llm_planners.py` puts a locally served model in each place: the cloud model
  proposes candidates that the twin then filters, and the edge model proposes
  a local intent that may narrow the approved task but never widen it.
  `../run_real_models.sh` runs both and writes `real_model_report.json`. The
  adapters are tested against a scripted stand-in server only. A general
  30B-class and 7B-class language model is not the VLA model of the design.
- **No network.** Both tiers run in one process; there is no mTLS, transport
  or AWS deployment. The shared HMAC key stands in for device identity.
- **No real actuator or safety PLC.** `SafetyController` models the rule that
  only gated trajectories are accepted.
- The twin uses the same discrete, simplified geometry as the rest of V5.
- Edge latency targets of the design are not measured here.
