"""The time zone at a place: for the local time of a survey from its flight log's position (Setup › Sync).

data/timezones.bin is the world's time zones on a 0.05° grid (about 5 km), made by tools/build_timezones.py from the
boundaries of timezone-boundary-builder (© OpenStreetMap contributors, under the Open Database License 1.0, by way of
the timezonefinder-data package). That data covers land and territorial waters; further out it has nautical zones
(Etc/GMT+5…, with no daylight saving), which a survey doesn't keep, so water within about 300 km of a coast takes the
nearest coastal zone. The file is under the same license (ODbL 1.0).

The zone's offset on a date comes from Python's zoneinfo (the system's time zone database, or the tzdata package).
"""
from __future__ import annotations

import struct
import zlib
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import numpy as np

FILE = Path(__file__).parent / "data" / "timezones.bin"


@lru_cache(maxsize=1)
def _grid():
    raw = FILE.read_bytes()
    if raw[:5] != b"LKTZ1":
        raise ValueError("timezones.bin isn't in a format this version reads")
    n_head, per_deg, _ = struct.unpack("<IHH", raw[5:13])
    names = raw[13:13 + n_head].decode().split("\n")
    body = zlib.decompress(raw[13 + n_head:])
    rows, at = [], 0
    for _ in range(180 * per_deg):
        (n,) = struct.unpack_from("<H", body, at)
        r = np.frombuffer(body, np.uint16, n * 2, at + 2).reshape(n, 2)
        rows.append((np.cumsum(r[:, 0]), r[:, 1]))
        at += 2 + n * 4
    return names, per_deg, rows


def zone_at(lat: float, lon: float) -> str | None:
    """The IANA time zone at a place (such as America/Halifax), or None where the file has none."""
    names, k, rows = _grid()
    y = int(min(180 * k - 1, max(0, (90 - lat) * k)))
    x = int(((lon + 180) % 360) * k) % (360 * k)
    ends, zs = rows[y]
    n = names[int(zs[int(np.searchsorted(ends, x, side="right"))])]
    return None if n == "?" else n


def offset_h(zone: str, utc: float) -> float | None:
    """The zone's offset from UTC, in hours, at a moment (daylight saving included); None without a time zone database."""
    try:
        from zoneinfo import ZoneInfo
        off = datetime.fromtimestamp(utc, timezone.utc).astimezone(ZoneInfo(zone)).utcoffset()
    except Exception:
        return None
    return None if off is None else off.total_seconds() / 3600


def local_at(lat: float, lon: float, utc: float) -> dict | None:
    """{zone, offset_h} where and when a flight was, or None."""
    z = zone_at(lat, lon)
    if not z:
        return None
    h = offset_h(z, utc)
    return None if h is None else {"zone": z, "offset_h": h}
