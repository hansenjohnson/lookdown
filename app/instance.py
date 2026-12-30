"""One copy of the program per computer.

Two copies running at once (one started on another port, or from another folder) would both edit the same projects'
annotations, and each would overwrite the other's work. So the program holds an exclusive lock on `running.lock` in this
computer's settings folder for as long as it runs. The operating system releases the lock when the process ends, even
after a crash, so a leftover file never stops a start. `running.json` beside it says where the running copy is (its
process and port), so a second start opens a window onto it instead. (Spyhop does the same.)
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

_held = None          # the open lock file, kept for the life of the process


def lock_path() -> Path:
    from .config import settings_dir
    return settings_dir() / "running.lock"


def info_path() -> Path:
    return lock_path().with_name("running.json")


def _try_lock(fh) -> bool:
    try:
        if sys.platform.startswith("win"):
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def running() -> dict | None:
    """Where the copy that holds the lock is ({pid, port}), if it said. Meaningful only while another process holds it."""
    try:
        got = json.loads(info_path().read_text(encoding="utf-8") or "{}")
        return got if isinstance(got, dict) and got else None
    except (OSError, ValueError):
        return None


def acquire(port: int, wait_s: float = 0.0) -> bool:
    """Take the lock, trying for wait_s seconds. True if this process is now the one copy; False if another holds it."""
    global _held
    p = lock_path()
    fh = open(p, "a+", encoding="utf-8")
    end = time.monotonic() + wait_s
    while not _try_lock(fh):
        if time.monotonic() >= end:
            fh.close()
            return False
        time.sleep(0.2)
    _held = fh
    try:
        info_path().write_text(json.dumps({"pid": os.getpid(), "port": port}), encoding="utf-8")
    except OSError:
        pass
    return True


def release() -> None:
    global _held
    if _held:
        try:
            info_path().unlink(missing_ok=True)
        except OSError:
            pass
        _held.close()
        _held = None
