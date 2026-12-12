# Distributed frame rendering (software reference)

Splits a render into frame shards and lets workers on several nodes render them
from one shared job directory, such as a RoCEPool mount.

| File | Role |
|---|---|
| `locks.py` | Lease locks on the shared filesystem (exclusive create, renewal, takeover after expiry) and a filesystem self-check |
| `job.py` | Shard planning, worker loop, attempt records, retry, atomic commit, verification and merge |
| `renderers.py` | `preview`: deterministic software renderer. `blender`: shard mode of `factory_blender.py` |
| `cli.py` | `plan`, `worker`, `merge`, `status`, `run-local`, `selfcheck` |

## Run

Three local worker processes:

```bash
cd 04_Physical_AI_V5
python -m pytest -q tests/test_distributed_render.py
python -m distributed_render.cli run-local /tmp/botranch_job --workers 3 --seconds 4
```

Three nodes sharing a mount:

```bash
python -m distributed_render.cli selfcheck /mnt/rocepool/botranch        # once, on any node
python -m distributed_render.cli plan /mnt/rocepool/botranch/job1 --seconds 10
python -m distributed_render.cli worker /mnt/rocepool/botranch/job1      # on every node
python -m distributed_render.cli merge /mnt/rocepool/botranch/job1       # on any node, when workers exit
```

## How it works

- **Dispatch.** There is no central dispatcher process. Each worker scans for
  unfinished shards and claims one by taking its lock.
- **Locks.** A lock file is created exclusively and carries an owner token and
  an expiry time. The owner renews it while rendering.
- **Retry.** An attempt is recorded before rendering starts, so a worker that
  dies still counts. A render error releases the shard for another attempt. A
  crashed worker's lock expires and another worker takes the shard over. After
  `max_attempts` the shard is marked failed and the merge refuses to run.
- **Commit.** Frames are rendered into a private directory and moved into
  place with atomic renames, then a marker with the frame hashes is written. A
  worker that lost its lock does not commit.
- **Merge.** Every frame is checked against its marker. The manifest lists the
  frame hashes in order and is identical whichever worker rendered which
  shard; who did what goes into `report.json`.

## What the tests cover

Exclusive locking across processes, renewal and expiry, three workers sharing
a job, a manifest equal to a single-worker run, retry after a render error,
takeover after a worker is killed while holding a lock, failure after the
attempt limit, detection of a corrupted frame, and a stale owner not
committing.

## What this is not

- **Not run on three real nodes.** All tests use several processes on one
  machine and a local filesystem. A RoCEPool mount must first pass `selfcheck`;
  node clocks must agree to within the lock skew (2 s by default).
- **Blender shard mode is unvalidated.** `factory_blender.py` accepts
  `--frames-dir`, `--frame-start` and `--frame-end`, but no Blender render has
  been run. Whether Cycles output is bit-identical across nodes and GPUs is
  not known; the determinism result above is for the `preview` renderer.
- **Not wired into the web service.** `app.py` still runs single-worker jobs.
- No AWS provisioning and no RDMA or EFA verification.
