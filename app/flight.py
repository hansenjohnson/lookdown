"""One flight, worked out: clocks, altitude, and where the camera was for any frame."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from . import geo, importers, timesync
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


def interp_angle(q, t, deg):
    return np.degrees(np.interp(q, t, np.unwrap(np.radians(deg)))) % 360


def lidar_heights(log: dict, lidar: dict, utc_minus_log: float) -> dict | None:
    """How far the laser's height above the water is from the barometer's height above launch.

    The laser often gets no echo from water, so it isn't used on its own: its good readings
    correct the barometer, which is smooth but starts from the deck and drifts.
    """
    t = lidar["t"] - utc_minus_log
    k = lidar["valid"] & (t > log["t"][0]) & (t < log["t"][-1])
    base = np.interp(t, log["t"], log["height"])
    k &= base > 3
    inflight = int(((t > log["t"][0]) & (t < log["t"][-1]) & (base > 3)).sum())
    if k.sum() < 5:
        return None
    diff = lidar["range_m"][k] * np.cos(np.radians(lidar["tilt"][k])) - base[k]
    near = np.abs(diff - np.median(diff)) < 6
    if near.sum() < 5:
        return None
    mid = float(np.median(diff[near]))
    return {"t": t[k][near], "diff": diff[near], "median": mid, "sd": float(1.4826 * np.median(np.abs(diff[near] - mid))),
            "used": int(near.sum()), "readings": inflight, "rejected": int((~near).sum())}


def _mode(d, width=10.0):
    """The middle of the most crowded `width`-degree stretch of differences."""
    best = max(d, key=lambda c: int((np.abs(d - c) < width / 2).sum()))
    return float(np.median(d[np.abs(d - best) < width / 2]))


class Flight:
    def __init__(self, rec: dict, resolve_path):
        self.rec, self.path = rec, resolve_path
        self.problems: list[str] = []
        self.profile = PLATFORMS.get(rec["platform"], next(iter(PLATFORMS.values())))
        self.log = self._load("log")
        self.lidar = self._load("lidar")
        self.srt = {}
        for c in rec["clips"]:
            if c.get("srt"):
                try:
                    self.srt[c["id"]] = parsed("srt", "dji_srt", self.path(c["srt"]))
                except (OSError, importers.ImportProblem) as e:
                    self.problems.append(str(e))
        self._clocks()
        self._heights()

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
        self.laser = lidar_heights(self.log, self.lidar, self.lidar_match["utc_minus_log_s"]) \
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
        return next(c for c in self.rec["clips"] if c["id"] == cid)

    def camera(self, clip: dict) -> geo.Camera:
        p = {**self.profile["camera"], **(self.rec.get("camera") or {})}
        return geo.Camera.from_lens(clip["media"]["width"], clip["media"]["height"], p["focal_mm"], p["sensor_width_mm"],
                                    p["used_width"], p.get("dist", ()))

    def pose(self, clip: dict, media_s: float) -> dict:
        """Everything known about one moment of a clip. `position` is False outside the flight log."""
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
        lat, lon = float(np.interp(q, L["t"], L["lat"])), float(np.interp(q, L["t"], L["lon"]))
        h = float(self.height_at(q))
        cam, rot = self.camera(clip), geo.rotation(heading, pitch, roll)
        n, e = geo.meters_per_degree(lat)
        saz, sel = geo.sun_position(out["utc"], lat, lon)
        fp = [geo.to_surface(cam.ray(x, y), rot, h) for x, y in
              ((0, 0), (cam.width, 0), (cam.width, cam.height), (0, cam.height))]
        out.update(position=True, lat=lat, lon=lon, height=h, heading=heading, pitch=pitch, roll=roll,
                   rot=rot.tolist(), cam={"w": cam.width, "h": cam.height, "f": cam.f, "cx": cam.cx, "cy": cam.cy, "dist": list(cam.dist)},
                   m_per_deg=[n, e], sun=[saz, sel],
                   footprint=[geo.offset(lat, lon, *p) for p in fp] if all(fp) else None,
                   cm_per_px=100 * h / cam.f if pitch < -80 else None)
        return out

    def locate(self, clip: dict, media_s: float, points: list, pose: dict | None = None) -> list:
        p = pose or self.pose(clip, media_s)
        if not p["position"]:
            return [None] * len(points)
        cam, rot, got = self.camera(clip), np.array(p["rot"]), []
        for x, y in points:
            en = geo.to_surface(cam.ray(x, y), rot, p["height"])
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
               "problems": list(dict.fromkeys(self.problems))}
        if self.laser:
            out["height"].update({k: self.laser[k] for k in ("median", "sd", "used", "readings", "rejected")})
        if self.log:
            out["log"] = {**self.log["meta"], "start": self.log["t"][0] + self.log_offset, "end": self.log["t"][-1] + self.log_offset,
                          "max_height": float(self.log["height"].max())}
        return out

    def series(self, hz: float = 5.0) -> dict | None:
        """The whole flight for the map and timeline, thinned to about `hz`."""
        if not self.log:
            return None
        L = self.log
        k = slice(None, None, max(1, int(round(L["meta"]["rate_hz"] / hz))))
        t = L["t"][k]
        corr, _ = self.heading_correction()

        def r(a, n):
            return [None if not math.isfinite(x) else round(float(x), n) for x in a]
        out = {"utc": r(t + self.log_offset, 2), "lat": r(L["lat"][k], 7), "lon": r(L["lon"][k], 7), "height": r(self.height_at(t), 2),
               "heading": r((L["heading"][k] + corr) % 360, 1), "pitch": r(L["pitch"][k], 1), "roll": r(L["roll"][k], 1), "speed": r(L["speed"][k], 2),
               "baro": r(L["height"][k] + self.launch_m, 2)}
        if self.laser:
            out["lidar"] = {"utc": r(self.laser["t"] + self.log_offset, 2),
                            "height": r(np.interp(self.laser["t"], L["t"], L["height"]) + self.laser["diff"], 2)}
        return out
