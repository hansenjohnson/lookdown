"""Fit to horizon (Setup › Camera): where the horizon really is in the picture, marked on a frame or more, gives a correction
to the camera's pitch and roll from the log, for the whole flight.

The log's gimbal pitch and roll can be off by a degree or two (a gimbal not calibrated, a mount not level), which puts the
horizon guide above or below the real horizon and places things on the water at the wrong distance on oblique frames.
Each mark is two or more points along the real horizon. The correction is the pitch and roll offsets that put every
marked point at the horizon's elevation (just below level: the dip, from the camera's height), by least squares.

With marks on frames at different tilts, the fit also says how far they disagree. A field of view that is off (the lens's
focal length, or the share of the sensor's width a recording mode uses) moves the horizon by an amount that grows with the
tilt, which no single pitch offset can fix: then a field-of-view scale is suggested, but not applied.
"""
from __future__ import annotations

import math

import numpy as np

from . import geo

R_EARTH = 6371000.0


def dip_deg(height: float) -> float:
    return -math.degrees(math.acos(R_EARTH / (R_EARTH + max(0.0, height))))


def _residuals(params, marks):
    dp, dr, scale = params
    out = []
    for m in marks:
        rot = geo.rotation(m["heading"], m["pitch"] + dp, m["roll"] + dr)
        cam = m["cam"]
        for x, y in m["pts"]:
            ray = cam.ray(cam.cx + (x - cam.cx) / scale, cam.cy + (y - cam.cy) / scale)
            d = rot @ ray
            out.append(math.degrees(math.atan2(d[2], math.hypot(d[0], d[1]))) - m["dip"])
    return np.array(out)


def _solve(marks, free):
    """Least squares over the parameters in `free` (indexes of dp, dr, scale), by Gauss-Newton with numeric derivatives."""
    p = np.array([0.0, 0.0, 1.0])
    for _ in range(25):
        r = _residuals(p, marks)
        J = np.zeros((len(r), len(free)))
        for j, k in enumerate(free):
            q = p.copy()
            q[k] += 1e-4 if k == 2 else 1e-3
            J[:, j] = (_residuals(q, marks) - r) / (q[k] - p[k])
        step, *_ = np.linalg.lstsq(J, -r, rcond=None)
        p[list(free)] += step
        if np.abs(step).max() < 1e-6:
            break
    return p, _residuals(p, marks)


def fit(F, marks: list[dict]) -> dict:
    """The correction from the marks: {pitch_deg, roll_deg, rms_deg, spread_deg, fov_scale, n}. Each mark is
    {clip, media_s, pts}; the log's raw pitch and roll are used (any correction already set is left out)."""
    ready = []
    for m in marks:
        clip = F.clip(m["clip"])
        if not clip:
            continue
        p = F.pose(clip, m["media_s"], raw=True)
        if not p.get("position"):
            continue
        ready.append({"heading": p["heading"], "pitch": p["pitch"], "roll": p["roll"], "cam": F.camera(clip, m["media_s"]),
                      "dip": dip_deg(p["height"]), "pts": m["pts"]})
    if not ready:
        return {"pitch_deg": 0.0, "roll_deg": 0.0, "n": 0}
    p, res = _solve(ready, (0, 1))
    out = {"pitch_deg": round(float(p[0]), 3), "roll_deg": round(float(p[1]), 3), "n": len(ready),
           "rms_deg": round(float(np.sqrt(np.mean(res ** 2))), 3), "spread_deg": round(float(np.ptp(res)), 3), "fov_scale": None}
    tilts = [m["pitch"] for m in ready]
    if len(ready) >= 2 and max(tilts) - min(tilts) >= 8:        # tilts far enough apart to tell a field of view from a pitch
        p3, res3 = _solve(ready, (0, 1, 2))
        if 0.8 < p3[2] < 1.25 and abs(p3[2] - 1) > 0.02 and np.sqrt(np.mean(res3 ** 2)) < 0.7 * np.sqrt(np.mean(res ** 2)):
            out["fov_scale"] = round(float(p3[2]), 3)
    # each mark's own misfit, for the list
    out["per_mark"] = []
    i = 0
    for m in ready:
        n = len(m["pts"])
        out["per_mark"].append(round(float(np.abs(res[i:i + n]).max()), 2))
        i += n
    return out
