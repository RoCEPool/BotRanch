"""Lease locks on a shared filesystem.

A lock is a file created with O_CREAT|O_EXCL. It records an owner token and an
expiry time; the owner renews it while it works. A lock whose lease has expired
can be taken over by another worker, which is how a crashed worker's shard gets
retried.

Requirements on the filesystem: exclusive create and atomic rename. Requirement
on the nodes: clocks within ``skew_s`` of each other. ``selfcheck`` tests the
first two on a given directory.

A lease lock cannot rule out that a stalled owner wakes up after its lease was
taken. The renderer is therefore built so that this is harmless: frames are
deterministic, commits are atomic renames, and an owner checks that it still
holds the lock before it commits.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Dict, Optional


class LostLock(RuntimeError):
    pass


def _read(path: Path, lease_s: float) -> Optional[Dict[str, object]]:
    try:
        raw = path.read_text()
    except FileNotFoundError:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        # Created but not yet written: treat as held for one lease from its mtime.
        try:
            return {"token": "", "owner": "?", "expires": path.stat().st_mtime + lease_s}
        except FileNotFoundError:
            return None


class LeaseLock:
    def __init__(self, path, owner: str, lease_s: float = 30.0, skew_s: float = 2.0) -> None:
        self.path, self.owner, self.lease_s, self.skew_s = Path(path), owner, lease_s, skew_s
        self.token: Optional[str] = None
        self.took_over = False

    def _create(self) -> bool:
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            return False
        token = uuid.uuid4().hex
        with os.fdopen(fd, "w") as f:
            json.dump({"owner": self.owner, "token": token, "expires": time.time() + self.lease_s}, f)
            f.flush()
            os.fsync(f.fileno())
        self.token = token
        return True

    def acquire(self) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self._create():
            return True
        held = _read(self.path, self.lease_s)
        if held is None:
            return self._create()
        if time.time() <= float(held["expires"]) + self.skew_s:
            return False
        # Lease expired. Exactly one contender wins the rename of the stale file.
        stale = self.path.with_name(self.path.name + ".stale." + uuid.uuid4().hex)
        try:
            os.rename(self.path, stale)
        except FileNotFoundError:
            return False
        try:
            os.unlink(stale)
        except FileNotFoundError:
            pass
        self.took_over = self._create()
        return self.took_over

    def holds(self) -> bool:
        held = _read(self.path, self.lease_s)
        return bool(held and self.token and held.get("token") == self.token)

    def renew(self) -> None:
        if not self.holds():
            raise LostLock(str(self.path))
        tmp = self.path.with_name(self.path.name + ".renew." + self.token)
        tmp.write_text(json.dumps({"owner": self.owner, "token": self.token, "expires": time.time() + self.lease_s}))
        os.replace(tmp, self.path)

    def release(self) -> None:
        if self.holds():
            try:
                os.unlink(self.path)
            except FileNotFoundError:
                pass
        self.token = None


def selfcheck(directory) -> Dict[str, bool]:
    """Check that a directory (for example a RoCEPool mount) gives the semantics the locks need."""
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    name = d / (".botranch_selfcheck_" + uuid.uuid4().hex)
    result = {"exclusive_create": False, "atomic_rename": False, "rename_missing_fails": False}
    fd = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    os.close(fd)
    try:
        os.close(os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        result["exclusive_create"] = True
    other = Path(str(name) + ".b")
    other.write_text("new")
    os.replace(other, name)
    result["atomic_rename"] = name.read_text() == "new" and not other.exists()
    moved = Path(str(name) + ".moved")
    os.rename(name, moved)
    try:
        os.rename(name, Path(str(name) + ".again"))
    except FileNotFoundError:
        result["rename_missing_fails"] = True
    os.unlink(moved)
    return result
