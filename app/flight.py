"""One flight, worked out: clocks, altitude, and where the camera was for any frame."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import geo, importers, timesync, vessel
from .importers import dji_srt

PLATFORMS = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((Path(__file__).parent / "platforms").glob("*.json"))}
ASSUMED_LAUNCH_M = 1.8       # 6 ft: the middle of the usual 2-10 ft for launches from a boat
_parsed: dict = {}


def parsed(kind: str, name: str, path: Path) -> dict:
    """Read a log once, and again only if the file changes."""
    st = path.stat()
    key = (kind, name, str(path))
    stamp = (st.st_size, st.st_mtime_ns)
    if key not in _parsed or _parsed[key][0] != stamp:
        try:
            data = dji_srt.read(path) if kind == "srt" else importers.read(kind, name, path)
        except ValueError as e:
            raise importers.ImportProblem(f"{path.name} couldn't be read: {e}") from e
        _parsed[key] = (stamp, data)
    return _parsed[key][1]


def local_h_of(rec: dict) -> float:
    """A flight record's local time zone (see Flight.local_h): its position's (position_tz), else its camera's."""
    v = (rec.get("position_tz") or {}).get("offset_h")
    return float(rec["tz_h"] if v is None else v)


def interp_angle(q, t, deg):
    return np.degrees(np.interp(q, t, np.unwrap(np.radians(deg)))) % 360


def lidar_heights(log: dict, lidar: dict, utc_minus_log: float, tilt: str = "aircraft") -> dict | None:
    """How far the laser's height above the water is from the barometer's height above launch.

    The laser often gets no echo from water, so it isn't used on its own: its good readings
    correct the barometer, which is smooth but starts from the deck and drifts.

    A box fixed to the drone reads a slant range when the drone tilts: range x cos(tilt) is the height. `tilt` says
    whose tilt: "aircraft", the drone's own pitch and roll from its log (cos(pitch) x cos(roll)), or "box", the lidar
    box's own tilt reading (its accelerometer, as CollatriX and Dawson et al. use it; readings tilted 45 degrees or
    more are left out). The box's reading can be shaken by the motors in flight (20-45 degrees with the drone near
    level), which pulls every height down; the aircraft's comes from its flight controller. A log without the
    aircraft's attitude falls back to the box's (tilt_used says which was used).
    """
    t = lidar["t"] - utc_minus_log
    k = lidar["valid"] & (t > log["t"][0]) & (t < log["t"][-1])
    base = np.interp(t, log["t"], log["height"])
    k &= base > 3
    inflight = int(((t > log["t"][0]) & (t < log["t"][-1]) & (base > 3)).sum())
    ap, ar = log.get("aircraft_pitch"), log.get("aircraft_roll")
    have = ap is not None and ar is not None and np.isfinite(ap).sum() > 10 and np.isfinite(ar).sum() > 10
    used = "aircraft" if tilt == "aircraft" and have else "box"
    if used == "aircraft":
        ok = np.isfinite(ap) & np.isfinite(ar)
        p = np.interp(t, log["t"][ok], ap[ok])
        r = np.interp(t, log["t"][ok], ar[ok])
        factor = np.cos(np.radians(p)) * np.cos(np.radians(r))
    else:
        k &= np.abs(lidar["tilt"]) < 45
        factor = np.cos(np.radians(lidar["tilt"]))
    if k.sum() < 5:
        return None
    diff = lidar["range_m"][k] * factor[k] - base[k]
    near = np.abs(diff - np.median(diff)) < 6
    if near.sum() < 5:
        return None
    mid = float(np.median(diff[near]))
    return {"t": t[k][near], "diff": diff[near], "median": mid, "sd": float(1.4826 * np.median(np.abs(diff[near] - mid))),
            "used": int(near.sum()), "readings": inflight, "rejected": int((~near).sum()), "tilt": used,
            "tilt_median_deg": round(float(np.median(np.degrees(np.arccos(np.clip(factor[k][near], -1, 1))))), 1)}


