"""Movement and behavior worked out from follows: one row per step, and a summary per follow.

Nothing here is stored. Every number is worked out from what was marked (pixels, frames, states,
behaviors) and the flight as it stands, so a corrected clock, height or heading corrects every
speed and rate. Inputs and outputs are plain dicts and lists, so models can be added on top later.

Definitions
  step            a moment on the follow's UTC grid (every interval_s seconds from a whole multiple of
                  interval_s), marked on the frame nearest it or one the annotator chose
  state           above water, below water, or out of view; carried on from the step before
  position        the first body part marked of position_order (blowholes, rostrum tip, fluke notch, and last an
                  approximate position); position_part says which. An approximate position is never used for speed
  heading         along the heading line, toward the end drawn first (the head)
  swim speed      over the ground, of one body part: between the furthest steps within SPEED_WINDOW_S / 2
                  either side that marked the same part, at least SPEED_WINDOW_S / 2 apart
  turning rate    from headings one step apart
  behavior        at its own frame; it belongs to the step whose grid moment is nearest (within half a step)
  rates           per minute of follow, and per minute in view (steps above or below water)
  surfacing       a run of steps above water; a dive, a run below water. Incomplete when it touches the follow's
                  start or end or a step out of view, or a step wasn't marked
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import numpy as np

from . import vessel
from .annotations import PARTS, behavior_def

SPEED_WINDOW_S = 5.0
FRAME_SLACK_S = 0.05     # a moment marked on the frame just before a grid moment still reaches it
GPS_M = 1.5             # the drone's own position, one standard deviation
HEADING_SIGMA_DEG = 3.0  # the camera's heading after correction
TILT_SIGMA_DEG = 1.0
CLICK_PX = 3.0          # how far a click lands from where it was meant

# when a step's quality is flagged
OBLIQUE_DEG, EDGE, DRONE_FAST, DRONE_TURN, SHORT_LINE_M = 30.0, 0.8, 2.0, 10.0, 1.0
CAMERA_TILT = 10.0           # °/s of gimbal pitch
CAMERA_BEFORE_S, CAMERA_AFTER_S = 1.5, 0.2
OFF_TRACK_TIMES = 5.0        # a position this many times the follow's typical step-to-step scatter off its neighbors' midpoint is flagged,
OFF_TRACK_MIN_M = 1.0        # and at least this far off. (Neighboring steps share most of their errors, such as height and heading
                             # bias, so the scatter within the follow is the yardstick, not each position's own uncertainty.)
STATE_NAMES = {"above": "above water", "below": "below water", "out": "out of view"}


def grid(b: dict, start_utc: float) -> float:
    """The first moment of a follow's grid: the first whole multiple of its step at or after its start."""
    s = b["interval_s"]
    return math.ceil(round(start_utc / s, 6)) * s


def _utc(F, m):
    u0 = F.sync["clips"].get(m["clip"], {}).get("utc0")
    return None if u0 is None else u0 + m["media_s"]


def _drone(F, utc):
    """The drone's speed (m/s), and how fast the camera was turning and tilting (°/s, the most in the
    CAMERA_BEFORE_S before the moment and a little after: a sudden turn or tilt just before a frame spoils it)."""
    L = F.log
    if not L or utc is None:
        return None, None, None
    q = utc - F.log_offset
    t = L["t"]
    if not t[0] <= q <= t[-1]:
        return None, None, None
    k = (t >= q - CAMERA_BEFORE_S) & (t <= q + CAMERA_AFTER_S)
    turn = tilt = 0.0
    if k.sum() >= 3:
        tk = t[k]
        turn = float(np.degrees(np.abs(np.gradient(np.unwrap(np.radians(L["heading"][k])), tk))).max())
        tilt = float(np.abs(np.gradient(np.asarray(L["pitch"])[k], tk)).max())
    return float(np.interp(q, t, L["speed"])), turn, tilt


