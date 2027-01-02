"""Measurements worked out: lengths, widths, landmarks and body condition.

Nothing here is stored; everything comes from the pixels marked and the flight as it stands.

Body condition follows CollatriX (Bierlich et al. 2021, github.com/MMI-CODEX/CollatriX):
  body volume, circular   the body as a stack of circular frustums between neighboring widths:
                          each pi * h / 3 * (r1^2 + r1 r2 + r2^2), h the width spacing along the length, r half the width
  body volume, elliptical the same with elliptical cross sections, height = width x a height:width ratio at that point
                          (Christiansen et al. 2019); the ratios are entered in Settings
  surface area (SA)       the body's outline seen from above, between two percents of its length: a parabola fitted to the
                          widths and integrated (parabola), or the sum of trapezoids between neighboring widths (trapezoid)
  body area index (BAI)   SA / (the length of that stretch)^2 x 100 (Burnett et al. 2019)
A width that was skipped is filled in from its neighbors for volume and trapezoids (and said so); the parabola fits only
the widths that were measured. Both ends of the body (0 and 100%) count as zero width when a range reaches them.
"""
from __future__ import annotations

import math

import numpy as np

from .annotations import FULL_LENGTH, GRADES, LANDMARKS, calibration_def, midline_for, view_of

CURVE_SAMPLES = 120


# ---------------------------------------------------------------- the midline, in pixels
def spline(pts: list, per: int = 0) -> list:
    """A smooth curve through every point (centripetal Catmull-Rom, which doesn't loop or overshoot), as a dense polyline.
    The same as util.spline in the page. `per`: points between each pair; by default about CURVE_SAMPLES in all."""
    P = [np.array(p, float) for p in pts]
    if len(P) < 3:
        return [list(map(float, p)) for p in P]
    per = per or max(4, CURVE_SAMPLES // (len(P) - 1))
    ext = [2 * P[0] - P[1], *P, 2 * P[-1] - P[-2]]
    out = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        t0 = 0.0
        t1 = t0 + max(np.linalg.norm(p1 - p0), 1e-9) ** 0.5
        t2 = t1 + max(np.linalg.norm(p2 - p1), 1e-9) ** 0.5
        t3 = t2 + max(np.linalg.norm(p3 - p2), 1e-9) ** 0.5
        for j in range(per):
            t = t1 + (t2 - t1) * j / per
            a1 = (t1 - t) / (t1 - t0) * p0 + (t - t0) / (t1 - t0) * p1
            a2 = (t2 - t) / (t2 - t1) * p1 + (t - t1) / (t2 - t1) * p2
            a3 = (t3 - t) / (t3 - t2) * p2 + (t - t2) / (t3 - t2) * p3
            b1 = (t2 - t) / (t2 - t0) * a1 + (t - t0) / (t2 - t0) * a2
            b2 = (t3 - t) / (t3 - t1) * a2 + (t - t1) / (t3 - t1) * a3
            out.append(((t2 - t) / (t2 - t1) * b1 + (t - t1) / (t2 - t1) * b2).round(3).tolist())
    out.append(P[-1].round(3).tolist())
    return out


def midline(m: dict) -> list:
    """The midline as a polyline of pixels: a body condition measurement's smooth curve through its points, or the points."""
    return spline(m["pts"]) if m["type"] == "body_condition" and len(m["pts"]) >= 3 else [list(map(float, p)) for p in m["pts"]]


def along(pts: list, f: float):
    """The point a share f of the way along a polyline, and the unit normal there (to the left of the direction of travel)."""
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    want = f * sum(seg)
    for i, ((a, b), s) in enumerate(zip(zip(pts, pts[1:]), seg)):
        if want <= s or i == len(seg) - 1:
            t = 0 if s == 0 else min(1.0, want / s)
            dx, dy = (b[0] - a[0]) / (s or 1), (b[1] - a[1]) / (s or 1)
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), (dy, -dx)
        want -= s
    return tuple(pts[-1]), (0.0, 0.0)


