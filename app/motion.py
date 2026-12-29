"""Timing the flight log against the video by how the picture moves.

When the camera turns, the whole picture slides across the frame. The log says when the gimbal
turned. Sliding the log along the video until the two agree gives the log's clock against the
video's, to about a tenth of a second, with no lidar, SRT or filmed clock needed for this step.

measure() reads a video once (about 10 frames a second, small and grey) and keeps how far the
picture moved between each pair; that is cached on this computer. match() compares those
movements with the log's turns at every offset and keeps the best.
"""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

import av
import numpy as np

from .config import cache_dir

RATE_HZ = 10.0
WIDTH = 320
VERSION = 1
MIN_R = 0.5             # a weaker agreement than this is not trusted
MIN_PAIRS = 150
BLOCKS = 5              # the jackknife's pieces, for how sure the answer is


def _cache(path: Path, folder: Path | None = None) -> Path:
    st = path.stat()
    key = hashlib.sha256(f"{path.name}|{st.st_size}|{int(st.st_mtime)}|{RATE_HZ}|{WIDTH}|{VERSION}".encode()).hexdigest()[:20]
    d = folder or cache_dir() / "motion"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{path.stem}_{key}.npz"


def _shift(A, B, shape):
    """How far picture b moved to become picture a, in whole pixels, and how clear that is (0-1)."""
    R = A * np.conj(B)
    R /= np.abs(R) + 1e-6
    r = np.fft.irfft2(R, s=shape)
    y, x = np.unravel_index(int(np.argmax(r)), r.shape)
    H, W = shape
    return (x - W if x > W // 2 else x), (y - H if y > H // 2 else y), float(r.max())


def measure(path: Path, progress=lambda x: None, stop: threading.Event | None = None, folder: Path | None = None) -> dict:
    """Picture movement between frames about 0.1 s apart: media time (middle), dt, dx, dy, clarity.

    dx, dy are pixels of a WIDTH-wide copy; `scale` turns them into pixels of the original.
    """
    out = _cache(path, folder)
    if out.is_file():
        z = np.load(out)
        return {k: z[k] for k in z.files} | {"scale": float(z["scale"])}
    with av.open(str(path)) as c:
        s = c.streams.video[0]
        s.codec_context.thread_type = "AUTO"
        w0, h0 = s.codec_context.width, s.codec_context.height
        H = int(round(WIDTH * h0 / w0 / 2) * 2)
        total = float(s.duration * s.time_base) if s.duration else float((c.duration or 0) / av.time_base) or 1.0
        win = np.outer(np.hanning(H), np.hanning(WIDTH)).astype(np.float32)
        first = None
        due = 0.0
        prev = None
        rows = []
        for fr in c.decode(s):
            if stop is not None and stop.is_set():
                raise InterruptedError
            if fr.pts is None:
                continue
            first = fr.pts if first is None else first
            t = float((fr.pts - first) * fr.time_base)
            if t + 1e-6 < due:
                continue
            due = t + 1 / RATE_HZ - 0.004
            g = fr.reformat(width=WIDTH, height=H, format="gray").to_ndarray().astype(np.float32)
            F = np.fft.rfft2((g - g.mean()) * win)
            if prev is not None:
                dx, dy, q = _shift(F, prev[1], (H, WIDTH))
                rows.append(((t + prev[0]) / 2, t - prev[0], dx, dy, q))
            prev = (t, F)
            if len(rows) % 50 == 0:
                progress(min(0.99, t / total))
    a = np.array(rows, dtype=np.float64).reshape(-1, 5)
    got = {"t": a[:, 0], "dt": a[:, 1], "dx": a[:, 2], "dy": a[:, 3], "q": a[:, 4], "scale": np.float64(w0 / WIDTH)}
    np.savez(out, **got)
    progress(1.0)
    return got | {"scale": float(got["scale"])}


def match(clips: list[tuple[dict, float, float]], log: dict, guess: float, span: float = 60.0) -> dict | None:
    """Find the camera clock minus the log clock.

    clips: (measured movement, camera clock at media 0, focal length in pixels of the WIDTH-wide copy) per clip.
    guess: the best value known so far; offsets within `span` s of it are tried.
    """
    T = np.asarray(log["t"], float)
    hd = np.unwrap(np.radians(np.asarray(log["heading"], float)))
    pt = np.radians(np.asarray(log["pitch"], float))
    hgt = np.asarray(log["height"], float)
    parts = []
    for m, cam0, f in clips:
        k = m["q"] > 0.05
        parts.append((m["t"][k] + cam0, m["dt"][k], m["dx"][k], m["dy"][k], f))
    if not parts:
        return None
    t_lo, t_hi = min(p[0].min() for p in parts if len(p[0])), max(p[0].max() for p in parts if len(p[0]))

    def model(d, drop=None):
        obs, pred = [], []
        for t, dt, dx, dy, f in parts:
            q0 = t - dt / 2 - d
            q1 = q0 + dt
            ok = (q0 > T[0]) & (q1 < T[-1]) & (np.interp(q0, T, hgt) > 3)
            if drop is not None:            # leave out one fifth of the time, for the jackknife
                ok &= np.floor((t - t_lo) / (t_hi - t_lo + 1e-9) * BLOCKS) != drop
            if not ok.any():
                continue
            a, b = q0[ok], q1[ok]
            p = np.interp(a, T, pt)
            # The picture slides the opposite way to the turn.
            pred += [-f * np.cos(p) * (np.interp(b, T, hd) - np.interp(a, T, hd)), f * (np.interp(b, T, pt) - p)]
            obs += [dx[ok], dy[ok]]
        if not obs:
            return 0.0, np.nan, None
        o, pr = np.concatenate(obs), np.concatenate(pred)
        if len(o) < 2 * MIN_PAIRS or pr.std() < 1e-6:
            return len(o) // 2, np.nan, None
        r = float(np.corrcoef(o, pr)[0, 1])
        moving = np.abs(pr) > 2
        scale = float(np.median(o[moving] / pr[moving])) if moving.sum() > 20 else None
        return len(o) // 2, r, scale

    def best(lo, hi, step, drop=None):
        grid = np.arange(lo, hi + 1e-9, step)
        rs = np.array([model(d, drop)[1] for d in grid])
        if not np.isfinite(rs).any():
            return None, rs, grid
        return float(grid[np.nanargmax(rs)]), rs, grid

    d, rs, grid = best(guess - span, guess + span, 0.1)
    if d is None:
        return None
    for step in (0.02, 0.005):
        d = best(d - 10 * step, d + 10 * step, step)[0]
    n, r, scale = model(d)
    if not np.isfinite(r) or r < MIN_R:
        return {"ok": False, "r": None if not np.isfinite(r) else round(r, 3), "pairs": n,
                "why": "The picture's movement doesn't follow the log's turns closely enough."}
    # The best other peak: a separate hump, not the shoulder of this one.
    v = np.nan_to_num(rs, nan=-1.0)
    peaks = [i for i in range(1, len(v) - 1) if v[i] >= v[i - 1] and v[i] > v[i + 1] and abs(grid[i] - d) > 0.3]
    second = max((v[i] for i in peaks), default=0.0)
    jk = np.array([x for x in (best(d - 0.6, d + 0.6, 0.02, b)[0] for b in range(BLOCKS)) if x is not None])
    spread = float(np.sqrt((len(jk) - 1) / len(jk) * np.sum((jk - jk.mean()) ** 2))) if len(jk) >= 3 else 0.5
    if r - second < 0.15:
        return {"ok": False, "r": round(r, 3), "pairs": n, "why": "More than one offset fits about as well."}
    return {"ok": True, "camera_minus_log_s": round(d, 3), "r": round(r, 3), "pairs": n, "second_r": round(float(second), 3),
            "sigma_s": round(max(0.05, spread), 3),
            "pan_scale": None if scale is None else round(scale, 3)}