def position_sigma(F, pose: dict, en: tuple) -> float:
    """Roughly one standard deviation of a position on the water, in meters, from what's known of each error."""
    h = max(pose["height"], 1.0)
    r = math.hypot(*en)
    if not hasattr(F, "_hsig"):         # the camera height's uncertainty: lidar spread, or launch height and barometer drift
        if F.height_source == "lidar":
            F._hsig = math.hypot(max(F.laser["sd"], 0.3), 0.3)
        else:
            F._hsig = math.hypot(1.0 if F.launch_assumed else 0.3, 0.5)
    D = math.hypot(h, r)
    gsd = D / pose["cam"]["f"] * math.sqrt((1 + (D / h) ** 2) / 2)
    speed, turn, _ = _drone(F, pose["utc"])
    t_sig = F.sync["log"]["sigma_s"] if F.log else 0
    parts = [GPS_M, r * F._hsig / h, r * math.radians(HEADING_SIGMA_DEG), (h * h + r * r) / h * math.radians(TILT_SIGMA_DEG),
             CLICK_PX * gsd, (speed or 0) * t_sig, r * math.radians(turn or 0) * t_sig]
    return float(math.sqrt(sum(x * x for x in parts)))


def _heading_sigma(p, a, length):
    D = math.hypot(p["height"], math.hypot(a["east"], a["north"]))
    click = math.degrees(math.atan2(math.sqrt(2) * CLICK_PX * D / p["cam"]["f"], max(length, 1e-3)))
    return math.hypot(click, HEADING_SIGMA_DEG)


def follow_labels(store, animals) -> dict:
    """A short name for each follow: the animal's label and its number for that animal (A1, A2, B1…)."""
    n, out = {}, {}
    for b in sorted(store.follows, key=lambda x: x.get("created", 0)):
        n[b["animal"]] = n.get(b["animal"], 0) + 1
        out[b["id"]] = f"{animals.get(b['animal'], '?')}{n[b['animal']]}"
    return out


def follow_times(F, store, animals) -> list:
    """Each follow with its label, UTC start and end, and the first moment of its grid."""
    labels = follow_labels(store, animals)
    out = []
    for b in store.follows:
        start = _utc(F, b["start"]) if any(c["id"] == b["start"]["clip"] for c in F.rec["clips"]) else None
        e = b.get("end")
        out.append({**b, "label": labels.get(b["id"], ""), "start_utc": start, "end_utc": _utc(F, e) if e else None,
                    "grid0_utc": None if start is None else grid(b, start)})
    return out


