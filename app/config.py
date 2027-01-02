"""Per-computer folders and settings (never stored in a project)."""
from __future__ import annotations

import json
import logging
import os
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from .branding import NAME, SLUG


def settings_dir() -> Path:
    env = os.environ.get("APP_SETTINGS_DIR")
    if env:
        p = Path(env)
    elif sys.platform == "darwin":
        p = Path.home() / "Library" / "Application Support" / NAME
    elif sys.platform.startswith("win"):
        p = Path(os.environ.get("APPDATA", Path.home())) / NAME
    else:
        p = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / SLUG
    p.mkdir(parents=True, exist_ok=True)
    return p


def projects_dir() -> Path:
    """Where projects are kept unless one is opened from elsewhere: each in a folder of its own, named after it."""
    p = settings_dir() / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def cache_dir() -> Path:
    p = settings_dir() / "cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


# ------------------------------------------------------------------ saving files safely
# Messages for the person about files that had to be recovered (shown in the page once each).
NOTICES: list[str] = []


class WriteError(OSError):
    """A file couldn't be saved: the message says why, for people."""


def notice(msg: str) -> None:
    logging.getLogger("app").warning(msg)
    if msg not in NOTICES:
        NOTICES.append(msg)


def _bak(path: Path) -> Path:
    """The last good copy of a file: hidden beside it."""
    return path.with_name(f".{path.name}.bak")


def replace(tmp: Path, path: Path) -> None:
    """Put a finished temporary file in place. On Windows a file open in another program (Excel, say) can be locked
    for a moment: it is tried a few times, then a message says what to do."""
    last = None
    for _ in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError as e:
            last = e
            time.sleep(0.15)
    tmp.unlink(missing_ok=True)
    raise WriteError(f"{path.name} couldn't be saved: is it open in another program (such as Excel)? Close it and try again. ({last})")


def _fsync_dir(d: Path) -> None:
    """So that the new name is on the disk too (not possible, nor needed, on Windows)."""
    if sys.platform.startswith("win"):
        return
    try:
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


def write_bytes(path: Path, data: bytes) -> None:
    """Write a file so that a crash, a power cut or a full disk can't leave half a file: a temporary file of its own,
    flushed to the disk, then put in place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, 0o644)               # mkstemp makes it private to this user; this is an ordinary file
        except OSError:
            pass
        replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    _fsync_dir(path.parent)


def write_text(path: Path, text: str) -> None:
    write_bytes(path, text.encode("utf-8"))


def _parse(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data, keep: bool = True) -> None:
    """Write a JSON file safely (write_bytes), keeping the version it replaces, if that was good, as a hidden .bak
    beside it: what read_json falls back on if this one is ever damaged."""
    if keep and path.exists() and _parse(path) is not None:
        try:
            write_bytes(_bak(path), path.read_bytes())
        except OSError:
            pass
    write_bytes(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def read_json(path: Path, missing=None, what: str | None = None):
    """A JSON file written by write_json. Missing: its .bak if there is one (a save stopped between its two steps),
    else `missing`. Damaged (a power cut while it was saved, say): it is kept aside as .<name>.damaged-<time> (never
    overwritten), the .bak is used, and a notice says so; with no good copy, `missing`. `what` names it for people."""
    if not path.exists():
        got = _parse(_bak(path)) if _bak(path).exists() else None
        return missing if got is None else got
    got = _parse(path)
    if got is not None:
        return got
    aside = path.with_name(f".{path.name}.damaged-{datetime.now().strftime('%Y%m%d-%H%M%S')}")
    try:
        os.replace(path, aside)
    except OSError:
        aside = path
    good = _parse(_bak(path))
    name = what or path.name
    if good is not None:
        notice(f"{name} couldn't be read, so the copy from the save before it was used. The damaged file was kept as {aside}.")
        return good
    notice(f"{name} couldn't be read and there was no good copy of it. The damaged file was kept as {aside}.")
    return missing


def recent() -> list[str]:
    got = read_json(settings_dir() / "recent.json", [], "The list of recent projects")
    return [p for p in got if isinstance(p, str)] if isinstance(got, list) else []


def add_recent(folder: Path) -> None:
    me = str(folder)
    write_json(settings_dir() / "recent.json", [me] + [p for p in recent() if p != me][:9])


def forget_recent(folder: Path) -> None:
    me = str(folder)
    write_json(settings_dir() / "recent.json", [p for p in recent() if p != me])


def to_trash(path: Path) -> None:
    """Move a folder to the computer's Trash (the Recycle Bin on Windows), so it can be got back. OSError if it can't be."""
    path = Path(path).resolve()
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class SHFILEOPSTRUCTW(ctypes.Structure):
            _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                        ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                        ("lpszProgressTitle", wintypes.LPCWSTR)]
        # FO_DELETE with FOF_ALLOWUNDO (to the Recycle Bin), no questions, no progress, no error boxes
        names = ctypes.create_unicode_buffer(str(path) + "\0")          # the list of paths ends with two nulls
        op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(names, wintypes.LPCWSTR), None, 0x40 | 0x10 | 0x4 | 0x400, False, None, None)
        if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.fAnyOperationsAborted:
            raise OSError(f"{path.name} couldn't be moved to the Recycle Bin.")
        return
    import shutil
    if sys.platform == "darwin":
        bin_ = Path.home() / ".Trash"
        info = None
    else:                                   # the freedesktop.org Trash, as Linux file managers keep it
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "Trash"
        bin_, info = base / "files", base / "info"
        info.mkdir(parents=True, exist_ok=True)
    bin_.mkdir(parents=True, exist_ok=True)
    dest, n = bin_ / path.name, 2
    while dest.exists() or (info and (info / f"{dest.name}.trashinfo").exists()):
        dest, n = bin_ / f"{path.name} {n}", n + 1
    if info:
        from urllib.parse import quote
        (info / f"{dest.name}.trashinfo").write_text(
            f"[Trash Info]\nPath={quote(str(path))}\nDeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n", encoding="utf-8")
    shutil.move(str(path), str(dest))


def settings() -> dict:
    """This computer's own choices, such as the annotator's name."""
    got = read_json(settings_dir() / "settings.json", {}, "This computer's settings")
    return got if isinstance(got, dict) else {}


def save_settings(changes: dict) -> dict:
    s = {**settings(), **changes}
    write_json(settings_dir() / "settings.json", s)
    return s


# ------------------------------------------------------------------ the log file
LOG_NAME = "log.txt"


def log_dir() -> Path:
    p = settings_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def setup_logging(verbose: bool = False) -> Path:
    """Problems go to the console, and everything worth knowing for finding one (what was done, warnings, errors with
    their tracebacks, crashes, and errors in the page) to a log file in this computer's settings folder: the last few MB,
    kept in four files. No file contents or annotations are written to it, only what happened and where."""
    import logging.handlers
    path = log_dir() / LOG_NAME
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.WARNING)
    console.setFormatter(fmt)
    try:
        fh = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setLevel(logging.DEBUG if verbose else logging.INFO)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass                                   # a log that can't be written mustn't stop the program
    root.addHandler(console)
    for quiet in ("libav", "aiohttp.access", "PIL"):
        logging.getLogger(quiet).setLevel(logging.ERROR if quiet == "libav" else logging.WARNING)

    def crash(kind, value, tb):
        logging.getLogger("app").critical("Crashed", exc_info=(kind, value, tb))
        sys.__excepthook__(kind, value, tb)
    sys.excepthook = crash
    return path
