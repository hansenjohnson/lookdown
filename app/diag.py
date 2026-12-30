"""What helps find a problem: a header at each start in the log, a crash log, and a diagnostics file for bug reports.

In this computer's settings folder, logs/:
  log.txt     the log (config.setup_logging): what was done, warnings, errors with their tracebacks, errors in the page
  crash.txt   Python's own tracebacks of hard crashes (faulthandler), which can't go through the log

Save diagnostics… (About) zips the logs, this computer's settings, system and package versions, the open project's
settings file and a listing of its folder and the data folder (names and sizes only). Never a video, a log's or track's
contents, or annotations. (Spyhop does the same.)
"""
from __future__ import annotations

import faulthandler
import json
import logging
import os
import platform
import sys
import zipfile
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

from . import __version__, branding, config

log = logging.getLogger("app.diag")
_crash = None
PACKAGES = ("aiohttp", "av", "numpy", "pillow", "pygeomag")


def setup_crash_log() -> Path:
    """Python's tracebacks of a hard crash (a fault in a library, say) go to crash.txt."""
    global _crash
    p = config.log_dir() / "crash.txt"
    try:
        _crash = open(p, "a", encoding="utf-8")
        _crash.write(f"\n--- {datetime.now().isoformat(timespec='seconds')} {branding.NAME} {__version__} started\n")
        _crash.flush()
        faulthandler.enable(_crash)
    except OSError:
        pass
    return p


def system_info() -> dict:
    out = {"app": branding.NAME, "version": __version__, "python": platform.python_version(), "python_path": sys.executable,
           "system": f"{platform.system()} {platform.release()} ({platform.machine()})", "platform": platform.platform(),
           "cpus": os.cpu_count(), "settings_folder": str(config.settings_dir()), "log_folder": str(config.log_dir()),
           "projects_folder": str(config.projects_dir()), "cache_folder": str(config.cache_dir()), "packages": {}}
    for p in PACKAGES:
        try:
            out["packages"][p] = metadata.version(p)
        except metadata.PackageNotFoundError:
            out["packages"][p] = None
    try:
        import av
        out["ffmpeg"] = {k: ".".join(map(str, v)) if isinstance(v, tuple) else str(v) for k, v in av.library_versions.items()}
    except Exception:  # noqa: BLE001 - only for the report
        pass
    return out


def log_startup(project_folder: str | None = None) -> None:
    """The start-up header in the log: version, Python, system, packages and folders."""
    i = system_info()
    log.info("%s %s starting: Python %s (%s), %s; packages %s", i["app"], i["version"], i["python"], i["python_path"], i["system"],
             ", ".join(f"{k} {v}" for k, v in i["packages"].items()))
    log.info("folders: settings %s, projects %s, cache %s; project %s", i["settings_folder"], i["projects_folder"], i["cache_folder"],
             project_folder or "none")


def _listing(root: Path, depth: int = 3, limit: int = 400) -> list[str]:
    """Names and sizes under a folder, a few levels deep: no contents."""
    out = []

    def walk(d: Path, level: int):
        if len(out) >= limit:
            return
        try:
            items = sorted(d.iterdir(), key=lambda p: (p.is_file(), p.name.lower()))
        except OSError as e:
            out.append(f"{'  ' * level}({e.strerror})")
            return
        for p in items:
            if len(out) >= limit:
                out.append("  … more")
                return
            try:
                out.append(f"{'  ' * level}{p.name}{'/' if p.is_dir() else f'  {p.stat().st_size:,} bytes'}")
            except OSError:
                out.append(f"{'  ' * level}{p.name}  (can't be read)")
            if p.is_dir() and level + 1 < depth and not p.name.startswith("."):
                walk(p, level + 1)
    if root.is_dir():
        walk(root, 0)
    else:
        out.append(f"{root} isn't there")
    return out


def make_bundle(dest: Path, project=None, state: dict | None = None) -> Path:
    """The diagnostics zip, for a bug report."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("system.json", json.dumps({**system_info(), "made_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                              **(state or {})}, indent=2))
        for p in sorted(config.log_dir().glob("*")):
            if p.is_file():
                z.write(p, f"logs/{p.name}")
        s = config.settings_dir() / "settings.json"
        if s.exists():
            z.write(s, "settings.json")
        if project is not None:
            pj = project.folder / "project.json"
            if pj.exists():
                z.write(pj, "project/project.json")
            z.writestr("project/folder.txt", "\n".join([str(project.folder), *_listing(project.folder)]))
            root = project.root if project.has_root else None
            if root:
                z.writestr("project/data_folder.txt", "\n".join([str(root), *_listing(root, depth=4)]))
    return dest
