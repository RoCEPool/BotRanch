# Open-source readiness

This package is a BotRanch Community Technology Preview.

Verified in the preparation environment:

- Python syntax compilation for every included source file.
- MVP, V2, V3 and V4 core tests.
- V4 storage round-trip test.
- V5 scene compiler and physical runtime tests.
- V5 decode-loop, two-tier control-plane and distributed-render tests (software references; several processes on one machine).

Still open:

License: Apache License 2.0 (see `LICENSE`), selected on 2026-12-04.

1. Run the CI workflow in a clean Git hosting environment.
2. Complete a Blender headless render test on a supported Blender version.
3. Validate the RoCEPool mount and AWS EFA counters on actual infrastructure.
4. Do not describe the current package as production-grade distributed rendering. Dispatch, retry, lease locks and deterministic merge are implemented in `04_Physical_AI_V5/distributed_render/` and tested on one machine; a run on three real nodes over a RoCEPool mount, and the Blender shard mode, are still to be validated.
5. Do not describe `decode_loop/` or `two_tier/` as model or device implementations. They use rule-based stand-ins for the models and a simulated workstation.