def step_rows(F, store, template: dict, animals: dict) -> list[dict]:
    """Every step of every follow, worked out, in follow and step order. Gaps in the grid are left out."""
    order = template["follow"]["position_order"]
    out = []
    poses: dict = {}
    clips = {c["id"]: c for c in F.rec["clips"]}
    for b in follow_times(F, store, animals):
        if b["start"]["clip"] not in clips:
            continue
        g0 = b["grid0_utc"]
        for st in sorted((x for x in store.steps if x["follow"] == b["id"] and x["clip"] in clips), key=lambda x: x["k"]):
            c = clips[st["clip"]]
            key = (c["id"], st["frame"])
            if key not in poses:
                poses[key] = F.pose(c, st["media_s"])
            p = poses[key]
            pts, others = st.get("points") or {}, st.get("others") or {}
            pos = next((n for n in order if pts.get(n)), None)
            row = {"follow": b["id"], "follow_label": b["label"], "animal": animals.get(b["animal"], "?"), "animal_id": b["animal"],
                   "k": st["k"], "grid_utc": None if g0 is None else g0 + st["k"] * b["interval_s"], "utc": p["utc"], "clip": c["id"],
                   "clip_name": c["name"], "frame": st["frame"], "media_s": st["media_s"], "state": st["state"], "points_px": pts,
                   "others_px": others, "heading_px": st.get("heading"), "position_part": pos, "pos_px": pts.get(pos) if pos else None,
                   "note": st.get("note", ""), "source": st.get("source", "manual"), "annotator": st.get("annotator", ""),
                   "has_position": p["position"], "lat": None, "lon": None, "east": None, "north": None, "pos_sigma_m": None,
                   "heading": None, "heading_len_m": None, "heading_sigma_deg": None, "locs": {}, "other_locs": {}, "heading_locs": None,
                   "camera_height": p.get("height"), "camera_pitch": p.get("pitch")}
            row["off_nadir"] = None if p.get("pitch") is None else round(90 + p["pitch"], 1)
            ds, dt, dp = _drone(F, p["utc"])
            row["drone_speed"], row["drone_turn"], row["camera_tilt"] = (None if ds is None else round(ds, 2)), \
                (None if dt is None else round(dt, 1)), (None if dp is None else round(dp, 1))
            w, hh = c["media"]["width"], c["media"]["height"]
            row["center_dist"] = None if not row["pos_px"] else \
                round(math.hypot(row["pos_px"][0] - w / 2, row["pos_px"][1] - hh / 2) / math.hypot(w / 2, hh / 2), 3)
            if p["position"]:
                names, onames = list(pts), list(others)
                locs = F.locate(c, st["media_s"], [pts[n] for n in names] + [others[n] for n in onames] + (st.get("heading") or []), pose=p)
                at = dict(zip(names, locs[:len(names)]))
                oat = dict(zip(onames, locs[len(names):len(names) + len(onames)]))
                row["locs"] = {n: {"lat": q["lat"], "lon": q["lon"]} for n, q in at.items() if q}
                row["other_locs"] = {n: {"lat": q["lat"], "lon": q["lon"]} for n, q in oat.items() if q}
                if pos and at.get(pos):
                    q = at[pos]
                    row.update(lat=q["lat"], lon=q["lon"])
                    row["pos_sigma_m"] = round(position_sigma(F, p, (q["east"], q["north"])), 2)
                if st.get("heading"):
                    a, z = locs[-2], locs[-1]          # drawn from the head end: the animal faces toward the first end
                    row["heading_locs"] = [None if q is None else {"lat": q["lat"], "lon": q["lon"]} for q in (a, z)]
                    if a and z:
                        d = math.hypot(z["east"] - a["east"], z["north"] - a["north"])
                        row.update(heading=round(math.degrees(math.atan2(a["east"] - z["east"], a["north"] - z["north"])) % 360, 2),
                                   heading_len_m=round(d, 3), heading_sigma_deg=round(_heading_sigma(p, a, d), 1))
            out.append(row)
    _local(out)
    _off_track(out)
    _rates(out, {b["id"]: b for b in store.follows})
    _behaviors_into(out, behavior_rows(F, store, template, animals))
    for r in out:
        r["flags"] = flags(r)
        r.update(vessel.whale_measures(F.vessel.at(r["utc"]) if F.vessel else None, r["lat"], r["lon"], r["heading"]))
    return out


def _local(rows):
    """East and north in meters within each follow, from its first position, for every part marked."""
    origin = {}
    for r in rows:
        for n, q in sorted(r["locs"].items()):
            origin.setdefault(r["follow"], q)
    for r in rows:
        o = origin.get(r["follow"])
        r["en"] = {}
        if o is None:
            continue
        n_ = 111_132.95 - 559.82 * math.cos(2 * math.radians(o["lat"]))
        e_ = 111_412.84 * math.cos(math.radians(o["lat"]))
        for n, q in list(r["locs"].items()) + [("other:" + k, v) for k, v in r["other_locs"].items()]:
            r["en"][n] = ((q["lon"] - o["lon"]) * e_, (q["lat"] - o["lat"]) * n_)
        if r["position_part"] in r["en"]:
            r["east"], r["north"] = (round(v, 3) for v in r["en"][r["position_part"]])


def _off_track(rows):
    """How far each position is from halfway between the positions of the same part one step before and after."""
    at = {(r["follow"], r["k"]): r for r in rows}
    for r in rows:
        r["off_track_m"], r["off_track"] = None, False
        part = r["position_part"]
        a, b = at.get((r["follow"], r["k"] - 1)), at.get((r["follow"], r["k"] + 1))
        if not part or part == "approximate" or part not in r["en"] or not a or not b or part not in a["en"] or part not in b["en"]:
            continue
        (x, y), (ax, ay), (bx, by) = r["en"][part], a["en"][part], b["en"][part]
        r["off_track_m"] = round(math.hypot(x - (ax + bx) / 2, y - (ay + by) / 2), 2)
    by = {}
    for r in rows:
        if r["off_track_m"] is not None:
            by.setdefault(r["follow"], []).append(r["off_track_m"])
    for r in rows:
        d = r["off_track_m"]
        if d is None:
            continue
        lim = max(OFF_TRACK_MIN_M, OFF_TRACK_TIMES * float(np.median(by[r["follow"]])))
        # one step thrown off also moves its neighbors' midpoints: flag only the worst of the three
        nb = [at[(r["follow"], r["k"] + j)]["off_track_m"] for j in (-1, 1) if (r["follow"], r["k"] + j) in at]
        r["off_track"] = d > lim and all(x is None or d >= x for x in nb)