def project(pts: list, p) -> float:
    """How far along a polyline (a share of its length) the point nearest p is."""
    seg = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    total, best, run = sum(seg) or 1, (math.inf, 0.0), 0.0
    for (a, b), s in zip(zip(pts, pts[1:]), seg):
        t = 0.0 if s == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / (s * s)))
        q = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        d = math.hypot(p[0] - q[0], p[1] - q[1])
        if d < best[0]:
            best = (d, (run + t * s) / total)
        run += s
    return best[1]


def width_ends(line: list, st: dict):
    """A width's center on the midline, and its left and right edge points (None where not placed)."""
    c, n = along(line, st["f"])
    L = None if st.get("l") is None else (c[0] + n[0] * st["l"], c[1] + n[1] * st["l"])
    R = None if st.get("r") is None else (c[0] - n[0] * st["r"], c[1] - n[1] * st["r"])
    return c, L, R


def _d(a, b):
    return None if not (a and b) else math.hypot(b["east"] - a["east"], b["north"] - a["north"])


def _bearing(a, b):
    return math.degrees(math.atan2(b["east"] - a["east"], b["north"] - a["north"])) % 360


def _r(v, n=3):
    return None if v is None else round(float(v), n)


# ---------------------------------------------------------------- one measurement
def compute(F, m: dict, template: dict, poses: dict) -> dict:
    """A measurement with its UTC, camera, every point placed on the water, lengths, widths, landmarks and body condition."""
    clip = F.clip(m["clip"])
    key = (clip["id"], m["frame"])
    if key not in poses:
        poses[key] = F.pose(clip, m["media_s"])
    p = poses[key]
    sync = F.sync["clips"][clip["id"]]
    out = {**m, "utc": p["utc"], "utc_sigma": sync["sigma_s"], "has_position": p["position"], "camera": camera_info(F, clip, p),
           "length_m": None, "points": []}
    line = midline(m) if m["type"] == "body_condition" else [list(map(float, q)) for q in m["pts"]]
    out["line_px"] = line if m["type"] == "body_condition" else None
    # every pixel to put on the water, each with its role
    want = [("pt", i, q) for i, q in enumerate(m["pts"])]
    if out["line_px"]:
        want += [("curve", i, q) for i, q in enumerate(line)]
    for lm in LANDMARKS:
        if (m.get("landmarks") or {}).get(lm["id"]):
            want.append(("landmark", lm["id"], m["landmarks"][lm["id"]]))
    want += [("background", i, q) for i, q in enumerate(m.get("background") or [])]
    W = (m.get("widths") or {}).get("stations") or [] if len(line) >= 2 else []      # no widths until there is a midline
    for k, st in enumerate(W):
        c, L, R = width_ends(line, st)
        want.append(("w_center", k, c))
        if L and not st["skipped"]:
            want.append(("w_left", k, L))
        if R and not st["skipped"]:
            want.append(("w_right", k, R))
    up = (calibration_def(template, m["type"]) or {}).get("above_water_m") or 0.0 if m["kind"] == "calibration" else 0.0
    locs = F.locate(clip, m["media_s"], [q for _, _, q in want], pose=p, above_m=up) if p["position"] else [None] * len(want)
    at = {(r, i): q for (r, i, _), q in zip(want, locs)}
    out["points"] = [{"role": r, "index": i, "x_px": round(q[0], 2), "y_px": round(q[1], 2),
                      **({"lat": round(g["lat"], 8), "lon": round(g["lon"], 8), "east_m": round(g["east"], 3), "north_m": round(g["north"], 3)}
                         if g else {"lat": None, "lon": None, "east_m": None, "north_m": None})}
                     for (r, i, q), g in zip(want, locs)]
    path = [at.get(("curve", i)) for i in range(len(line))] if out["line_px"] else [at.get(("pt", i)) for i in range(len(m["pts"]))]
    if path and all(path):
        out["length_m"] = round(sum(_d(a, b) for a, b in zip(path, path[1:])), 3)
        out["straight_m"] = round(_d(path[0], path[-1]), 3)
        if m["type"] == "body_condition":
            out["bearing"] = round(_bearing(path[1] if len(path) > 1 else path[-1], path[0]), 2)     # toward the rostrum, the first point
    if m["kind"] == "calibration":
        d = calibration_def(template, m["type"]) or {}
        out["object"] = d.get("name", m["type"])
        out["known_m"] = d.get("known_m")
        out["above_water_m"] = up
        if out["length_m"] is not None and d.get("known_m"):
            out["error_pct"] = round(100 * (out["length_m"] / d["known_m"] - 1), 2)
    if m["type"] == "body_condition":
        _body(out, m, template, line, at, W)
    return out


