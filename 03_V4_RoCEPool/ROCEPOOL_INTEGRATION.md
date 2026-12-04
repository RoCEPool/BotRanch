# BotRanch V4 / RoCEPool integration (read-only upstream)

## Findings
The original V4 package is a Blender/OpenCV robot animation demo, **not** a working storage client. `pipeline_state()` reports a calculated `throughput_fps=fps*54.2` and synthetic prefetch/double-buffer status; it does not perform remote reads, writes, or memory registration. Thus there are no genuine storage API calls to replace. Changing labels would not implement storage.

## Implemented
`storage_backend.py` supplies real POSIX write+fsync/read/checksum/delete calls. RoCEPool documents a FUSE client, an LD_PRELOAD client, and a KV API; this package uses the **FUSE POSIX interface**, avoiding unverified assumptions about the KV C ABI. `benchmark_storage.py` runs the same operations on a local baseline and a pre-mounted RoCEPool path, validates SHA-256, and records median MiB/s and ratio. It refuses an unmounted RoCEPool directory.

## Usage
Start and mount RoCEPool separately following its repository instructions. Verify the mount, the transport provider, and RDMA/EFA counters independently. Then:

`python3 benchmark_storage.py --rocepool /mnt/rocepool --local /tmp/robot_factory_local_bench --size-mb 16 --iterations 5`

No live RoCEPool mount or EFA hardware is present in this execution environment, so **no measured RoCEPool comparison result is claimed**. The local baseline is POSIX disk, not a remote storage server. For a true comparison against another storage system, supply both live mounts and run the same benchmark with each path; replace `--local` with the other system's mount. Ensure identical hardware, caching, durability and data set sizes. This benchmark is a functional microbenchmark, not IO500.

## Next engineering phase
Connect real robot frame/tensor artifacts to StorageBackend and add async bounded prefetch, throughput/latency histograms, concurrency, 1/2/3-node tests, provider counters, failure injection and a separate NVMe-tier comparison. Avoid claiming the animation's synthetic throughput as measured storage performance.