def _rates(rows, follows):
    """Swim speed over about SPEED_WINDOW_S, centered, from one body part (the step's position part) at both ends;
    turning rate from one step to the next."""
    by = {}
    for r in rows:
        by.setdefault(r["follow"], []).append(r)
    for bid, rs in by.items():
        step = follows[bid]["interval_s"]
        half = max(1, int(round(SPEED_WINDOW_S / step / 2)))
        at = {r["k"]: r for r in rs}
        for r in rs:
            r["speed_mps"] = r["turn_dps"] = r["speed_part"] = None
            part = r["position_part"]
            if part and part != "approximate" and r["utc"] is not None:
                ok = lambda x: x is not None and part in x["en"] and x["utc"] is not None
                a = next((at.get(r["k"] - j) for j in range(half, -1, -1) if ok(at.get(r["k"] - j))), None)
                b = next((at.get(r["k"] + j) for j in range(half, -1, -1) if ok(at.get(r["k"] + j))), None)
                if a and b and b["utc"] - a["utc"] >= max(step, SPEED_WINDOW_S / 2) - 1e-6:
                    (ax, ay), (bx, by_) = a["en"][part], b["en"][part]
                    r["speed_mps"] = round(math.hypot(bx - ax, by_ - ay) / (b["utc"] - a["utc"]), 3)
                    r["speed_part"] = part
            p = at.get(r["k"] - 1)
            if p and p["heading"] is not None and r["heading"] is not None and p["utc"] is not None and r["utc"] is not None and r["utc"] > p["utc"]:
                d = (r["heading"] - p["heading"] + 180) % 360 - 180
                r["turn_dps"] = round(d / (r["utc"] - p["utc"]), 2)


def flags(r: dict) -> list[str]:
    f = []
    if r["off_nadir"] is not None and r["off_nadir"] > OBLIQUE_DEG:
        f.append("oblique")
    if r["center_dist"] is not None and r["center_dist"] > EDGE:
        f.append("near edge")
    if r["drone_speed"] is not None and r["drone_speed"] > DRONE_FAST:
        f.append("drone moving")
    if r["drone_turn"] is not None and r["drone_turn"] > DRONE_TURN:
        f.append("camera turning")
    if r.get("camera_tilt") is not None and r["camera_tilt"] > CAMERA_TILT:
        f.append("camera tilting")
    if r.get("position_part") == "approximate":
        f.append("approximate position")
    if r.get("off_track"):
        f.append(f"off track by {r['off_track_m']:.1f} m")
    if r["heading_len_m"] is not None and r["heading_len_m"] < SHORT_LINE_M:
        f.append("short heading line")
    if not r["has_position"] and (r["points_px"] or r["others_px"] or r["heading_px"]):
        f.append("no camera position")
    return f


# ---------------------------------------------------------------- behaviors
def behavior_rows(F, store, template: dict, animals: dict) -> list[dict]:
    """Every behavior, with its UTC, its follow and the step it belongs to."""
    fl = {b["id"]: b for b in follow_times(F, store, animals)}
    clips = {c["id"]: c for c in F.rec["clips"]}
    out = []
    for x in store.behaviors:
        b = fl.get(x["follow"])
        if not b or x["clip"] not in clips:
            continue
        u = _utc(F, x)
        k = None if u is None or b["grid0_utc"] is None else int(round((u - b["grid0_utc"]) / b["interval_s"]))
        d = behavior_def(template, x["type"]) or {"name": x["type"], "color": "#888"}
        out.append({**x, "utc": u, "animal_id": b["animal"], "animal": animals.get(b["animal"], "?"), "follow_label": b["label"],
                    "step": k, "type_name": x.get("name") or d["name"] if x["type"] == "other" else d["name"],
                    "clip_name": clips[x["clip"]]["name"]})
    out.sort(key=lambda r: (r["utc"] is None, r["utc"] or 0))
    return out