def span(m: dict):
    """The landmarks a body condition measurement's length runs between: the first and last of those its midline runs through
    that are placed (None, None without two)."""
    got = [i for i in midline_for(m) if (m.get("landmarks") or {}).get(i)]
    return (got[0], got[-1]) if len(got) >= 2 and len(m.get("pts") or []) >= 2 else (None, None)


def _body(out, m, template, line, at, W):
    L = out["length_m"]
    # what was measured: from above, widths along body length; from the side, heights; and between which landmarks
    out["view"] = view_of(m.get("orientation"))
    out["cross"] = "width" if out["view"] == "top" else "height"
    out["midline_through"] = midline_for(m)
    out["length_from"], out["length_to"] = span(m)
    out["full_length"] = (out["length_from"], out["length_to"]) == FULL_LENGTH
    widths = []
    for k, st in enumerate(W):
        c, lo, ro = at.get(("w_center", k)), at.get(("w_left", k)), at.get(("w_right", k))
        w = None if st["skipped"] else _d(lo, ro)
        left, right = (None, None) if st["skipped"] else (_d(c, lo), _d(c, ro))
        px = None if st["skipped"] or st["l"] is None or st["r"] is None else st["l"] + st["r"]
        widths.append({"f": st["f"], "pct": round(st["f"] * 100, 3), "width_m": _r(w), "left_m": _r(left), "right_m": _r(right),
                       "width_px": _r(px, 2), "left_px": st["l"], "right_px": st["r"], "skipped": st["skipped"], "mirrored": st.get("mirrored"),
                       "pct_of_length": None if w is None or not L else round(100 * w / L, 3)})
    out["widths_m"] = widths
    # landmarks: where each is, and what follows from them
    lm = {k: at.get(("landmark", k)) for k in (m.get("landmarks") or {})}
    lm_px = m.get("landmarks") or {}
    rost = lm.get("rostrum") or at.get(("pt", 0))
    eyes = None
    if lm.get("eye_l") and lm.get("eye_r"):
        eyes = {"east": (lm["eye_l"]["east"] + lm["eye_r"]["east"]) / 2, "north": (lm["eye_l"]["north"] + lm["eye_r"]["north"]) / 2}
    derived = {"rostrum_to_blowholes_m": _r(_d(rost, lm.get("blowholes"))), "eye_width_m": _r(_d(lm.get("eye_l"), lm.get("eye_r"))),
               "rostrum_to_eyes_m": _r(_d(rost, eyes)), "fluke_span_m": _r(_d(lm.get("fluke_l"), lm.get("fluke_r"))),
               "insertion_pct": None, "insertion_m": None, "blowholes_pct": None}
    for k in ("insertion", "blowholes"):          # as a share of the midline's own length (see length_from, length_to)
        if lm_px.get(k) and len(line) >= 2:
            f = project(line, lm_px[k])
            derived[f"{k}_pct"] = round(100 * f, 2)
            if k == "insertion" and L:
                derived["insertion_m"] = round(f * L, 3)
    out["landmarks_m"] = derived
    # grades
    g = m.get("grades") or {}
    out["grade"] = max(g.values()) if g else None
    out["graded"] = len([d for d in GRADES if d["id"] in g])
    out["grades_complete"] = out["graded"] == len(GRADES)
    out["grade_for"] = grade_for(m, template)
    # volume, surface area and BAI need widths along body length: a view from above, rostrum tip to fluke notch
    out["body_condition"] = out["view"] == "top" and out["full_length"]
    out["condition"] = condition(L, widths, template["measure"]) if L and out["body_condition"] else None
    # complete: a midline with a length, and every quality grade given. Only complete ones count in the averages (Metrics), and only
    # those from above from rostrum tip to fluke notch in body length and body condition; others are averaged on their own.
    out["complete"] = bool(L) and out["grades_complete"]


