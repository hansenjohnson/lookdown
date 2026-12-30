"""The survey vessel: where it was, how it moved, and where it was relative to the drone and the whales.

The track is the vessel's GPS fixes, put on UTC (the file's time zone, then the flight's vessel clock correction,
`vessel_offset_s`, if one was set). Between fixes its position is interpolated along a straight line, but not across a
gap: a stretch longer than GAP_STEPS times the usual spacing (at least GAP_MIN_S) has no position. Speed and course over
ground come from the positions either side of a moment (a window of two fix spacings, at least WINDOW_MIN_S). Course over
ground is where the vessel was going, not where its bow pointed: the survey software's heading isn't used.

Each position carries an uncertainty (sigma_m): the GPS's own (GPS_M) plus how far the true path may bend away from the
straight line between fixes, from how much the vessel's velocity changed around them. With fixes every 30 s that can be
tens of meters in a turn; with fixes every second it is the GPS's own. `flags` say when a value is less trustworthy:
"turning" (the course changed more than TURN_DEG across the fixes either side) and "far from a fix" (more than FAR_S).

Measures are listed in DRONE_MEASURES (the vessel and the drone, along the flight) and WHALE_MEASURES (the vessel and a
whale, at each follow step). Each is a function of a moment's context; to add one, add an entry. Exports, the timeline
and the page take their columns and feeds from these lists.

Bearings are true, in degrees clockwise from north. Distances are along the sea surface, in meters.
"""
from __future__ import annotations

import math

import numpy as np

from . import geo

GPS_M = 3.0                # the GPS's own uncertainty, meters
GAP_STEPS, GAP_MIN_S = 3.0, 90.0
WINDOW_MIN_S = 10.0
TURN_DEG = 20.0
FAR_S = 45.0
LAUNCH_SEARCH_S = 300.0    # how far either side of a launch or landing the vessel's clock is looked for


def _wrap(a):
    return None if a is None else (a + 180) % 360 - 180


def _bearing(lat1, lon1, lat2, lon2) -> float:
    n, e = geo.meters_per_degree((lat1 + lat2) / 2)
    return math.degrees(math.atan2((lon2 - lon1) * e, (lat2 - lat1) * n)) % 360


def _dist(lat1, lon1, lat2, lon2) -> float:
    n, e = geo.meters_per_degree((lat1 + lat2) / 2)
    return math.hypot((lon2 - lon1) * e, (lat2 - lat1) * n)