def _behaviors_into(rows, behs):
    at = {(r["follow"], r["k"]): r for r in rows}
    for r in rows:
        r["behaviors"] = []
    for x in behs:
        r = at.get((x["follow"], x["step"]))
        if r is not None:
            r["behaviors"].append(x["type_name"])


# ---------------------------------------------------------------- per follow
def _stats(v):
    v = [x for x in v if x is not None]
    if not v:
        return {"n": 0, "median": None, "mean": None, "sd": None}
    a = np.array(v, float)
    return {"n": len(v), "median": round(float(np.median(a)), 3), "mean": round(float(a.mean()), 3),
            "sd": round(float(a.std(ddof=1)), 3) if len(v) > 1 else None}


def runs(b, rs, step) -> list[dict]:
    """Runs of steps in one state: surfacings (above water), dives (below), and out of view. A run is incomplete when
    the step just before or after it wasn't marked or was out of view (the follow's start and end included)."""
    rs = sorted(rs, key=lambda r: r["k"])
    at = {r["k"]: r for r in rs}
    out, cur = [], None
    for r in rs:
        if cur and cur["state"] == r["state"] and r["k"] == cur["k1"] + 1:
            cur["k1"], cur["end_utc"] = r["k"], r["utc"]
            cur["rows"].append(r)
            continue
        cur = {"follow": b["id"], "state": r["state"], "k0": r["k"], "k1": r["k"], "start_utc": r["utc"], "end_utc": r["utc"], "rows": [r]}
        out.append(cur)
    for x in out:
        x["steps"] = x["k1"] - x["k0"] + 1
        x["duration_s"] = round(x["steps"] * step, 2)
        before, after = at.get(x["k0"] - 1), at.get(x["k1"] + 1)
        x["incomplete"] = x["state"] != "out" and (before is None or after is None or before["state"] == "out" or after["state"] == "out")
        x["behaviors"] = {}
        for r in x.pop("rows"):
            for n in r["behaviors"]:
                x["behaviors"][n] = x["behaviors"].get(n, 0) + 1
    return out


def summaries(F, store, template: dict, rows: list, behs: list, animals: dict) -> list[dict]:
    """One summary per follow."""
    out = []
    names = {d["id"]: d["name"] for d in template["follow"]["behaviors"]}
    for b in follow_times(F, store, animals):
        s0, s1 = b["start_utc"], b["end_utc"]
        rs = [r for r in rows if r["follow"] == b["id"]]
        step = b["interval_s"]
        g0 = b["grid0_utc"]
        n_grid = None if s1 is None or g0 is None else max(0, int(math.floor((s1 - g0 + FRAME_SLACK_S) / step)) + 1)
        last = max([r["utc"] for r in rs if r["utc"] is not None], default=None)
        end = s1 if s1 is not None else (s0 if last is None else last + step)      # an open follow runs a step past its last
        dur = None if s0 is None or end is None else end - s0
        states = [r["state"] for r in rs]
        in_view = (states.count("above") + states.count("below")) * step
        mine = [x for x in behs if x["follow"] == b["id"]]

        def split(key, absval=False):
            g = {"all": [], "above": [], "below": []}
            for r in rs:
                v = r[key]
                if v is None:
                    continue
                v = abs(v) if absval else v
                g["all"].append(v)
                if r["state"] in g:
                    g[r["state"]].append(v)
            return {k: _stats(v) for k, v in g.items()}
        part0 = next((r["position_part"] for r in rs if r["position_part"] and r["position_part"] != "approximate"), None)
        pos = [r for r in rs if r["east"] is not None and r["position_part"] == part0]
        net = None
        if len(pos) >= 2 and pos[-1]["utc"] > pos[0]["utc"]:
            net = round(math.hypot(pos[-1]["east"] - pos[0]["east"], pos[-1]["north"] - pos[0]["north"]) / (pos[-1]["utc"] - pos[0]["utc"]), 3)
        counts = {}
        for x in mine:
            counts[x["type_name"]] = counts.get(x["type_name"], 0) + 1
        for k, n in names.items():
            if k != "other":
                counts.setdefault(n, 0)
        rr = runs(b, rs, step)
        out.append({
            "follow": b["id"], "label": b["label"], "animal": animals.get(b["animal"], "?"), "animal_id": b["animal"],
            "start_utc": s0, "end_utc": s1, "open": s1 is None, "duration_s": None if dur is None else round(dur, 2), "interval_s": step,
            "annotator": b.get("annotator", ""), "note": b.get("note", ""),
            "steps": {"grid": n_grid, "marked": len(rs), "above": states.count("above"), "below": states.count("below"),
                      "out": states.count("out"), "position": sum(1 for r in rs if r["pos_px"]),
                      "heading": sum(1 for r in rs if r["heading"] is not None), "flagged": sum(1 for r in rs if r["flags"]),
                      "parts": {p["id"]: sum(1 for r in rs if p["id"] in r["points_px"]) for p in PARTS if p["id"] != "other"},
                      "others": sum(len(r["others_px"]) for r in rs)},
            "time_above_s": round(states.count("above") * step, 2), "time_below_s": round(states.count("below") * step, 2),
            "time_out_s": round(states.count("out") * step, 2), "time_in_view_s": round(in_view, 2),
            "above_fraction": None if not in_view else round(states.count("above") * step / in_view, 3),
            "swim_speed_mps": split("speed_mps"), "net_speed_mps": net, "turning_rate_dps": split("turn_dps", absval=True),
            "behaviors": [{"name": n, "n": c, "per_min": None if not dur else round(c / (dur / 60), 3),
                           "per_min_in_view": None if not in_view else round(c / (in_view / 60), 3)} for n, c in counts.items()],
            "surfacings": [x for x in rr if x["state"] == "above"], "dives": [x for x in rr if x["state"] == "below"], "runs": rr,
            "vessel": _vessel_summary(rs),
        })
    return out