def grade_for(m: dict, template: dict) -> dict:
    """The worst grade that bears on each kind of measure (length; widths and body condition; landmark distances).
    None where none of them was graded."""
    g = m.get("grades") or {}
    use = template["measure"].get("grade_use") or {}
    return {k: max((g[a] for a in v if a in g), default=None) for k, v in use.items()}


def usable(m: dict, group: str, worst) -> bool:
    """Whether a measure counts in averages: no grade bearing on it is `worst` or poorer. Not graded counts."""
    if not worst or m.get("type") != "body_condition":
        return True
    g = (m.get("grade_for") or {}).get(group)
    return g is None or g < worst


def condition(L: float, widths: list, S: dict) -> dict:
    """Body volume, surface area and body area index, by every method that can be worked out. S: the measure settings."""
    pct = np.array([w["pct"] for w in widths], float)
    val = np.array([np.nan if w["width_m"] is None else w["width_m"] for w in widths], float)
    out = {"volume_method": S["volume_method"], "volume_range": S["volume_range"], "bai_method": S["bai_method"], "bai_range": S["bai_range"]}
    vol = {"circle": _volume(L, pct, val, S["volume_range"], None), "ellipse": _volume(L, pct, val, S["volume_range"], S.get("hw_ratios"))}
    bai = {"parabola": _bai_parabola(L, pct, val, S["bai_range"]), "trapezoid": _bai_trapezoid(L, pct, val, S["bai_range"])}
    out["volume_circle_m3"], out["volume_circle_note"] = vol["circle"]
    out["volume_ellipse_m3"], out["volume_ellipse_note"] = vol["ellipse"]
    (out["sa_parabola_m2"], out["bai_parabola"]), out["bai_parabola_note"] = bai["parabola"]
    (out["sa_trapezoid_m2"], out["bai_trapezoid"]), out["bai_trapezoid_note"] = bai["trapezoid"]
    # body volume also needs enough of the body measured (by default three widths from 20 to 70%)
    need, (lo, hi) = S.get("volume_min_widths", 0), S.get("volume_min_range", [20, 70])
    have = int(np.sum((pct >= lo - 1e-6) & (pct <= hi + 1e-6) & ~np.isnan(val)))
    if have < need:
        why = f"needs at least {need} widths from {lo:g}% to {hi:g}% ({have} measured)"
        vol = {k: (None, why) for k in vol}
        out["volume_circle_m3"], out["volume_circle_note"] = vol["circle"]
        out["volume_ellipse_m3"], out["volume_ellipse_note"] = vol["ellipse"]
    out["volume_m3"], out["volume_note"] = vol[S["volume_method"]]
    (out["sa_m2"], out["bai"]), out["bai_note"] = bai[S["bai_method"]]
    return out


def _filled(pct, val, lo, hi):
    """The widths from lo to hi percent (ends of the body count as zero), skipped ones filled in from their neighbors.
    Returns (pcts, widths, how many filled) or a reason they can't be had."""
    p, v = list(pct), list(val)
    if lo <= 0:
        p, v = [0.0] + p, [0.0] + v
    if hi >= 100:
        p, v = p + [100.0], v + [0.0]
    P, V = np.array(p), np.array(v)
    keep = (P >= lo - 1e-6) & (P <= hi + 1e-6)
    P, V = P[keep], V[keep]
    if len(P) < 2 or abs(P[0] - lo) > 1e-6 or abs(P[-1] - hi) > 1e-6:
        return f"no widths at {lo:g}% and {hi:g}% of the length (the spacing doesn't reach them)"
    bad = np.isnan(V)
    if bad[0] or bad[-1]:
        return f"the width at {P[0] if bad[0] else P[-1]:g}% wasn't measured"
    n = int(bad.sum())
    if n:
        V = V.copy()
        V[bad] = np.interp(P[bad], P[~bad], V[~bad])
    return P, V, n


