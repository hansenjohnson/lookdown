"""DJI subtitle (.SRT) files: one block per video frame, with the camera's clock and position, and the lens's 35 mm equivalent
focal length (focal_len), which changes when the camera zooms (digitally, or to another camera such as a telephoto)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

_CUE = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->")
_WHEN = re.compile(r"(\d{4})[-.](\d\d)[-.](\d\d) (\d\d):(\d\d):(\d\d)[.,:](\d{3})")


def _num(block: str, key: str) -> float:
    m = re.search(rf"\b{key}\s*:\s*(-?\d+(?:\.\d+)?)", block)
    return float(m.group(1)) if m else np.nan


def read(path: Path) -> dict:
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    rows, focal = [], None
    for block in text.split("\n\n"):
        cue, when = _CUE.search(block), _WHEN.search(block)
        if not cue or not when:
            continue
        h, m, s, ms = (int(x) for x in cue.groups())
        y, mo, d, hh, mm, ss, frac = (int(x) for x in when.groups())
        clock = datetime(y, mo, d, hh, mm, ss, tzinfo=timezone.utc).timestamp() + frac / 1000
        f = _num(block, "focal_len")
        rows.append([h * 3600 + m * 60 + s + ms / 1000, clock, _num(block, "latitude"), _num(block, "longitude"),
                     _num(block, "rel_alt"), f])
        if focal is None and not np.isnan(f):
            focal = f
    if len(rows) < 2:
        raise ValueError("no frame times were found in it")
    a = np.array(rows)
    gap = a[:, 1] - a[:, 0]
    return {"media_t": a[:, 0], "clock": a[:, 1], "lat": a[:, 2], "lon": a[:, 3], "height": a[:, 4], "focal": a[:, 5],
            "meta": {"blocks": len(a), "clock_start": float(np.median(gap)),     # naive local time of media time 0
                     "clock_jitter_s": float(np.std(gap)), "focal_len": focal}}