def _vessel_summary(rs: list) -> dict:
    """How close the vessel came to the whale during a follow, at the steps with both positions."""
    d = [(r["vessel_whale_m"], r["utc"]) for r in rs if r.get("vessel_whale_m") is not None]
    if not d:
        return {"closest_m": None, "closest_utc": None, "median_m": None, "n": 0}
    m = min(d)
    return {"closest_m": m[0], "closest_utc": m[1], "median_m": round(float(np.median([x for x, _ in d])), 1), "n": len(d)}


# ---------------------------------------------------------------- CSV
STEP_COLUMNS = ["follow_id", "follow", "animal", "step", "grid_utc", "utc", "clip", "frame", "media_s", "state", "position_part",
                "position_x", "position_y", "lat", "lon", "east_m", "north_m", "position_sigma_m",
                "rostrum_x", "rostrum_y", "blowholes_x", "blowholes_y", "fluke_notch_x", "fluke_notch_y", "approximate_x", "approximate_y", "other_points",
                "heading_x1", "heading_y1", "heading_x2", "heading_y2", "heading_true_deg", "heading_line_m", "heading_sigma_deg",
                "swim_speed_mps", "speed_part", "turning_rate_dps", "behaviors", "camera_height_m", "camera_pitch_deg", "off_nadir_deg",
                "center_dist", "drone_speed_mps", "camera_turn_dps", "camera_tilt_dps", "off_track_m",
                "vessel_lat", "vessel_lon", "vessel_sigma_m", "vessel_flags", *[m["id"] for m in vessel.WHALE_MEASURES],
                "flags", "source", "annotator", "note"]
STEP_POINT_COLUMNS = ["follow_id", "follow", "animal", "step", "utc", "state", "point", "name", "x_px", "y_px", "lat", "lon", "east_m", "north_m"]
FOLLOW_COLUMNS = ["follow_id", "follow", "animal", "start_utc", "end_utc", "duration_s", "step_s", "steps_on_grid", "steps_marked",
                  "steps_above", "steps_below", "steps_out", "time_above_s", "time_below_s", "time_out_s", "time_in_view_s", "above_fraction",
                  "positions", "headings", "steps_flagged", "swim_speed_median_mps", "swim_speed_mean_mps", "swim_speed_above_median_mps",
                  "swim_speed_below_median_mps", "net_speed_mps", "turning_rate_median_dps", "surfacings", "dives", "behaviors",
                  "vessel_closest_m", "vessel_closest_utc", "vessel_whale_median_m", "annotator", "note"]