def _volume(L, pct, val, rng, ratios):
    if ratios is not None and len(ratios) < 2:
        return None, "needs height:width ratios (Settings › Annotations)"
    got = _filled(pct, val, *rng)
    if isinstance(got, str):
        return None, got
    P, Wd, n = got
    if ratios is None:
        H = Wd
    else:
        rk = np.array(sorted(float(k) for k in ratios))
        rv = np.array([ratios[k] for k in sorted(ratios, key=float)])
        H = Wd * np.interp(P, rk, rv)
    v = 0.0
    for i in range(len(P) - 1):
        h = L * (P[i + 1] - P[i]) / 100
        w0, w1, h0, h1 = Wd[i], Wd[i + 1], H[i], H[i + 1]
        # the area of an ellipse with linearly changing axes, integrated (exact); for a circle this is the frustum
        v += math.pi / 4 * h * (w0 * h0 + (w0 * (h1 - h0) + h0 * (w1 - w0)) / 2 + (w1 - w0) * (h1 - h0) / 3)
    return round(v, 4), (f"{n} skipped width{'s' if n > 1 else ''} filled in from neighbors" if n else "")


def _bai_trapezoid(L, pct, val, rng):
    got = _filled(pct, val, *rng)
    if isinstance(got, str):
        return (None, None), got
    P, Wd, n = got
    sa = float(sum((Wd[i] + Wd[i + 1]) / 2 * L * (P[i + 1] - P[i]) / 100 for i in range(len(P) - 1)))
    return (round(sa, 4), round(100 * sa / (L * (rng[1] - rng[0]) / 100) ** 2, 3)), \
        (f"{n} skipped width{'s' if n > 1 else ''} filled in from neighbors" if n else "")


def _bai_parabola(L, pct, val, rng):
    lo, hi = rng
    keep = (pct >= lo - 1e-6) & (pct <= hi + 1e-6) & ~np.isnan(val)
    if keep.sum() < 3:
        return (None, None), f"needs at least three widths from {lo:g}% to {hi:g}%"
    x, y = L * pct[keep] / 100, val[keep]
    c = np.polyfit(x, y, 2)
    a, b = L * lo / 100, L * hi / 100
    F = np.polyint(c)
    sa = float(np.polyval(F, b) - np.polyval(F, a))
    return (round(sa, 4), round(100 * sa / (b - a) ** 2, 3)), ""


# ---------------------------------------------------------------- the camera, for exports
def camera_info(F, clip, p) -> dict:
    """What another program needs to measure the same frame: the camera's height, lens and pointing."""
    cam = F.camera(clip, p.get("media_s"))
    prof = F.lens(clip)
    zoom = F.zoom(clip, p["media_s"]) if p.get("media_s") is not None else 1.0
    sensor_w = prof["sensor_width_mm"] * prof.get("used_width", 1.0)
    out = {"platform": F.profile.get("name", F.rec.get("platform")), "image_width_px": cam.width, "image_height_px": cam.height,
           "focal_length_mm": round(prof["focal_mm"] * zoom, 4), "zoom": round(zoom, 3), "sensor_width_mm": round(sensor_w, 4), "pixel_size_mm": round(sensor_w / cam.width, 7),
           "focal_length_px": round(cam.f, 2), "lens_distortion": list(cam.dist), "height_source": F.height_source}
    if p.get("position"):
        out.update(lat=round(p["lat"], 8), lon=round(p["lon"], 8), altitude_m=round(p["height"], 3), heading_deg=round(p["heading"], 2),
                   pitch_deg=round(p["pitch"], 2), roll_deg=round(p["roll"], 2), cm_per_px=_r(p.get("cm_per_px"), 4),
                   off_nadir_deg=round(90 + p["pitch"], 2))
    return out


