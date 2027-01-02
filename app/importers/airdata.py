"""AirData CSV exports, in whichever units they were exported."""
from __future__ import annotations

import csv
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

LENGTH = {"feet": 0.3048, "ft": 0.3048, "meters": 1.0, "m": 1.0}
SPEED = {"mph": 0.44704, "m/s": 1.0, "mps": 1.0, "km/h": 1 / 3.6, "kmh": 1 / 3.6, "kph": 1 / 3.6,
         "knots": 0.514444, "kn": 0.514444, "kts": 0.514444}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def sniff(path: Path) -> bool:
    if path.suffix.lower() != ".csv":
        return False
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        head = f.readline().lower()
    return "time(millisecond)" in head and "datetime(utc)" in head


def _columns(names: list[str]) -> dict[str, tuple[int, str]]:
    out = {}
    for i, n in enumerate(names):
        m = re.match(r"\s*([^(]+?)\s*(?:\(([^)]*)\))?\s*$", n)
        if m:
            out[m.group(1).strip().lower()] = (i, (m.group(2) or "").strip().lower())
    return out


def _epoch(text: str) -> float:
    for f in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%m/%d/%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text.strip(), f).replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    raise ValueError(f"the date and time {text!r} isn't in a format this importer knows")


def clock_start(ms: np.ndarray, whole: np.ndarray) -> float:
    """When millisecond 0 was, to a fraction of a second.

    AirData writes the date and time in whole seconds, beside a millisecond counter. Each row
    says floor(start + ms) = whole, so together the rows pin `start` to within a sample or so.
    Percentiles, not the extremes, because the logger's timing jitters.
    """
    low = whole - ms                # start can't be earlier than this
    return float((np.percentile(low, 98) + np.percentile(low + 1.0, 2)) / 2)


def local_offset_from_name(name: str, start_utc: float) -> float | None:
    """Hours from UTC to local time, from a name like Jul-4th-2026-08-50AM-Flight-Airdata.csv."""
    m = re.search(r"([A-Za-z]{3})-(\d+)(?:st|nd|rd|th)-(\d{4})-(\d\d)-(\d\d)(AM|PM)", name)
    if not m or m.group(1).lower() not in MONTHS:
        return None
    hour = int(m.group(4)) % 12 + (12 if m.group(6) == "PM" else 0)
    local = datetime(int(m.group(3)), MONTHS.index(m.group(1).lower()) + 1, int(m.group(2)), hour,
                     int(m.group(5)), tzinfo=timezone.utc).timestamp()
    h = round((local - start_utc) / 1800) / 2
    return h if -12 <= h <= 14 else None


def read(path: Path) -> dict:
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        rows = csv.reader(f)
        cols = _columns(next(rows))
        need = {k: cols[k] for k in ("time", "datetime", "latitude", "longitude", "height_above_takeoff",
                                     "gimbal_heading", "gimbal_pitch") if k in cols}
        missing = {"time", "datetime", "latitude", "longitude", "height_above_takeoff",
                   "gimbal_heading", "gimbal_pitch"} - set(need)
        if missing:
            raise ValueError("it has no column for " + ", ".join(sorted(missing)))
        roll, speed, sats, battery = cols.get("gimbal_roll"), cols.get("speed"), cols.get("satellites"), cols.get("battery_percent")
        ac_pitch, ac_roll = cols.get("pitch"), cols.get("roll")          # the aircraft's own attitude (not the gimbal's)
        length = LENGTH.get(need["height_above_takeoff"][1])
        if length is None:
            raise ValueError(f"heights are in {need['height_above_takeoff'][1]!r}, which isn't a known unit")
        vel = SPEED.get(speed[1]) if speed else None
        data, skipped = [], 0
        for r in rows:
            try:
                rec = [float(r[need["time"][0]]) / 1000, _epoch(r[need["datetime"][0]]),
                       float(r[need["latitude"][0]]), float(r[need["longitude"][0]]),
                       float(r[need["height_above_takeoff"][0]]) * length,
                       float(r[need["gimbal_heading"][0]]), float(r[need["gimbal_pitch"][0]]),
                       float(r[roll[0]] or 0) if roll else 0.0,
                       float(r[speed[0]] or 0) * vel if vel else np.nan,
                       float(r[sats[0]] or 0) if sats else np.nan,
                       float(r[battery[0]]) if battery and r[battery[0]].strip() else np.nan,
                       float(r[ac_pitch[0]]) if ac_pitch and r[ac_pitch[0]].strip() else np.nan,
                       float(r[ac_roll[0]]) if ac_roll and r[ac_roll[0]].strip() else np.nan]
            except (ValueError, IndexError):
                skipped += 1
                continue
            if abs(rec[2]) < 1e-6 and abs(rec[3]) < 1e-6:      # no GPS fix yet
                skipped += 1
                continue
            data.append(rec)
    if len(data) < 2:
        raise ValueError("it has no usable rows")
    a = np.array(data)
    a = a[np.concatenate([[True], np.diff(a[:, 0]) > 0])]
    start = clock_start(a[:, 0], a[:, 1])
    step = np.diff(a[:, 0])
    return {"t": start + a[:, 0], "lat": a[:, 2], "lon": a[:, 3], "height": a[:, 4], "heading": a[:, 5] % 360,
            "pitch": a[:, 6], "roll": a[:, 7], "speed": a[:, 8], "sats": a[:, 9], "battery": a[:, 10],
            "aircraft_pitch": a[:, 11], "aircraft_roll": a[:, 12],
            "meta": {"format": "AirData CSV", "rate_hz": round(float(1 / np.median(step)), 2), "rows": len(a),
                     "skipped": skipped, "max_gap_s": round(float(step.max()), 2),
                     "local_offset_h": local_offset_from_name(path.name, start)}}
