"""Multi-node frame rendering over a shared directory (software reference).

A job is split into frame shards. Workers on any number of nodes claim shards
through lease locks in the shared job directory, render them, and commit frames
and a completion marker atomically. Failed or abandoned shards are retried, and
the merge step verifies every frame hash and writes a deterministic manifest.

Tested with several worker processes on one machine. See README.md for what a
real three-node run on a RoCEPool mount still has to prove.
"""