class Track:
    def __init__(self, data: dict, offset_s: float = 0.0):
        self.t = np.asarray(data["t"], float) + offset_s
        self.lat, self.lon = np.asarray(data["lat"], float), np.asarray(data["lon"], float)
        self.meta = data.get("meta", {})
        d = np.diff(self.t)
        self.step = float(np.median(d)) if len(d) else 1.0
        self.gap = max(GAP_MIN_S, GAP_STEPS * self.step)
        self.window = max(WINDOW_MIN_S, 2 * self.step)
        n0, e0 = geo.meters_per_degree(float(np.median(self.lat)))
        self.lat0, self.lon0, self.n0, self.e0 = float(np.median(self.lat)), float(np.median(self.lon)), n0, e0
        self.x, self.y = (self.lon - self.lon0) * e0, (self.lat - self.lat0) * n0      # meters east and north

    def covers(self, a: float, b: float) -> bool:
        return self.t[0] <= b and self.t[-1] >= a

    def crop(self, a: float, b: float, margin: float = 300.0) -> dict:
        """The fixes from `margin` seconds before a to after b, for the map and timeline."""
        k = (self.t >= a - margin) & (self.t <= b + margin)
        return {"utc": [round(float(x), 2) for x in self.t[k]], "lat": [round(float(x), 7) for x in self.lat[k]],
                "lon": [round(float(x), 7) for x in self.lon[k]], "gap_s": self.gap}

    def _seg(self, u: float):
        """The fixes either side of u (i, i + 1), or None outside the track or in a gap."""
        if not self.t[0] <= u <= self.t[-1]:
            return None
        i = int(np.clip(np.searchsorted(self.t, u, side="right") - 1, 0, len(self.t) - 2))
        return None if self.t[i + 1] - self.t[i] > self.gap else i

    def xy(self, u: float):
        i = self._seg(u)
        if i is None:
            return None
        f = (u - self.t[i]) / (self.t[i + 1] - self.t[i])
        return self.x[i] + f * (self.x[i + 1] - self.x[i]), self.y[i] + f * (self.y[i + 1] - self.y[i])

    def at(self, u: float | None) -> dict | None:
        """Where the vessel was at UTC u, how it was moving, and how sure that is; None where it isn't known."""
        if u is None:
            return None
        i = self._seg(u)
        if i is None:
            return None
        x, y = self.xy(u)
        a, b = self.xy(u - self.window / 2), self.xy(u + self.window / 2)
        if a is None or b is None:                  # near an end or a gap: the segment it is on
            a, b, span = (self.x[i], self.y[i]), (self.x[i + 1], self.y[i + 1]), self.t[i + 1] - self.t[i]
        else:
            span = self.window
        vx, vy = (b[0] - a[0]) / span, (b[1] - a[1]) / span
        speed = math.hypot(vx, vy)
        course = math.degrees(math.atan2(vx, vy)) % 360 if speed > 0.05 else None
        # how far the path may bend from the straight line between the fixes: half the change in velocity times the times
        # to each fix, from the segments before and after
        dt = self.t[i + 1] - self.t[i]
        f = (u - self.t[i]) / dt
        acc, turn = 0.0, 0.0
        vs = []
        for j in (i - 1, i, i + 1):
            if 0 <= j < len(self.t) - 1 and self.t[j + 1] - self.t[j] <= self.gap:
                h = self.t[j + 1] - self.t[j]
                vs.append(((self.x[j + 1] - self.x[j]) / h, (self.y[j + 1] - self.y[j]) / h))
        if len(vs) >= 2:
            acc = max(math.hypot(p[0] - q[0], p[1] - q[1]) for p, q in zip(vs, vs[1:])) / dt
            hs = [math.degrees(math.atan2(*v)) for v in vs if math.hypot(*v) > 0.3]
            turn = max((abs(_wrap(p - q)) for p, q in zip(hs, hs[1:])), default=0.0)
        sigma = GPS_M + 0.5 * acc * (f * dt) * ((1 - f) * dt)
        flags = (["turning"] if turn > TURN_DEG else []) + (["far from a fix"] if min(f, 1 - f) * dt > FAR_S else [])
        return {"utc": u, "lat": float(self.lat0 + y / self.n0), "lon": float(self.lon0 + x / self.e0), "speed": float(speed),
                "course": None if course is None else float(course), "sigma_m": float(sigma), "flags": flags}


# ---------------------------------------------------------------- measures
def _rel(course, bearing):
    """The vessel's course relative to a bearing: 0 heading straight along it, positive to the right."""
    return None if course is None or bearing is None else _wrap(course - bearing)


def _toward(v, bearing):
    """The part of the vessel's speed toward a bearing (negative: away)."""
    return None if v["course"] is None else v["speed"] * math.cos(math.radians(v["course"] - bearing))


def _between(v, lat, lon):
    return None if lat is None else (_dist(v["lat"], v["lon"], lat, lon), _bearing(v["lat"], v["lon"], lat, lon))