def compute_all(F, store, template: dict) -> list:
    poses: dict = {}
    clips = {c["id"] for c in F.all_clips()}
    got = [compute(F, m, template, poses) for m in store.measurements if m["clip"] in clips]
    got.sort(key=lambda x: (x["utc"] is None, x["utc"] or 0, x["created"]))
    return got


def summary(items: list, template: dict, animals: dict) -> dict:
    """Measurements averaged: per animal and kind, and per calibration object. For body condition, each measure leaves out
    the measurements with a poor grade that bears on it: a poorly seen outline leaves out widths and volume, not length."""
    S = template["measure"]
    worst = S.get("exclude_grade")

    def st(v):
        v = [x for x in v if x is not None]
        if not v:
            return {"n": 0, "mean": None, "sd": None, "cv": None, "median": None}
        a = np.array(v, float)
        sd = float(a.std(ddof=1)) if len(v) > 1 else None
        return {"n": len(v), "mean": round(float(a.mean()), 4), "sd": None if sd is None else round(sd, 4),
                "cv": None if sd is None or not a.mean() else round(sd / float(a.mean()), 4), "median": round(float(np.median(a)), 4)}
    groups, cal = {}, {}
    for x in items:
        if x["kind"] == "calibration":
            cal.setdefault(x["type"], []).append(x)
        elif x["type"] == "body_condition":       # kept apart by view and by what the length runs between
            groups.setdefault((x.get("animal"), x["type"], x.get("name") or "", x.get("view") or "top", x.get("length_from") or "",
                               x.get("length_to") or ""), []).append(x)
        else:
            groups.setdefault((x.get("animal"), x["type"], x.get("name") or "", "", "", ""), []).append(x)
    out = {"animals": [], "calibration": [], "exclude_grade": worst}
    for (aid, typ, name, view, frm, to), xs in sorted(groups.items(), key=lambda kv: (animals.get(kv[0][0], ""), kv[0][1], kv[0][2],
                                                                                      kv[0][3] != "top", (kv[0][4], kv[0][5]) != FULL_LENGTH, kv[0][4:])):
        done = [x for x in xs if typ != "body_condition" or x.get("complete")]      # body condition: only once complete
        used = [x for x in done if usable(x, "length", worst)]
        body = [x for x in done if usable(x, "body", worst)]
        marks = [x for x in done if usable(x, "landmarks", worst)]
        g = {"animal": animals.get(aid, "?"), "animal_id": aid, "type": typ, "name": name, "n": len(xs), "n_used": len(used),
             "n_used_body": len(body), "n_used_landmarks": len(marks),
             "ungraded": sum(1 for x in xs if typ == "body_condition" and not x.get("grades_complete")),
             "incomplete": len(xs) - len(done),
             "length_m": st([x["length_m"] for x in used])}
        if typ == "body_condition":
            bc = view == "top" and (frm, to) == FULL_LENGTH
            g.update({"view": view, "cross": "width" if view == "top" else "height", "length_from": frm or None, "length_to": to or None,
                      "body_condition": bc})
            by = {}
            for x in body:
                for w in x.get("widths_m") or []:
                    by.setdefault(w["pct"], []).append(w)
            g["widths"] = [{"pct": k, "width_m": st([w["width_m"] for w in by[k]]), "pct_of_length": st([w["pct_of_length"] for w in by[k]])}
                           for k in sorted(by)]
            for k in ("volume_m3", "sa_m2", "bai"):
                g[k] = st([(x.get("condition") or {}).get(k) for x in body] if bc else [])
            for k in ("rostrum_to_blowholes_m", "eye_width_m", "rostrum_to_eyes_m", "fluke_span_m", "insertion_pct"):
                g[k] = st([(x.get("landmarks_m") or {}).get(k) for x in marks])
        out["animals"].append(g)
    for cid, xs in cal.items():
        d = calibration_def(template, cid) or {"name": cid, "known_m": None}
        out["calibration"].append({"type": cid, "name": d["name"], "known_m": d["known_m"], "length_m": st([x["length_m"] for x in xs]),
                                   "error_pct": st([x.get("error_pct") for x in xs])})
    return out