def _mode(d, width=10.0):
    """The middle of the most crowded `width`-degree stretch of differences."""
    best = max(d, key=lambda c: int((np.abs(d - c) < width / 2).sum()))
    return float(np.median(d[np.abs(d - best) < width / 2]))


def thermal_view(c: dict) -> dict:
    """The thermal video filmed with clip `c`, as a clip of its own: its id, file, SRT and size, with `sensor` set and
    `view_of` naming the clip. It shares the clip's clock."""
    t = c["thermal"]
    return {**{k: v for k, v in c.items() if k not in ("thermal", "proxy", "anchor")}, "proxy": None, "anchor": None,
            **t, "sensor": "thermal", "view_of": c["id"]}


class Flight:
    def __init__(self, rec: dict, resolve_path):
        self.rec, self.path = rec, resolve_path
        self.problems: list[str] = []
        self.profile = PLATFORMS.get(rec["platform"], next(iter(PLATFORMS.values())))
        self.log = self._load("log")
        self.lidar = self._load("lidar")
        got = self._load("vessel")
        self.vessel = vessel.Track(got, self.rec.get("vessel_offset_s") or 0.0) if got else None     # the survey vessel's track, on UTC
        self.srt = {}
        self.focal = {}            # clip or thermal video id: (media times, 35 mm equivalent focal lengths), from its SRT
        for c in rec["clips"]:
            if c.get("srt"):
                try:
                    self.srt[c["id"]] = parsed("srt", "dji_srt", self.path(c["srt"]))
                    self.focal[c["id"]] = (self.srt[c["id"]]["media_t"], self.srt[c["id"]]["focal"])
                except (OSError, importers.ImportProblem) as e:
                    self.problems.append(str(e))
            t = c.get("thermal") or {}
            if t.get("srt") and t.get("id"):
                try:
                    s = parsed("srt", "dji_srt", self.path(t["srt"]))
                    self.focal[t["id"]] = (s["media_t"], s["focal"])
                except (OSError, importers.ImportProblem):
                    pass
        self._clocks()
        self._heights()
        self.position_tz = self._position_tz()

    def _load(self, kind):
        r = self.rec.get(kind)
        if not r:
            return None
        try:
            return parsed(kind, r["importer"], self.path(r["path"]))
        except (OSError, importers.ImportProblem) as e:
            self.problems.append(f"{Path(r['path']).name}: {e}")
            return None

    # ------------------------------------------------------------ clocks
    def _position_tz(self) -> dict | None:
        """{zone, offset_h} where and when the flight log starts (its first position), or None without a log."""
        L = self.log
        if not L:
            return None
        ok = np.flatnonzero(np.isfinite(L["lat"]) & np.isfinite(L["lon"]) & ((L["lat"] != 0) | (L["lon"] != 0)))
        if not len(ok):
            return None
        from . import timezones
        i = ok[0]
        try:
            return timezones.local_at(float(L["lat"][i]), float(L["lon"][i]), float(L["t"][i]))
        except (OSError, ValueError):
            return None

    @property
    def local_h(self) -> float:
        """The local time zone shown (where the survey was): the zone where the flight log says the flight was (on its
        date, with daylight saving), else the zone the camera's clock was set to. Only for showing times; the camera's
        zone (tz_h) is what turns its clock into UTC."""
        return local_h_of({**self.rec, "position_tz": self.position_tz})

    def camera_start(self, clip: dict) -> tuple[float | None, str | None]:
        """Media time 0 by the camera's clock, taken as UTC with the flight's time zone."""
        tz = self.rec["tz_h"] * 3600
        if clip["id"] in self.srt:
            return self.srt[clip["id"]]["meta"]["clock_start"] - tz, "srt"
        made = clip["media"].get("created")
        if made is None:
            return None, None
        return made - (tz if self.rec.get("created_is_local") else 0), "container"

    def _clocks(self):
        tz = self.rec["tz_h"] * 3600
        self.log_match = self.lidar_match = None
        if self.log:
            if self.srt:
                self.log_match = timesync.match_srt_to_log(
                    [(s["clock"] - tz, s["lat"], s["lon"], s["height"]) for s in self.srt.values()], self.log)
            if self.lidar:
                self.lidar_match = timesync.match_lidar_to_log(self.lidar, self.log)
        clips = self._clip_clocks()
        self.motion_match = self._motion() if self.log else None
        self.sync = timesync.resolve(clips, self.log_match, self.lidar_match, self.rec.get("log_nudge_s", 0.0), self.motion_match)
        self.log_offset = self.sync["log"]["offset_s"]
        # a clip's thermal video was filmed with it, so it has the same clock (DJI starts both within a few milliseconds)
        for c in self.rec["clips"]:
            if c.get("thermal") and c["id"] in self.sync["clips"]:
                self.sync["clips"][c["thermal"]["id"]] = {**self.sync["clips"][c["id"]], "view_of": c["id"]}

    def _motion(self) -> dict | None:
        """The stored match of the log to the picture's movement, in this flight's camera clock."""
        m = self.rec.get("motion")
        if not m or not m.get("ok"):
            return None
        for c in self.rec["clips"]:
            at = (m.get("log_at_media0") or {}).get(c["id"])
            start, _ = self.camera_start(c)
            if at is not None and start is not None:
                return {"camera_minus_log_s": start - at, "sigma_s": m["sigma_s"], "r": m["r"], "pairs": m["pairs"], "clip": c["id"]}
        return None

    def motion_guess(self) -> float:
        """Camera clock minus log clock by everything but the picture's movement: where to start looking."""
        if self.log_match:
            return self.log_match["camera_minus_log_s"]
        s = timesync.resolve(self._clip_clocks(), None, self.lidar_match, 0.0)
        return s["log"]["offset_s"] - s["camera"]["offset_s"]

    def _clip_clocks(self):
        out = []
        for c in self.rec["clips"]:
            start, src = self.camera_start(c)
            out.append({"id": c["id"], "name": c["name"], "camera_start": start, "source": src, "anchor": c.get("anchor")})
        return out

    # ------------------------------------------------------------ height
    def _heights(self):
        self.laser = lidar_heights(self.log, self.lidar, self.lidar_match["utc_minus_log_s"], self.rec.get("lidar_tilt") or "aircraft") \
            if self.log and self.lidar and self.lidar_match else None
        src = self.rec.get("height_source", "auto")
        given = self.rec.get("launch_height_m")
        self.launch_m, self.launch_assumed = (ASSUMED_LAUNCH_M, True) if given is None else (given, False)
        self.height_source = "lidar" if self.laser and src in ("auto", "lidar") else "barometer"

    def height_at(self, q):
        """Camera height above the water at log time q (seconds)."""
        base = np.interp(q, self.log["t"], self.log["height"])
        if self.height_source == "barometer":
            return base + self.launch_m
        q1 = np.atleast_1d(q)
        corr = np.array([np.median(d) if len(d) >= 5 else self.laser["median"]
                         for d in (self.laser["diff"][np.abs(self.laser["t"] - x) < 45] for x in q1)])
        return base + (corr if np.ndim(q) else corr[0])

    # ------------------------------------------------------------ heading
    def heading_correction(self) -> tuple[float, str]:
        """Degrees to add to the log's heading to get true, and why."""
        ref = self.rec.get("heading_ref") or self.profile["heading_ref"]
        extra = self.rec.get("heading_offset_deg") or 0.0
        if ref != "magnetic" or not self.log:
            return extra, "true"
        if not hasattr(self, "_decl"):
            i = len(self.log["t"]) // 2
            self._decl = geo.declination(self.log["t"][i], self.log["lat"][i], self.log["lon"][i])
        d = self._decl
        if d is None:
            self.problems.append("The magnetic model doesn't cover this date, so headings are still magnetic.")
            return extra, "magnetic, not corrected"
        return d + extra, "magnetic"

    def heading_check(self) -> dict | None:
        """The log's heading against the GPS track, on straight steady legs.

        A drone usually flies the way its camera faces, so on those legs a true heading runs close to the
        track, and a magnetic one runs off it by the declination. Legs flown backwards or sideways
        are left out by taking the most common difference.
        """
        if not self.log:
            return None
        if hasattr(self, "_hcheck"):
            return self._hcheck
        L = self.log
        t = np.asarray(L["t"], float)
        x, y = geo.to_local(L["lat"], L["lon"], float(np.median(L["lat"])), float(np.median(L["lon"])))
        hd = np.asarray(L["heading"], float)
        diffs = []
        for a in np.arange(t[0], t[-1] - 2, 2.0):
            k = (t >= a) & (t < a + 2)
            if k.sum() < 5:
                continue
            dx, dy = x[k][-1] - x[k][0], y[k][-1] - y[k][0]
            if math.hypot(dx, dy) / 2 < 3 or np.ptp(np.unwrap(np.radians(hd[k]))) > math.radians(5):
                continue
            course = math.degrees(math.atan2(dx, dy)) % 360
            h = math.degrees(math.atan2(np.mean(np.sin(np.radians(hd[k]))), np.mean(np.cos(np.radians(hd[k]))))) % 360
            diffs.append((h - course + 180) % 360 - 180)
        out = None
        if len(diffs) >= 8:
            d = np.array(diffs)
            near = d[np.abs(d - _mode(d)) < 15]
            if len(near) >= 5:
                corr, ref = self.heading_correction()
                raw = float(np.median(near))
                out = {"legs": len(d), "used": len(near), "log_minus_track": round(raw, 1),
                       "after_correction": round((raw + corr + 180) % 360 - 180, 1)}
                decl = getattr(self, "_decl", None)
                if decl is None and self.log:
                    i = len(L["t"]) // 2
                    decl = geo.declination(L["t"][i], L["lat"][i], L["lon"][i])
                if decl is not None and abs(decl) > 6:
                    out["declination"] = round(decl, 1)
                    out["looks"] = "true" if abs(raw) < abs(decl) / 2 else "magnetic" if abs(raw + decl) < abs(decl) / 2 else None
        self._hcheck = out
        return out

    # ------------------------------------------------------------ frames
    def clip(self, cid: str) -> dict:
        """A clip, or the thermal video filmed with one (as a clip of its own: its id, file, size and `sensor`)."""
        for c in self.rec["clips"]:
            if c["id"] == cid:
                return c
            if (c.get("thermal") or {}).get("id") == cid:
                return thermal_view(c)
        raise StopIteration(cid)

    def all_clips(self) -> list:
        """Every clip, and the thermal videos filmed with them."""
        return [x for c in self.rec["clips"] for x in ([c, thermal_view(c)] if c.get("thermal") else [c])]

    def lens(self, clip: dict) -> dict:
        """The lens and sensor for a clip: the platform's, with what was changed for this flight. Where the platform's
        camera reads less of its sensor in some video modes (the X5S above 30 fps), the share of width used is chosen by
        the clip's frame rate, unless it was set for the flight."""
        if clip.get("sensor") == "thermal":           # the thermal camera's own lens and sensor
            p = dict(self.profile.get("thermal") or self.profile["camera"])
            p.pop("used_width_by_fps", None)
            return p
        own = self.rec.get("camera") or {}
        p = {**self.profile["camera"], **own}
        by = self.profile["camera"].get("used_width_by_fps")
        if by and "used_width" not in own:
            fps = clip["media"]["fps"][0] / clip["media"]["fps"][1]
            p["used_width"] = next((w for top, w in by if fps < top), by[-1][1])
        p.pop("used_width_by_fps", None)
        return p

    def camera(self, clip: dict, media_s: float | None = None, aligned: bool = True) -> geo.Camera:
        """A clip's camera, at media time media_s if given: zoomed as its SRT says then (zoom). A thermal video's has the
        RGB–thermal alignment's scale on its focal length (aligned=False: the lens as published)."""
        p = self.lens(clip)
        cam = geo.Camera.from_lens(clip["media"]["width"], clip["media"]["height"], p["focal_mm"], p["sensor_width_mm"],
                                   p["used_width"], p.get("dist", ()))
        if media_s is not None:
            cam.f *= self.zoom(clip, media_s)
        if aligned and clip.get("sensor") == "thermal":
            cam.f *= self.alignment()[1]
        return cam

    def zoom(self, clip: dict, media_s: float) -> float:
        """How far the camera was zoomed in at media time media_s: its SRT's 35 mm equivalent focal length then, over the lens's
        own (focal_eq in the platform: 24 mm for the Mavic 3's and 3TA's wide cameras). 1 without either. A DJI camera zooms
        digitally, or switches to its telephoto camera, in the middle of a clip; the field of view narrows with it."""
        base = self.lens(clip).get("focal_eq")
        got = self.focal.get(clip["id"])
        if not base or got is None:
            return 1.0
        t, f = got
        i = int(np.searchsorted(t, media_s + 1e-4, side="right")) - 1
        v = f[max(0, min(i, len(f) - 1))]
        return 1.0 if not np.isfinite(v) or v <= 0 else float(v) / float(base)

    def zoomed(self, clip: dict) -> list:
        """The stretches of a clip filmed zoomed in: [[from, to, zoom]] in media seconds (a zoom held, to within 5%)."""
        base, got = self.lens(clip).get("focal_eq"), self.focal.get(clip["id"])
        if not base or got is None:
            return []
        t, f = got
        z = np.where(np.isfinite(f) & (f > 0), f / float(base), 1.0)
        out = []
        for i in range(len(z)):
            if abs(z[i] - 1) <= 0.01:
                continue
            if out and out[-1][3] == i - 1 and abs(z[i] / out[-1][2] - 1) <= 0.05:
                out[-1][1], out[-1][3] = float(t[i]), i
            else:
                out.append([float(t[i]), float(t[i]), float(z[i]), i])
        return [[round(a, 2), round(b, 2), round(zz, 2)] for a, b, zz, _ in out if b > a]

    def alignment(self) -> tuple[np.ndarray, float]:
        """The thermal camera against the wide one (Setup › Camera, align.py): the rotation from its frame to the wide
        camera's, and the scale on its focal length. None aligned: the same way, and 1."""
        a = self.rec.get("thermal_align") or {}
        from . import align
        return align.matrix(a.get("yaw_deg") or 0, a.get("pitch_deg") or 0, a.get("roll_deg") or 0), float(a.get("scale") or 1)

    def sibling(self, clip: dict) -> dict | None:
        """The other video filmed with a clip at the same time: a clip's thermal video, or a thermal video's clip."""
        if clip.get("sensor") == "thermal":
            return self.clip(clip.get("view_of"))
        return self.clip(clip["thermal"]["id"]) if clip.get("thermal") else None

    def cross(self, src: dict, pts: list, dst: dict, media_s: float | None = None) -> list:
        """Pixels of video `src` where video `dst`, filmed with it, sees the same directions (None where it can't: behind it).
        The two cameras are centimeters apart, so from the drone's height a direction is enough, and no position is needed."""
        A, _ = self.alignment()
        cs, cd = self.camera(src, media_s), self.camera(dst, media_s)
        out = []
        for x, y in pts:
            d = cs.ray(x, y)
            d = A @ d if src.get("sensor") == "thermal" else d
            d = A.T @ d if dst.get("sensor") == "thermal" else d
            got = cd.project(d)
            out.append(None if got is None else [round(got[0], 2), round(got[1], 2)])
        return out

    def attitude(self) -> tuple[float, float]:
        """The correction to the log's camera pitch and roll, from Fit to horizon (Setup › Camera), in degrees."""
        a = self.rec.get("attitude") or {}
        return float(a.get("pitch_deg") or 0), float(a.get("roll_deg") or 0)

    def pose(self, clip: dict, media_s: float, raw: bool = False) -> dict:
        """Everything known about one moment of a clip. `position` is False outside the flight log. raw: the log's pitch and
        roll as they are, without Fit to horizon's correction."""
        utc0 = self.sync["clips"][clip["id"]]["utc0"]
        out = {"media_s": media_s, "utc": None if utc0 is None else utc0 + media_s, "position": False}
        if utc0 is None or not self.log:
            return out
        q = utc0 + media_s - self.log_offset
        L = self.log
        if not L["t"][0] <= q <= L["t"][-1]:
            return out
        i = int(np.clip(np.searchsorted(L["t"], q), 1, len(L["t"]) - 1))
        if L["t"][i] - L["t"][i - 1] > 3:       # the log has a hole here
            return out
        corr, _ = self.heading_correction()
        heading = float((interp_angle(q, L["t"], L["heading"]) + corr) % 360)
        pitch, roll = (float(np.interp(q, L["t"], L[k])) for k in ("pitch", "roll"))
        if not raw:
            dp, dr = self.attitude()
            pitch, roll = pitch + dp, roll + dr
        lat, lon = float(np.interp(q, L["t"], L["lat"])), float(np.interp(q, L["t"], L["lon"]))
        h = float(self.height_at(q))
        cam, rot = self.camera(clip, media_s), geo.rotation(heading, pitch, roll)
        if clip.get("sensor") == "thermal" and self.rec.get("thermal_align"):
            rot = rot @ self.alignment()[0]            # the thermal camera, turned against the wide one
        n, e = geo.meters_per_degree(lat)
        saz, sel = geo.sun_position(out["utc"], lat, lon)
        fp = [geo.to_surface(cam.ray(x, y), rot, h) for x, y in
              ((0, 0), (cam.width, 0), (cam.width, cam.height), (0, cam.height))]
        out.update(position=True, lat=lat, lon=lon, height=h, heading=heading, pitch=pitch, roll=roll, zoom=round(self.zoom(clip, media_s), 3),
                   rot=rot.tolist(), cam={"w": cam.width, "h": cam.height, "f": cam.f, "cx": cam.cx, "cy": cam.cy, "dist": list(cam.dist)},
                   m_per_deg=[n, e], sun=[saz, sel],
                   footprint=[geo.offset(lat, lon, *p) for p in fp] if all(fp) else None,
                   cm_per_px=100 * h / cam.f if pitch < -80 else None)
        return out

    def locate(self, clip: dict, media_s: float, points: list, pose: dict | None = None, above_m: float = 0.0) -> list:
        """Where pixels fall on the water, or on a level surface `above_m` above it (such as a deck)."""
        p = pose or self.pose(clip, media_s)
        if not p["position"]:
            return [None] * len(points)
        cam, rot, got = self.camera(clip, media_s), np.array(p["rot"]), []
        if p["height"] - above_m <= 0:
            return [None] * len(points)
        for x, y in points:
            en = geo.to_surface(cam.ray(x, y), rot, p["height"] - above_m)
            if en is None:
                got.append(None)
                continue
            lat, lon = geo.offset(p["lat"], p["lon"], *en)
            got.append({"lat": lat, "lon": lon, "east": en[0], "north": en[1]})
        return got

    # ------------------------------------------------------------ for the screen
    def summary(self) -> dict:
        corr, ref = self.heading_correction()
        out = {"id": self.rec["id"], "sync": self.sync, "log_match": self.log_match, "lidar_match": self.lidar_match,
               "motion": self.rec.get("motion"), "heading_check": self.heading_check(),
               "height": {"source": self.height_source, "launch_m": self.launch_m, "launch_assumed": self.launch_assumed}, "heading": {"correction_deg": round(corr, 2), "reference": ref},
               "problems": list(dict.fromkeys(self.problems)),
               # every clip whose zoom is known (its SRT's focal length), with its zoomed stretches (none: never zoomed)
               "zoomed": {c["id"]: self.zoomed(c) for c in self.all_clips() if c["id"] in self.focal and self.lens(c).get("focal_eq")}}
        if self.laser:
            out["height"].update({k: self.laser[k] for k in ("median", "sd", "used", "readings", "rejected", "tilt", "tilt_median_deg")})
        if self.vessel:
            out["vessel"] = self.vessel_summary()
        if self.log:
            out["log"] = {**self.log["meta"], "start": self.log["t"][0] + self.log_offset, "end": self.log["t"][-1] + self.log_offset,
                          "max_height": float(self.log["height"].max())}
        return out

    def span(self) -> tuple[float, float] | None:
        """The flight's time in UTC: its log, or else its clips."""
        if self.log:
            return float(self.log["t"][0] + self.log_offset), float(self.log["t"][-1] + self.log_offset)
        u = [(v["utc0"], v["utc0"] + c["media"]["duration"]) for c in self.rec["clips"] if (v := self.sync["clips"].get(c["id"])) and v.get("utc0") is not None]
        return (min(a for a, _ in u), max(b for _, b in u)) if u else None

    def vessel_summary(self) -> dict:
        """The vessel's track as used: the file, its clock, how often it has a fix, whether it covers the flight, and the
        launch and landing check."""
        V, sp = self.vessel, self.span()
        m = V.meta
        out = {"format": m.get("format"), "zone_h": m.get("zone_h"), "zone_source": m.get("zone_source"), "time_column": m.get("time_column"),
               "notes": m.get("notes") or [], "step_s": round(V.step, 1), "offset_s": self.rec.get("vessel_offset_s") or 0.0,
               "start": float(V.t[0]), "end": float(V.t[-1]), "covers": bool(sp and V.covers(*sp))}
        if sp:
            k = (V.t >= sp[0]) & (V.t <= sp[1])
            out["fixes_in_flight"] = int(k.sum())
            gaps = np.diff(V.t[(V.t >= sp[0] - V.gap) & (V.t <= sp[1] + V.gap)])
            out["gap_in_flight"] = bool(len(gaps) and gaps.max() > V.gap)
        if not hasattr(self, "_launch"):
            self._launch = vessel.launch_check(V, self.log, self.log_offset) if self.log else None
        out["launch"] = self._launch
        return out

    def series(self, hz: float = 5.0) -> dict | None:
        """The whole flight for the map and timeline, thinned to about `hz`."""
        if not self.log:
            return None
        L = self.log
        k = slice(None, None, max(1, int(round(L["meta"]["rate_hz"] / hz))))
        t = L["t"][k]
        corr, _ = self.heading_correction()
        dp, dr = self.attitude()

        def r(a, n):
            return [None if not math.isfinite(x) else round(float(x), n) for x in a]
        out = {"utc": r(t + self.log_offset, 2), "lat": r(L["lat"][k], 7), "lon": r(L["lon"][k], 7), "height": r(self.height_at(t), 2),
               "heading": r((L["heading"][k] + corr) % 360, 1), "pitch": r(L["pitch"][k] + dp, 1), "roll": r(L["roll"][k] + dr, 1), "speed": r(L["speed"][k], 2),
               "baro": r(L["height"][k] + self.launch_m, 2)}
        if "battery" in L and np.isfinite(L["battery"]).any():          # the battery's charge, in percent, when the log has it
            out["battery"] = r(L["battery"][k], 0)
        if self.laser:
            out["lidar"] = {"utc": r(self.laser["t"] + self.log_offset, 2),
                            "height": r(np.interp(self.laser["t"], L["t"], L["height"]) + self.laser["diff"], 2)}
        if self.vessel:
            a, b = out["utc"][0], out["utc"][-1]
            out["vessel"] = {"track": self.vessel.crop(a, b), **vessel.series(self.vessel, out["utc"], out["lat"], out["lon"]),
                             "measures": [{k: m[k] for k in ("id", "name", "unit")} for m in vessel.DRONE_MEASURES]}
        return out