# Each: id (column and feed name), name (for people), unit ("m", "m/s" or "deg"), and f(ctx) -> value or None. The context:
# v (Track.at), and for drone measures d (lat, lon of the drone), for whale measures w (lat, lon, heading of the whale).
DRONE_MEASURES = [
    {"id": "vessel_speed_mps", "name": "Vessel speed", "unit": "m/s", "f": lambda c: c["v"]["speed"]},
    {"id": "vessel_course_deg", "name": "Vessel course over ground", "unit": "deg", "f": lambda c: c["v"]["course"]},
    {"id": "vessel_drone_m", "name": "Vessel to drone", "unit": "m", "f": lambda c: c["vd"] and c["vd"][0]},
    {"id": "bearing_vessel_to_drone_deg", "name": "Bearing, vessel to drone", "unit": "deg", "f": lambda c: c["vd"] and c["vd"][1]},
    {"id": "bearing_drone_to_vessel_deg", "name": "Bearing, drone to vessel", "unit": "deg", "f": lambda c: c["vd"] and (c["vd"][1] + 180) % 360},
    {"id": "vessel_course_rel_drone_deg", "name": "Vessel course relative to the drone", "unit": "deg",
     "f": lambda c: c["vd"] and _rel(c["v"]["course"], c["vd"][1])},
    {"id": "vessel_toward_drone_mps", "name": "Vessel speed toward the drone", "unit": "m/s", "f": lambda c: c["vd"] and _toward(c["v"], c["vd"][1])},
]
WHALE_MEASURES = [
    {"id": "vessel_whale_m", "name": "Vessel to whale", "unit": "m", "f": lambda c: c["vw"] and c["vw"][0]},
    {"id": "bearing_vessel_to_whale_deg", "name": "Bearing, vessel to whale", "unit": "deg", "f": lambda c: c["vw"] and c["vw"][1]},
    {"id": "vessel_rel_whale_heading_deg", "name": "Vessel relative to the whale's heading", "unit": "deg",
     "f": lambda c: c["vw"] and c["w"].get("heading") is not None and _wrap((c["vw"][1] + 180) % 360 - c["w"]["heading"])},
    {"id": "vessel_course_rel_whale_deg", "name": "Vessel course relative to the whale", "unit": "deg",
     "f": lambda c: c["vw"] and _rel(c["v"]["course"], c["vw"][1])},
    {"id": "vessel_toward_whale_mps", "name": "Vessel speed toward the whale", "unit": "m/s", "f": lambda c: c["vw"] and _toward(c["v"], c["vw"][1])},
    {"id": "vessel_speed_mps", "name": "Vessel speed", "unit": "m/s", "f": lambda c: c["v"]["speed"]},
    {"id": "vessel_course_deg", "name": "Vessel course over ground", "unit": "deg", "f": lambda c: c["v"]["course"]},
]
DIGITS = {"m": 1, "m/s": 2, "deg": 1}


def _measure(list_, ctx):
    out = {}
    for m in list_:
        try:
            x = m["f"](ctx)
        except (TypeError, ValueError, ZeroDivisionError):
            x = None
        out[m["id"]] = None if x is None or x is False or (isinstance(x, float) and not math.isfinite(x)) else round(float(x), DIGITS[m["unit"]])
    return out


def drone_measures(v: dict | None, lat, lon) -> dict:
    if not v:
        return {m["id"]: None for m in DRONE_MEASURES}
    return _measure(DRONE_MEASURES, {"v": v, "d": {"lat": lat, "lon": lon}, "vd": _between(v, lat, lon)})


def whale_measures(v: dict | None, lat, lon, heading) -> dict:
    """The vessel and a whale at one step. Its position fields (vessel_lat, vessel_lon, vessel_sigma_m, vessel_flags) come too."""
    base = {"vessel_lat": None, "vessel_lon": None, "vessel_sigma_m": None, "vessel_flags": []}
    if not v:
        return {**base, **{m["id"]: None for m in WHALE_MEASURES}}
    base = {"vessel_lat": round(v["lat"], 7), "vessel_lon": round(v["lon"], 7), "vessel_sigma_m": round(v["sigma_m"], 1), "vessel_flags": v["flags"]}
    return {**base, **_measure(WHALE_MEASURES, {"v": v, "w": {"lat": lat, "lon": lon, "heading": heading}, "vw": _between(v, lat, lon)})}


def series(track: Track, utc: list, lat: list, lon: list, every_s: float = 1.0) -> dict:
    """The drone measures along the flight, about every `every_s` seconds, for the timeline."""
    out = {"utc": [], **{m["id"]: [] for m in DRONE_MEASURES}, "sigma_m": []}
    last = -1e18
    for u, la, lo in zip(utc, lat, lon):
        if u is None or u - last < every_s:
            continue
        last = u
        v = track.at(u)
        got = drone_measures(v, la, lo) if la is not None else drone_measures(None, None, None)
        if v and la is None:
            got.update({k: x for k, x in drone_measures(v, v["lat"], v["lon"]).items() if k in ("vessel_speed_mps", "vessel_course_deg")})
        out["utc"].append(round(u, 2))
        for k, x in got.items():
            out[k].append(x)
        out["sigma_m"].append(None if not v else round(v["sigma_m"], 1))
    return out