BEHAVIOR_COLUMNS = ["behavior_id", "follow_id", "follow", "animal", "behavior", "type", "utc", "local_time", "step", "clip", "video_file",
                    "frame", "media_s", "annotator", "source", "note"]
RUN_COLUMNS = ["follow_id", "follow", "animal", "state", "first_step", "last_step", "steps", "start_utc", "end_utc", "duration_s",
               "incomplete", "behaviors"]
LOG_COLUMNS = ["utc", "local_time", "animal", "record", "type", "description", "follow", "clip", "video_file", "frame", "media_s",
               "lat", "lon", "annotator", "source", "note"]


def when(u, tz=0):
    if u is None:
        return ""
    d = datetime.fromtimestamp(round(u, 3), timezone.utc) + timedelta(hours=tz)
    return d.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + ("Z" if tz == 0 else "")


def _f(v, n):
    return "" if v is None else round(v, n)


def _xy(p):
    return (None, None) if not p else p


def step_csv(rows):
    for r in rows:
        (x, y) = _xy(r["pos_px"])
        P = r["points_px"]
        hd = r["heading_px"] or [[None, None], [None, None]]
        yield [r["follow"], r["follow_label"], r["animal"], r["k"] + 1, when(r["grid_utc"]), when(r["utc"]), r["clip_name"], r["frame"],
               round(r["media_s"], 4), r["state"], r["position_part"] or "", _f(x, 2), _f(y, 2), _f(r["lat"], 8), _f(r["lon"], 8),
               _f(r["east"], 3), _f(r["north"], 3), _f(r["pos_sigma_m"], 2),
               *[_f(_xy(P.get(n))[i], 2) for n in ("rostrum", "blowholes", "fluke_notch", "approximate") for i in (0, 1)],
               "; ".join(f"{n} ({q[0]:.1f}, {q[1]:.1f})" for n, q in r["others_px"].items()),
               _f(hd[0][0], 2), _f(hd[0][1], 2), _f(hd[1][0], 2), _f(hd[1][1], 2), _f(r["heading"], 2), _f(r["heading_len_m"], 3),
               _f(r["heading_sigma_deg"], 1), _f(r["speed_mps"], 3), r["speed_part"] or "", _f(r["turn_dps"], 2), "; ".join(r["behaviors"]),
               _f(r["camera_height"], 2), _f(r["camera_pitch"], 1), _f(r["off_nadir"], 1), _f(r["center_dist"], 3), _f(r["drone_speed"], 2),
               _f(r["drone_turn"], 1), _f(r.get("camera_tilt"), 1), _f(r.get("off_track_m"), 2),
               _f(r.get("vessel_lat"), 7), _f(r.get("vessel_lon"), 7), _f(r.get("vessel_sigma_m"), 1), "; ".join(r.get("vessel_flags") or []),
               *[_f(r.get(m["id"]), 3) for m in vessel.WHALE_MEASURES], "; ".join(r["flags"]), r["source"],
               r["annotator"], r["note"]]


def step_point_csv(F, store, rows):
    """Every point of every step, in pixels and on the water."""
    clips = {c["id"]: c for c in F.rec["clips"]}
    for r in rows:
        pts = [("part", n, q) for n, q in r["points_px"].items()] + [("other", n, q) for n, q in r["others_px"].items()] + \
              [("heading", f"end {i + 1}", q) for i, q in enumerate(r["heading_px"] or [])]
        if not pts:
            continue
        locs = F.locate(clips[r["clip"]], r["media_s"], [q for *_, q in pts]) if r["has_position"] else [None] * len(pts)
        for (kind, n, q), g in zip(pts, locs):
            yield [r["follow"], r["follow_label"], r["animal"], r["k"] + 1, when(r["utc"]), r["state"], kind, n, _f(q[0], 2), _f(q[1], 2),
                   _f(g and g["lat"], 8), _f(g and g["lon"], 8), _f(g and g["east"], 3), _f(g and g["north"], 3)]


