"""Survey vessel tracks: a CSV from the survey software with a row per GPS fix (and more rows for sightings and effort).

Only three columns are used: the fix's time, latitude and longitude (TrkTime, TrkLatitude, TrkLongitude, or close variants).
The others (track altitude, heading, speed) aren't reliable and are never read. Columns are found by name, so their order
and the other columns can change from season to season.

The time zone is read from the time column's name, such as "TrkTime (ADT)", or from the times themselves (an ISO time
ending in Z or +hh:mm). With neither, times are taken as UTC, and `meta.notes` says so.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

# time zone abbreviations that may appear in a column name, in hours from UTC
ZONES = {"UTC": 0, "GMT": 0, "Z": 0, "NDT": -2.5, "ADT": -3, "NST": -3.5, "AST": -4, "EDT": -4, "EST": -5, "CDT": -5, "CST": -6,
         "MDT": -6, "MST": -7, "PDT": -7, "PST": -8, "AKDT": -8, "AKST": -9, "HST": -10, "WEST": 1, "BST": 1, "CET": 1, "CEST": 2}
TIME = ("trktime", "tracktime")
LAT = ("trklatitude", "tracklatitude", "trklat")
LON = ("trklongitude", "tracklongitude", "trklon", "trklong")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.(\d+))?)?\s*(Z|[+-]\d{2}:?\d{2})?$")
_US = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})(?:\.(\d+))?$")


def _key(name: str) -> str:
    return re.sub(r"\([^)]*\)", "", name).lower().replace(" ", "").replace("_", "")


def columns(header: list[str]) -> tuple[int, int, int] | None:
    """Where the time, latitude and longitude columns are, or None."""
    keys = [_key(h) for h in header]
    got = (next((i for i, k in enumerate(keys) if k.startswith(TIME)), None), next((i for i, k in enumerate(keys) if k in LAT), None),
           next((i for i, k in enumerate(keys) if k in LON), None))
    return None if None in got else got


def zone_of(name: str) -> float | None:
    """Hours from UTC that a column's name gives, such as "(ADT)" or "(UTC-3)"; None if it gives none."""
    m = re.search(r"\(([^)]*)\)", name)
    if not m:
        return None
    z = m.group(1).strip().upper()
    if z in ZONES:
        return float(ZONES[z])
    m = re.fullmatch(r"(?:UTC|GMT)\s*([+-−])\s*(\d{1,2})(?::?(\d{2}))?", z)
    if m:
        return (-1 if m.group(1) in "-−" else 1) * (int(m.group(2)) + int(m.group(3) or 0) / 60)
    return None


def parse_time(s: str) -> tuple[datetime, float | None] | None:
    """A time as written, and the offset from UTC it carries (hours), if any."""
    s = s.strip()
    m = _ISO.match(s)
    if m:
        y, mo, d, hh, mi, ss, frac, z = m.groups()
        t = datetime(int(y), int(mo), int(d), int(hh), int(mi), int(ss or 0)) + timedelta(seconds=float("0." + frac) if frac else 0)
        off = None
        if z:
            off = 0.0 if z == "Z" else (1 if z[0] == "+" else -1) * (int(z[1:3]) + int(z[-2:]) / 60)
        return t, off
    m = _US.match(s)
    if m:
        mo, d, y, hh, mi, ss, frac = m.groups()
        return datetime(int(y), int(mo), int(d), int(hh), int(mi), int(ss)) + timedelta(seconds=float("0." + frac) if frac else 0), None
    return None


def _header(path: Path) -> list[str] | None:
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        for line in f:
            if line.strip():
                return next(csv.reader([line]))
    return None


def sniff(path: Path) -> bool:
    if path.suffix.lower() not in (".csv", ".txt", ".tsv"):
        return False
    h = _header(path)
    return bool(h) and columns(h) is not None


def read(path: Path) -> dict:
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        r = csv.reader(f)
        header = next(r)
        cols = columns(header)
        if not cols:
            raise ValueError("it has no TrkTime, TrkLatitude and TrkLongitude columns")
        it, ilat, ilon = cols
        zone, notes, rows, skipped, own = zone_of(header[it]), [], [], 0, None
        for v in r:
            try:
                got = parse_time(v[it])
                lat, lon = float(v[ilat]), float(v[ilon])
            except (IndexError, ValueError):
                skipped += 1
                continue
            if got is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
                skipped += 1
                continue
            t, off = got
            own = off if own is None else own
            rows.append((t, off, lat, lon))
    if len(rows) < 2:
        raise ValueError("it has fewer than two positions")
    src = "column"
    if zone is None and own is not None:
        zone, src = own, "times"
    if zone is None:
        zone, src = 0.0, "assumed"
        notes.append(f"The time column (“{header[it]}”) doesn't say its time zone, so its times are read as UTC.")
    t = np.array([((x[0] - timedelta(hours=x[1] if x[1] is not None else zone)).replace(tzinfo=timezone.utc)).timestamp() for x in rows])
    lat, lon = np.array([x[2] for x in rows]), np.array([x[3] for x in rows])
    o = np.argsort(t, kind="stable")
    t, lat, lon = t[o], lat[o], lon[o]
    keep = np.concatenate([[True], np.diff(t) > 1e-3])          # the same time written twice: the first
    t, lat, lon = t[keep], lat[keep], lon[keep]
    return {"t": t, "lat": lat, "lon": lon,
            "meta": {"format": "Survey vessel track", "rows": len(t), "skipped": skipped, "zone_h": zone, "zone_source": src,
                     "time_column": header[it], "step_s": float(np.median(np.diff(t))) if len(t) > 1 else None, "notes": notes,
                     "local_offset_h": None}}
