"""Putting every clock on UTC.

A flight has up to four clocks:
  camera   stamps the video (the SRT, or the file's creation time)
  log      stamps the flight log
  GPS      the clock filmed at the start of a flight, and the lidar box's own GPS: these are UTC
  media    a video's own time, from 0 at its first frame

`offset_s` is always what to ADD to a clock's reading to get UTC. Every result carries a
`sigma_s` (roughly one standard deviation) and a sentence saying where it came from.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import numpy as np

from .geo import to_local

TICK_SIGMA = 0.1        # finding the frame where the display changes, plus the display's own delay
UNCHECKED_SIGMA = 2.0
CONTAINER_SIGMA = 0.6   # creation times are whole seconds
LIDAR_SIGMA = 0.5       # one fix a second, written after the fix


def _scan(cost, lo: float, hi: float) -> tuple[float, float, float]:
    """The offset with the lowest cost: (offset, cost there, typical cost)."""
    grid = np.arange(lo, hi + 1e-9, 0.5)
    v = np.array([cost(x) for x in grid])
    if not np.isfinite(v).any():
        raise ValueError("no overlap")
    best, typical = float(grid[np.nanargmin(v)]), float(np.nanmedian(v))
    for step in (0.1, 0.02):
        near = best + np.arange(-8, 9) * step
        w = np.array([cost(x) for x in near])
        best = float(near[np.nanargmin(w)])
    return best, float(cost(best)), typical


def match_srt_to_log(clips: list[tuple], log: dict) -> dict | None:
    """Slide the SRTs' heights and positions along the log until they agree.

    clips: (camera clock, lat, lon, height) per SRT. Returns the camera clock minus the log clock.
    """
    use = []
    for t, la, lo, h in clips:
        k = slice(None, None, max(1, len(t) // 2000))
        use.append((t[k], la[k], lo[k], h[k]))
    la0, lo0 = float(np.median(log["lat"])), float(np.median(log["lon"]))
    lx, ly = to_local(log["lat"], log["lon"], la0, lo0)

    def cost(d, parts=False):
        dh, dp, n = [], [], 0
        for t, la, lo, h in use:
            k = (t > log["t"][0] + d) & (t < log["t"][-1] + d)
            if k.sum() < 20:
                continue
            q = t[k] - d
            r = h[k] - np.interp(q, log["t"], log["height"])
            x, y = to_local(la[k], lo[k], la0, lo0)
            ex, ey = x - np.interp(q, log["t"], lx), y - np.interp(q, log["t"], ly)
            dh.append(np.nanstd(r))
            dp.append(np.sqrt(np.nanvar(ex) + np.nanvar(ey)))
            n += k.sum()
        if n < 60:
            return np.nan
        a, b = float(np.mean(dh)), float(np.mean(dp))
        return (a, b) if parts else a / 0.1 + b / 1.0

    try:
        d, c, typical = _scan(cost, -90, 90)
    except ValueError:
        return None
    if typical < 3 * c:             # the drone hardly moved: any offset fits about as well
        return None
    dh, dp = cost(d, parts=True)
    return {"camera_minus_log_s": round(d, 2), "height_rms_m": round(dh, 3), "position_rms_m": round(dp, 2)}


LIDAR_SEARCH_S = 180       # how far the flight log's clock may be from the lidar box's GPS time (one log was 60 s off)
LIDAR_FIT_M = 15           # a track fit within this is good to LIDAR_SIGMA; worse GPS (to LIDAR_ROUGH_M) only to LIDAR_ROUGH_SIGMA
LIDAR_ROUGH_M, LIDAR_ROUGH_SIGMA = 40, 2.0


def match_lidar_to_log(lidar: dict, log: dict) -> dict | None:
    """Slide the lidar box's GPS track along the drone's. Returns UTC minus the log clock, with how far apart the tracks
    stay and how well that fixes the time (sigma_s).

    Only the time is needed from this (the box keeps GPS time), so a box whose GPS wanders 20-40 m still matches, if
    the best time fits far better than a typical one; it is then counted as good to about 2 s instead of half a second."""
    la0, lo0 = float(np.median(log["lat"])), float(np.median(log["lon"]))
    lx, ly = to_local(log["lat"], log["lon"], la0, lo0)
    x, y = to_local(lidar["lat"], lidar["lon"], la0, lo0)
    window = lambda d: (lidar["t"] > log["t"][0] + d + 15) & (lidar["t"] < log["t"][-1] + d - 5)
    # Each time tried must overlap at least half as much of the flight as the best-overlapping one: a time that
    # overlaps only a minute, the drone sitting on the deck, would fit well and mean nothing.
    need = max(60, 0.5 * max(int(window(d).sum()) for d in np.arange(-LIDAR_SEARCH_S, LIDAR_SEARCH_S + 1, 5.0)))

    def cost(d):
        k = window(d)
        if k.sum() < need:
            return np.nan
        q = lidar["t"][k] - d
        ex, ey = x[k] - np.interp(q, log["t"], lx), y[k] - np.interp(q, log["t"], ly)
        # RMS, not the median: only the moving parts tell the time, and most of a flight can be a hover.
        # The two GPS units' constant disagreement is taken out; single wild fixes are capped.
        return float(np.sqrt(np.mean(np.minimum((ex - np.median(ex)) ** 2 + (ey - np.median(ey)) ** 2, 200.0 ** 2))))

    try:
        d, c, typical = _scan(cost, -LIDAR_SEARCH_S, LIDAR_SEARCH_S)
    except ValueError:
        return None
    if typical < 3 * c or c > LIDAR_ROUGH_M:
        return None
    return {"utc_minus_log_s": round(d, 2), "position_error_m": round(c, 1),
            "sigma_s": LIDAR_SIGMA if c <= LIDAR_FIT_M else LIDAR_ROUGH_SIGMA}


_READING = re.compile(r"^\s*(\d{1,2}):(\d\d):(\d\d)(?:\.(\d+))?\s*([AaPp])?\.?[Mm]?\.?\s*$")


def read_clock(text: str, near_utc: float, tz_h: float) -> tuple[float, float]:
    """(UTC, hours from UTC to the displayed time) for a filmed clock's reading.

    The camera's own clock (near_utc) supplies the date, and AM or PM if it isn't typed. If the
    reading only makes sense in another time zone, that zone is returned.
    """
    m = _READING.match(text)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59 or int(m.group(3)) > 59:
        raise ValueError("Type the time as shown on the clock, like 5:41:36 PM or 17:41:36.")
    h = int(m.group(1))
    sec = int(m.group(2)) * 60 + int(m.group(3)) + (float("0." + m.group(4)) if m.group(4) else 0.0)
    if m.group(5):
        if not 1 <= h <= 12:
            raise ValueError("With AM or PM, the hour must be 1 to 12.")
        hours = [h % 12 + (12 if m.group(5).lower() == "p" else 0)]
    else:
        hours = [h] if h > 12 or h == 0 else [h % 24, (h + 12) % 24]
    day = datetime.fromtimestamp(near_utc, timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    def nearest(tz):
        return min((day + k * 86400 + x * 3600 + sec - tz * 3600 for x in hours for k in (-1, 0, 1, 2)),
                   key=lambda u: abs(u - near_utc))

    got = nearest(tz_h)
    if abs(got - near_utc) <= 900:
        return got, tz_h
    zone = min((z / 2 for z in range(-24, 29)), key=lambda z: (abs(nearest(z) - near_utc), abs(z - tz_h)))
    if abs(nearest(zone) - near_utc) <= 120:        # stricter: with every half hour allowed, a typing slip could fit one
        return nearest(zone), zone
    raise ValueError("That doesn't fit the camera's clock, even in another time zone. Check the reading, and that this"
                     " is the right clip.")


def resolve(clips: list[dict], log_match: dict | None, lidar_match: dict | None, log_nudge: float = 0.0,
            motion_match: dict | None = None) -> dict:
    """Work out UTC for every clip and for the log.

    clips: {id, camera_start (nominal UTC of media time 0, by the camera clock), source: 'srt' | 'container' | None,
            anchor: {media_s, utc} | None}
    """
    marks = [(c["anchor"]["utc"] - (c["camera_start"] + c["anchor"]["media_s"]), c) for c in clips
             if c.get("anchor") and c.get("camera_start") is not None]
    if marks:
        off = float(np.mean([m[0] for m in marks]))
        spread = max(m[0] for m in marks) - min(m[0] for m in marks)
        srt = all(m[1]["source"] == "srt" for m in marks)
        camera = {"offset_s": off, "sigma_s": float(np.hypot(TICK_SIGMA if srt else CONTAINER_SIGMA, spread / 2)),
                  "how": f"GPS clock filmed in {', '.join(m[1]['name'] for m in marks)}", "checked": True}
    elif log_match and lidar_match:      # no clock was filmed, but lidar GPS -> log -> SRT reaches the camera
        camera = {"offset_s": lidar_match["utc_minus_log_s"] - log_match["camera_minus_log_s"], "sigma_s": lidar_match.get("sigma_s", LIDAR_SIGMA),
                  "how": "Lidar box's GPS, by way of the flight log", "checked": True}
    else:
        camera = {"offset_s": 0.0, "sigma_s": UNCHECKED_SIGMA, "how": "Camera clock, not checked against GPS",
                  "checked": False}

    out = {}
    for c in clips:
        if c.get("anchor"):
            a = c["anchor"]
            out[c["id"]] = {"utc0": a["utc"] - a["media_s"], "sigma_s": TICK_SIGMA, "how": "GPS clock filmed in this clip",
                            "level": "good"}
        elif c.get("camera_start") is None:
            out[c["id"]] = {"utc0": None, "sigma_s": None, "how": "This clip has no start time. Mark its GPS clock.",
                            "level": "none"}
        else:
            s = camera["sigma_s"] if c["source"] == "srt" else float(np.hypot(camera["sigma_s"], CONTAINER_SIGMA))
            how = (camera["how"] + ", carried here by the camera's clock") if camera["checked"] else camera["how"]
            out[c["id"]] = {"utc0": c["camera_start"] + camera["offset_s"], "sigma_s": s, "how": how,
                            "level": ("good" if s <= 0.2 else "fair") if camera["checked"] else "poor"}

    level = lambda s: ("good" if s <= 0.2 else "fair") if camera["checked"] else "poor"
    by_motion = None
    if motion_match:
        # Measured in one clip, so only that clip's own uncertainty counts: the camera clock's error cancels there.
        own = out.get(motion_match.get("clip"), {}).get("sigma_s")
        s = float(np.hypot(camera["sigma_s"] if own is None else own, motion_match["sigma_s"]))
        by_motion = {"offset_s": motion_match["camera_minus_log_s"] + camera["offset_s"], "sigma_s": s, "level": level(s),
                     "how": f"Matched to the picture's movement as the camera turned (agreement {motion_match['r']:.2f}"
                            f" over {motion_match['pairs']} frame pairs)"}
    if log_match:
        log = {"offset_s": log_match["camera_minus_log_s"] + camera["offset_s"],
               "sigma_s": float(np.hypot(camera["sigma_s"], 0.1)),
               "how": f"Matched to the video's SRT by height and position (heights agree to {log_match['height_rms_m']:.2f} m)",
               "level": ("good" if camera["sigma_s"] <= 0.2 else "fair") if camera["checked"] else "poor"}
    elif by_motion:
        log = by_motion
    elif lidar_match:
        rough = lidar_match.get("sigma_s", LIDAR_SIGMA) > LIDAR_SIGMA
        log = {"offset_s": lidar_match["utc_minus_log_s"], "sigma_s": lidar_match.get("sigma_s", LIDAR_SIGMA), "level": "fair",
               "how": f"Matched to the lidar box's GPS track (within {lidar_match['position_error_m']} m"
                      + ("; its GPS wandered, so to about 2 s)" if rough else ")")}
    else:
        log = {"offset_s": 0.0, "sigma_s": UNCHECKED_SIGMA, "level": "poor", "how": "Flight log's own clock, not checked"}
    notes = []
    if by_motion and log is not by_motion:
        d = by_motion["offset_s"] - log["offset_s"]
        notes.append(f"The picture's movement agrees to {abs(d):.2f} s." if abs(d) <= max(0.3, 2 * by_motion["sigma_s"])
                     else f"The picture's movement differs from this by {abs(d):.2f} s. Check the sync.")
    if lidar_match and log is not None and "lidar" not in log["how"]:
        d = log["offset_s"] - lidar_match["utc_minus_log_s"]
        if abs(d) > 0.5:
            notes.append(f"The lidar box's GPS time puts the log {abs(d):.1f} s {'later' if d < 0 else 'earlier'} than this. The box keeps"
                         f" GPS time, so the clock this sync rests on (usually the camera's) is probably {abs(d):.1f} s"
                         f" {'behind' if d < 0 else 'ahead'}. Lidar heights are matched by the box's own track, so they aren't affected.")
    log = {**log, "notes": notes}
    if log_nudge:
        log["offset_s"] += log_nudge
        log["how"] += f", then moved {log_nudge:+.2f} s by hand"
    return {"camera": camera, "log": log, "clips": out}
