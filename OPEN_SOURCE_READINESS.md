# Open-source readiness

This package is a BotRanch Community Technology Preview.

Verified in the preparation environment:

- Python syntax compilation for every included source file.
- MVP, V2, V3 and V4 core tests.
- V4 storage round-trip test.
- V5 scene compiler and physical runtime tests.

Still open:

License: Apache License 2.0 (see `LICENSE`), selected on 2026-12-04.

1. Run the CI workflow in a clean Git hosting environment.
2. Complete a Blender headless render test on a supported Blender version.
3. Validate the RoCEPool mount and AWS EFA counters on actual infrastructure.
4. Do not describe the current package as production-grade distributed rendering. Multi-node dispatch, worker retry, distributed locking and deterministic merge remain future implementation work.
