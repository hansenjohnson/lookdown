"""LidarBox logs: an Arduino logging a GPS, a laser rangefinder and an accelerometer once a second."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import numpy as np

NO_RETURN_CM = (13000.0, 15000.0)     # what the rangefinder writes when nothing came back
MIN_RANGE_M = 0.5


def sniff(path: Path) -> bool:
    if path.suffix.lower() not in (".csv", ".txt", ".tsv"):
        return False
    with open(path, encoding="utf-8", errors="replace") as f:
        head = "".join(f.readline() for _ in range(5)).lower()
    return "laser_altitude_cm" in head and "gmt_time" in head


def read(path: Path) -> dict:
    cols, rows, skipped = None, [], 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("#"):
                if "gmt_time" in line.lower():
                    cols = [c.strip().lower() for c in line.lstrip("#").strip().split("\t")]
                continue
            if cols is None or not line.strip():
                continue
            v = line.rstrip("\r\n").split("\t")
            try:
                r = dict(zip(cols, v, strict=True))
                t = datetime.strptime(r["gmt_date"] + " " + r["gmt_time"], "%Y/%m/%d %H:%M:%S")
                rows.append([t.replace(tzinfo=timezone.utc).timestamp(), float(r["latitude"]), float(r["longitude"]),
                             float(r["laser_altitude_cm"]), float(r["tilt_deg"])])
            except (ValueError, KeyError):
                skipped += 1
    if len(rows) < 2:
        raise ValueError("it has no usable rows")
    a = np.array(rows)
    a = a[np.concatenate([[True], np.diff(a[:, 0]) > 0])]
    valid = ~np.isin(a[:, 3], NO_RETURN_CM) & (a[:, 3] / 100 >= MIN_RANGE_M)      # an echo (its tilt is judged where it's used)
    return {"t": a[:, 0], "lat": a[:, 1], "lon": a[:, 2], "range_m": a[:, 3] / 100, "tilt": a[:, 4], "valid": valid,
            "meta": {"format": "LidarBox log", "rows": len(a), "skipped": skipped}}
