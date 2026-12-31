"""Annotate › Markup: points, paths and polygons on a frame, whole frames and clips (a stretch of time), each numbered in
its flight (M1, M2…) with a category and notes, worked out for showing and exporting: when (UTC), where each point is on
the water, and a path's length or a polygon's area and perimeter. These are never part of Metrics. A markup also keeps a
record of each time its frame or clip was saved as a file.

The points are pixels of the original frame, put on the water through the camera's height, lens and pointing, as
measurements are. That is only as good as those: a markup says when there is no camera position, when the camera looks
far from straight down, or when a point is near the edge of the picture (where lens distortion is greatest).
"""
from __future__ import annotations

import math

OFF_NADIR_WARN = 20          # degrees from straight down
EDGE = 0.08                  # a point within this share of the picture's width or height of its edge


def _r(v, n=3):
    return None if v is None else round(float(v), n)


def _area(ring: list) -> float:
    """A polygon's area by the shoelace formula, in the units of its east/north coordinates (m²)."""
    s = 0.0
    for a, b in zip(ring, ring[1:] + ring[:1]):
        s += a["east"] * b["north"] - b["east"] * a["north"]
    return abs(s) / 2


def _d(a, b):
    return math.hypot(b["east"] - a["east"], b["north"] - a["north"])


def short(name: str) -> str:
    """A flight's short name, for markup labels across a project: the last word of its name (1B of 2026-08-14-NEA-DR 1B)."""
    return (name or "").split()[-1] if (name or "").split() else ""


def label(m: dict) -> str:
    return f"M{m['n']}" if m.get("n") else "M?"


def category_name(m: dict, cats: dict) -> str:
    """The category's name, or the name typed for Other."""
    if m["category"] == "other" and m.get("other"):
        return m["other"]
    return cats.get(m["category"], m["category"])


def compute(F, m: dict, poses: dict) -> dict:
    clip = F.clip(m["clip"])
    key = (clip["id"], m["frame"])
    if key not in poses:
        poses[key] = F.pose(clip, m["media_s"])
    p = poses[key]
    out = {**m, "label": label(m), "saves": m.get("saves") or [], "views": [], "sensor": clip.get("sensor") or "wide", "utc": p["utc"], "has_position": bool(p.get("position")), "end_utc": None, "points": [],
           "length_m": None, "straight_m": None, "area_m2": None, "perimeter_m": None, "warnings": []}
    if m.get("end"):
        ec = F.clip(m["end"]["clip"])
        out["end_utc"] = F.pose(ec, m["end"]["media_s"])["utc"] if ec else None
    pts = m.get("pts") or []
    if not pts:
        return out
    # the same shape on the other video filmed with it (thermal, or RGB), translated through the two cameras: for showing
    other = F.sibling(clip)
    if other:
        moved = F.cross(clip, pts, other, m["media_s"])
        W2, H2 = other["media"]["width"], other["media"]["height"]
        if all(moved):
            inside = any(0 <= q[0] <= W2 and 0 <= q[1] <= H2 for q in moved)
            out["views"] = [{"clip": other["id"], "media_s": m["media_s"], "pts": moved, "inside": inside,
                             "sensor": other.get("sensor") or "wide"}]
    W, H = clip["media"]["width"], clip["media"]["height"]
    locs = F.locate(clip, m["media_s"], pts, pose=p) if p.get("position") else [None] * len(pts)
    out["points"] = [{"x_px": q[0], "y_px": q[1], **({"lat": round(g["lat"], 8), "lon": round(g["lon"], 8)} if g else {"lat": None, "lon": None})}
                     for q, g in zip(pts, locs)]
    if not p.get("position"):
        out["warnings"].append("no camera position at this moment, so no lengths or areas")
    else:
        off = 90 + p["pitch"]
        if abs(off) > OFF_NADIR_WARN:
            out["warnings"].append(f"the camera looks {abs(off):.0f}° from straight down, so lengths and areas are less certain")
    if p.get("position") and not all(locs):
        out["warnings"].append("a point isn't on the water (above the horizon), so no length or area")
    if any(min(q[0], W - q[0]) < EDGE * W or min(q[1], H - q[1]) < EDGE * H for q in pts):
        out["warnings"].append("a point is near the edge of the picture, where the lens bends it most")
    if all(locs):
        if m["shape"] == "path":
            out["length_m"] = _r(sum(_d(a, b) for a, b in zip(locs, locs[1:])))
            out["straight_m"] = _r(_d(locs[0], locs[-1]))
        elif m["shape"] == "polygon":
            out["area_m2"] = _r(_area(locs))
            out["perimeter_m"] = _r(sum(_d(a, b) for a, b in zip(locs, locs[1:] + locs[:1])))
    # the same in pixels, which don't depend on the camera's position
    if m["shape"] == "path":
        out["length_px"] = _r(sum(math.dist(a, b) for a, b in zip(pts, pts[1:])), 1)
    elif m["shape"] == "polygon":
        ring = [{"east": q[0], "north": q[1]} for q in pts]
        out["area_px"] = _r(_area(ring), 0)
    return out


def compute_all(F, store) -> list:
    poses: dict = {}
    clips = {c["id"] for c in F.all_clips()}
    got = [compute(F, m, poses) for m in store.markups if m["clip"] in clips]
    got.sort(key=lambda x: (x["utc"] is None, x["utc"] or 0, x["created"]))
    return got


COLUMNS = ["flight", "markup", "category", "tool", "notes", "utc", "local_time", "end_utc", "duration_s", "clip", "video_file", "frame", "media_s",
           "animal", "egno", "status", "resolved_by", "length_m", "straight_m", "area_m2", "perimeter_m", "length_px", "area_px",
           "n_points", "points_px", "points_latlon", "warnings", "saved_files", "annotator"]


def rows(F, items: list, template: dict, animals: dict, local) -> list:
    """markup.csv: a row per markup. points_px and points_latlon are x y (or lat lon) pairs, separated by semicolons;
    saved_files, every file its frame or clip was saved as."""
    cats = {c["id"]: c["name"] for c in template["markup"]["categories"]}
    out = []
    for m in items:
        c = F.clip(m["clip"])
        a = animals.get(m.get("animal")) or {}
        dur = _r(m["end_utc"] - m["utc"], 3) if m["end_utc"] is not None and m["utc"] is not None else None
        out.append([F.rec["name"], label(m), category_name(m, cats), m["shape"], m["text"], _r(m["utc"], 3), local(m["utc"]),
                    _r(m["end_utc"], 3), dur, c["name"] if c else m["clip"], c["path"] if c else "", m["frame"], m["media_s"],
                    a.get("label", ""), str(a.get("catalog") or "").strip(), m.get("status") or "", m.get("resolved_by") or "",
                    m["length_m"], m["straight_m"], m["area_m2"], m["perimeter_m"], m.get("length_px"), m.get("area_px"), len(m["pts"]),
                    "; ".join(f"{q['x_px']} {q['y_px']}" for q in m["points"]),
                    "; ".join(f"{q['lat']} {q['lon']}" for q in m["points"] if q["lat"] is not None),
                    "; ".join(m["warnings"]), "; ".join(x["path"] for x in m.get("saves") or []), m["annotator"]])
    return out
