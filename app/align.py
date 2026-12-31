"""The RGB and thermal cameras, aligned (Setup › Camera): how the thermal camera points and how wide it sees compared with
the wide (RGB) camera beside it, from features clicked in both videos at the same moment.

The two cameras are a few centimeters apart on the same gimbal, so from a drone's height a direction is all that matters:
a pixel of one video is a direction from the drone, and the other camera sees that direction at a pixel of its own. The
published lenses leave the thermal camera's small turn against the wide one (often about a degree, tens of pixels in a 4K
picture) and its exact field of view unknown. A pair of clicks on the same feature gives its yaw and pitch; two pairs, its
roll; three or more, the scale of its field of view too.

The alignment is a rotation A, from the thermal camera's frame to the wide camera's (x right, y down, z forward), and a
scale on the thermal lens's focal length. It also turns the thermal camera in Flight.pose, so thermal positions on the
water agree with the wide camera's.
"""
from __future__ import annotations

import math

import numpy as np

SCALE_OK = (0.8, 1.25)


def matrix(yaw: float, pitch: float, roll: float) -> np.ndarray:
    """Thermal camera frame to wide camera frame: yaw about y (down), pitch about x (right), roll about z (forward), in degrees."""
    y, p, r = (math.radians(v) for v in (yaw, pitch, roll))
    Ry = np.array([[math.cos(y), 0, math.sin(y)], [0, 1, 0], [-math.sin(y), 0, math.cos(y)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(p), -math.sin(p)], [0, math.sin(p), math.cos(p)]])
    Rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return Rz @ Rx @ Ry


def _scaled(cam, s):
    from .geo import Camera
    return Camera(cam.width, cam.height, cam.f * s, cam.cx, cam.cy, cam.dist)


def _residuals(params, wide_cam, thermal_cam, pairs):
    yaw, pitch, roll, s = params
    A, out = matrix(yaw, pitch, roll), []
    for q in pairs:            # a pair may bring its own cameras (zoomed as at its moment)
        tc = _scaled(q.get("tc") or thermal_cam, s)
        got = (q.get("wc") or wide_cam).project(A @ tc.ray(*q["thermal"]))
        out += [1e4, 1e4] if got is None else [got[0] - q["wide"][0], got[1] - q["wide"][1]]
    return np.array(out)


NAMES = ["yaw", "pitch", "roll", "scale"]


def _solve(wide_cam, thermal_cam, pairs, free) -> np.ndarray:
    """Gauss-Newton over the parameters in `free` (indexes of NAMES); the others stay at 0 (or 1 for the scale)."""
    x = np.array([0.0, 0.0, 0.0, 1.0])
    for _ in range(30):
        r = _residuals(x, wide_cam, thermal_cam, pairs)
        J = np.zeros((len(r), len(free)))
        for j, k in enumerate(free):
            d = 1e-4 if k < 3 else 1e-5
            x2 = x.copy()
            x2[k] += d
            J[:, j] = (_residuals(x2, wide_cam, thermal_cam, pairs) - r) / d
        step = np.linalg.lstsq(J, -r, rcond=None)[0]
        for j, k in enumerate(free):
            x[k] += step[j]
        if np.abs(step).max() < 1e-7:
            break
    return x


def fit(wide_cam, thermal_cam, pairs: list) -> dict | None:
    """{yaw_deg, pitch_deg, roll_deg, scale, rms_px, per_pair, solved} from pairs of {wide: [x, y], thermal: [x, y]} pixels
    (in each video, at the same moment), or None with no pairs. One pair gives yaw and pitch, two roll too, three or more
    the scale of the thermal lens's field of view (kept at 1 if it comes out beyond SCALE_OK: a wrong click)."""
    if not pairs:
        return None
    free = [0, 1] + ([2] if len(pairs) >= 2 else []) + ([3] if len(pairs) >= 3 else [])
    x = _solve(wide_cam, thermal_cam, pairs, free)
    dropped = 3 in free and not SCALE_OK[0] <= x[3] <= SCALE_OK[1]
    if dropped:
        free = [k for k in free if k != 3]
        x = _solve(wide_cam, thermal_cam, pairs, free)
    r = _residuals(x, wide_cam, thermal_cam, pairs).reshape(-1, 2)
    d = np.hypot(r[:, 0], r[:, 1])
    return {"yaw_deg": round(float(x[0]), 4), "pitch_deg": round(float(x[1]), 4), "roll_deg": round(float(x[2]), 4),
            "scale": round(float(x[3]), 5), "rms_px": round(float(np.sqrt(np.mean(d ** 2))), 2), "per_pair": [round(float(v), 2) for v in d],
            "solved": [NAMES[k] for k in free], "scale_dropped": dropped}