def csv_rows(F, every_s: float = 1.0):
    """The vessel along the flight, one row about every `every_s` seconds: for vessel.csv. Columns: CSV_COLUMNS."""
    from .metrics import when
    s = F.series()
    if not s or not F.vessel:
        return
    last = -1e18
    for u, la, lo in zip(s["utc"], s["lat"], s["lon"]):
        if u is None or u - last < every_s:
            continue
        last = u
        v = F.vessel.at(u)
        d = drone_measures(v, la, lo) if la is not None else drone_measures(None, None, None)
        yield [when(u), "" if not v else round(v["lat"], 7), "" if not v else round(v["lon"], 7), "" if not v else round(v["sigma_m"], 1),
               "" if not v else "; ".join(v["flags"]), "" if la is None else round(la, 7), "" if lo is None else round(lo, 7),
               *["" if d[m["id"]] is None else d[m["id"]] for m in DRONE_MEASURES]]


CSV_COLUMNS = ["utc", "vessel_lat", "vessel_lon", "vessel_sigma_m", "vessel_flags", "drone_lat", "drone_lon", *[m["id"] for m in DRONE_MEASURES]]


# ---------------------------------------------------------------- launch and landing
def launch_check(track: Track, log: dict, log_offset: float) -> dict | None:
    """The drone takes off from the vessel and lands on it. At those moments the drone's GPS and the vessel's track should
    agree, apart from how far the launch spot is from the vessel's GPS antenna. For each: how far apart they were, and the
    vessel clock correction that would bring the vessel's track closest to the drone (meaningful only if the vessel was
    moving: along its track, the antenna's offset looks like a clock error)."""
    if not log:
        return None
    t, hgt = np.asarray(log["t"], float), np.asarray(log["height"], float)
    up = np.nonzero(hgt > 1.0)[0]
    if not len(up):
        return None
    out = []
    for name, i in (("takeoff", max(0, up[0] - 1)), ("landing", min(len(t) - 1, up[-1] + 1))):
        u, la, lo = t[i] + log_offset, float(log["lat"][i]), float(log["lon"][i])
        if not (math.isfinite(la) and math.isfinite(lo)) or (abs(la) < 1e-6 and abs(lo) < 1e-6):
            continue
        v = track.at(u)
        r = {"what": name, "utc": round(float(u), 2), "lat": round(la, 7), "lon": round(lo, 7), "distance_m": None, "bearing_deg": None,
             "vessel_speed_mps": None, "clock_s": None, "closest_m": None, "clock_note": None}
        if v:
            r.update(distance_m=round(_dist(v["lat"], v["lon"], la, lo), 1), bearing_deg=round(_bearing(v["lat"], v["lon"], la, lo), 1),
                     vessel_speed_mps=round(v["speed"], 2))
        # the vessel's clock: where along its track it came closest to the drone's spot, within a few minutes
        n, e = geo.meters_per_degree(track.lat0)
        px, py = (lo - track.lon0) * e, (la - track.lat0) * n
        best = None
        for s in np.arange(-LAUNCH_SEARCH_S, LAUNCH_SEARCH_S + 0.01, 0.5):
            q = track.xy(u + s)
            if q is not None:
                d = math.hypot(q[0] - px, q[1] - py)
                if best is None or d < best[1]:
                    best = (float(s), d)
        if best:
            r["closest_m"] = round(best[1], 1)
            if v and v["speed"] < 1.0:
                r["clock_note"] = "The vessel was barely moving, so this says little about its clock."
            elif abs(best[0]) >= LAUNCH_SEARCH_S - 1:
                r["clock_note"] = "No good match within five minutes."
            else:
                r["clock_s"] = round(-best[0], 1)       # add to the vessel's times to line it up with the drone
        out.append(r)
    if not out:
        return None
    cs = [r["clock_s"] for r in out if r["clock_s"] is not None]
    agree = len(cs) == 2 and abs(cs[0] - cs[1]) <= 10
    return {"points": out, "suggested_offset_s": round(sum(cs) / len(cs), 1) if agree else None,
            "note": None if agree else "Takeoff and landing don't agree on the vessel's clock." if len(cs) == 2 else None}