def follow_csv(sums):
    for s in sums:
        st, sp, tr = s["steps"], s["swim_speed_mps"], s["turning_rate_dps"]
        yield [s["follow"], s["label"], s["animal"], when(s["start_utc"]), when(s["end_utc"]), _f(s["duration_s"], 2), s["interval_s"],
               st["grid"] if st["grid"] is not None else "", st["marked"], st["above"], st["below"], st["out"], s["time_above_s"],
               s["time_below_s"], s["time_out_s"], s["time_in_view_s"], _f(s["above_fraction"], 3), st["position"], st["heading"],
               st["flagged"], sp["all"]["median"], sp["all"]["mean"], sp["above"]["median"], sp["below"]["median"], s["net_speed_mps"],
               tr["all"]["median"], len(s["surfacings"]), len(s["dives"]),
               "; ".join(f"{x['name']} {x['n']} ({x['per_min'] if x['per_min'] is not None else '–'}/min)" for x in s["behaviors"]),
               _f(s["vessel"]["closest_m"], 1), when(s["vessel"]["closest_utc"]), _f(s["vessel"]["median_m"], 1), s["annotator"], s["note"]]


def behavior_csv(F, behs):
    paths = {c["id"]: c["path"] for c in F.rec["clips"]}
    for x in behs:
        yield [x["id"], x["follow"], x["follow_label"], x["animal"], x["type_name"], x["type"], when(x["utc"]),
               when(x["utc"], F.rec["tz_h"]).replace("T", " "), "" if x["step"] is None else x["step"] + 1, x["clip_name"],
               paths.get(x["clip"], ""), x["frame"], round(x["media_s"], 4), x["annotator"], x.get("source", "manual"), x.get("note", "")]


def run_csv(sums):
    for s in sums:
        for x in s["runs"]:
            yield [s["follow"], s["label"], s["animal"], x["state"], x["k0"] + 1, x["k1"] + 1, x["steps"], when(x["start_utc"]),
                   when(x["end_utc"]), x["duration_s"], x["incomplete"], "; ".join(f"{k} {n}" for k, n in x["behaviors"].items())]


def log_rows(F, rows: list, behs: list, meas: list, animals: dict, template: dict) -> list[list]:
    """Every record in one chronological list: steps, behaviors and measurements."""
    tz = F.rec["tz_h"]
    clips = {c["id"]: c for c in F.rec["clips"]}
    recs = []
    for r in rows:
        parts = [STATE_NAMES[r["state"]]]
        if r["points_px"] or r["others_px"]:
            parts.append(", ".join(list(r["points_px"]) + list(r["others_px"])))
        if r["heading"] is not None:
            parts.append(f"heading {r['heading']:.0f}°")
        if r["speed_mps"] is not None:
            parts.append(f"{r['speed_mps']:.2f} m/s")
        recs.append((r["utc"], [r["animal"], "step", r["state"], "; ".join(parts), r["follow_label"], r["clip"], r["frame"], r["media_s"],
                                r["lat"], r["lon"], r["annotator"], r["source"], r["note"]]))
    for x in behs:
        recs.append((x["utc"], [x["animal"], "behavior", x["type"], x["type_name"], x["follow_label"], x["clip"], x["frame"], x["media_s"],
                                None, None, x["annotator"], x.get("source", "manual"), x.get("note", "")]))
    for m in meas:
        what = m.get("object") or m.get("name") or m["type"].replace("_", " ")
        desc = f"{what}: {m['length_m']:.3f} m" if m.get("length_m") is not None else what
        c = m.get("condition") or {}
        if c.get("bai") is not None:
            desc += f", BAI {c['bai']:.1f}"
        recs.append((m["utc"], [animals.get(m.get("animal"), "") if m.get("animal") else "", "measurement", m["type"], desc, "", m["clip"],
                                m["frame"], m["media_s"], None, None, m["annotator"], m.get("source", "manual"), m.get("note", "")]))
    recs.sort(key=lambda r: (r[0] is None, r[0] or 0))
    out = []
    for u, v in recs:
        c = clips.get(v[5], {})
        out.append([when(u), when(u, tz).replace("T", " ") if u is not None else "", *v[:5], c.get("name", ""), c.get("path", ""), v[6],
                    _f(v[7], 4), _f(v[8], 8), _f(v[9], 8), v[10], v[11], v[12]])
    return out
