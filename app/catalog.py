"""What a data folder holds: its videos, SRTs, flight logs, lidar logs and vessel tracks, each read once.

Reading a file (opening a video, parsing a log) is the slow part of finding flights. What was read is
remembered in the project's cache folder, by each file's path, size and date, so a later search reads
only files that are new or have changed. Files are read several at a time.

Only what finding and matching flights needs is kept: a video's size, length and clock, an SRT's clock
and a few positions, a log's first and last times, its local time zone and a position every 10 s.
"""
from __future__ import annotations

import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path, PurePosixPath

import numpy as np

from . import importers, media
from .config import read_json, write_json
from .importers import dji_srt
from .media import SHARED_DIR

VERSION = 2                 # 2: vessel tracks are recognized (files read before as "other" are read again)
SKIP_DIRS = {"_scratch", "__MACOSX", "$RECYCLE.BIN", "System Volume Information", "node_modules", SHARED_DIR}       # SHARED_DIR: playback copies
LOG_TYPES = {".csv", ".txt", ".tsv"}
WANTED = media.VIDEO_TYPES | LOG_TYPES | {".srt", ".lrf"}
TRACK_S = 10.0          # seconds between the positions kept for a log or SRT
WORKERS = 6


def _track(t, lat, lon, step=TRACK_S) -> list:
    """[[t, lat, lon], …] about every `step` seconds, where the position is known."""
    t, lat, lon = (np.asarray(x, float) for x in (t, lat, lon))
    ok = np.isfinite(t) & np.isfinite(lat) & np.isfinite(lon) & ((np.abs(lat) > 1e-6) | (np.abs(lon) > 1e-6))
    t, lat, lon = t[ok], lat[ok], lon[ok]
    if not len(t):
        return []
    idx = np.unique(np.clip(np.searchsorted(t, np.arange(t[0], t[-1] + step, step)), 0, len(t) - 1))
    return [[round(float(t[i]), 2), round(float(lat[i]), 6), round(float(lon[i]), 6)] for i in idx]


def read_file(path: Path) -> dict:
    """What one file is, and what finding flights needs from it. A file that can't be used gets a `problem`."""
    ext = path.suffix.lower()
    try:
        if ext in media.VIDEO_TYPES:
            return {"kind": "video", "info": media.probe(path)}
        if ext == ".lrf":
            return {"kind": "lrf"}
        if ext == ".srt":
            d = dji_srt.read(path)
            return {"kind": "srt", "info": {"clock_start": d["meta"]["clock_start"], "track": _track(d["media_t"], d["lat"], d["lon"])}}
        who = importers.identify(path)
        if not who:
            return {"kind": "other"}
        got = importers.read(who[0], who[1], path)
        info = {"importer": who[1], "start": float(got["t"][0]), "end": float(got["t"][-1]), "local_offset_h": got["meta"].get("local_offset_h")}
        if who[0] == "log":
            info["track"] = _track(got["t"], got["lat"], got["lon"])
        return {"kind": who[0], "info": info}
    except (media.MediaProblem, importers.ImportProblem) as e:
        return {"kind": "video" if ext in media.VIDEO_TYPES else "srt" if ext == ".srt" else "log", "problem": str(e)}
    except (ValueError, KeyError, IndexError, OSError) as e:
        return {"kind": "video" if ext in media.VIDEO_TYPES else "srt" if ext == ".srt" else "log",
                "problem": f"{path.name} couldn't be read: {e}"}


def _plain(x):
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(type(x).__name__)


class Catalog:
    def __init__(self, root: Path, file: Path | None):
        self.root, self.file, self.files = root, file, {}
        self.lock = threading.Lock()
        if file:
            got = read_json(file, {}, "The list of what the data folder holds")       # damaged: read again from the files
            if isinstance(got, dict) and got.get("version") == VERSION and isinstance(got.get("files"), dict):
                self.files = got["files"]

    def save(self):
        if self.file:
            with self.lock:
                data = json.loads(json.dumps({"version": VERSION, "files": self.files}, default=_plain))
            write_json(self.file, data, keep=False)        # it can always be made again

    def walk(self, sub: str = "") -> dict[str, tuple[int, int]]:
        """Every file of a wanted type under the root (or a folder of it): path -> (size, date). Only names and sizes are looked at."""
        start = self.root / sub if sub else self.root
        out = {}
        for d, dirs, files in os.walk(start):
            dirs[:] = sorted(x for x in dirs if not x.startswith(".") and x not in SKIP_DIRS and not (Path(d) / x / "project.json").exists())
            for n in files:
                if n.startswith(".") or Path(n).suffix.lower() not in WANTED:
                    continue
                p = Path(d) / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                out[p.relative_to(self.root).as_posix()] = (st.st_size, st.st_mtime_ns)
        return out

    def refresh(self, sub: str | None = "", progress=None, stop: threading.Event | None = None) -> dict[str, dict]:
        """Bring the index up to date and return it.

        Logs anywhere in the data folder are read, since a flight's log is often kept apart from its videos.
        Videos and SRTs are read only under `sub` (all of the data folder when it's empty, none when it's None).
        """
        here = self.walk()
        if sub is None:
            inside = lambda rel: False          # noqa: E731
        else:
            sub = PurePosixPath(sub).as_posix().strip("/") if sub not in ("", ".") else ""
            inside = (lambda rel: True) if not sub else (lambda rel: rel == sub or rel.startswith(sub + "/"))
        with self.lock:
            for rel in [r for r in self.files if r not in here]:        # gone from the drive
                del self.files[rel]
            todo = [rel for rel, (size, mt) in here.items()
                    if (self.files.get(rel) or {}).get("stamp") != [size, mt]
                    and (Path(rel).suffix.lower() in LOG_TYPES or inside(rel))]
        if progress:
            progress(0, len(todo))
        done = 0
        if todo:
            with ThreadPoolExecutor(min(WORKERS, len(todo))) as pool:
                jobs = {pool.submit(read_file, self.root / rel): rel for rel in todo}
                for j in as_completed(jobs):
                    if stop is not None and stop.is_set():
                        for x in jobs:
                            x.cancel()
                        break
                    rel = jobs[j]
                    with self.lock:
                        self.files[rel] = {"stamp": list(here[rel]), **j.result()}
                    done += 1
                    if progress:
                        progress(done, len(todo))
        self.save()
        return self.files

    def of(self, kind: str) -> dict[str, dict]:
        return {rel: e for rel, e in self.files.items() if e.get("kind") == kind and "problem" not in e}
