"""Log importers. Each module turns one kind of file into plain arrays in SI units.

To support a new kind of log, add a module with `sniff(path) -> bool` and `read(path) -> dict`
and list it in LOGS, LIDARS or VESSELS below. Nothing outside this folder needs to change.

A flight log is a dict of numpy arrays, all the same length:
  t          seconds since 1970, on the log's own clock (treated as UTC)
  lat, lon   degrees                height   meters above the launch point (barometer)
  heading    camera heading, deg    pitch    camera pitch, deg (-90 = straight down)
  roll       camera roll, deg       speed    m/s
plus `meta`: a dict of plain values (format, rate_hz, local_offset_h or None, notes).

A lidar log has t (UTC from its GPS), lat, lon, range_m, tilt, valid, and `meta`.

A vessel track has t (UTC, from the time zone its file gives), lat, lon, and `meta` (zone_h, zone_source, notes). Nothing else
is read from it.
"""
from __future__ import annotations

from pathlib import Path

from . import airdata, lidar_box, vessel_track

LOGS = {"airdata": airdata}
LIDARS = {"lidar_box": lidar_box}
VESSELS = {"vessel_track": vessel_track}
GROUPS = {"log": LOGS, "lidar": LIDARS, "vessel": VESSELS}


class ImportProblem(Exception):
    """A file that can't be used, with a reason a person can act on."""


def identify(path: Path) -> tuple[str, str] | None:
    """('log' | 'lidar' | 'vessel', importer name), or None if no importer knows the file."""
    for kind, group in GROUPS.items():
        for name, mod in group.items():
            try:
                if mod.sniff(path):
                    return kind, name
            except OSError:
                continue
    return None


def read(kind: str, name: str, path: Path) -> dict:
    mod = GROUPS[kind][name]
    try:
        return mod.read(path)
    except (ValueError, KeyError, IndexError) as e:
        raise ImportProblem(f"{path.name} couldn't be read: {e}") from e
