"""The RGB and thermal cameras aligned from pairs of clicks on the same feature, and a markup translated from one video to the
other filmed with it."""
import numpy as np

from app import align, geo


def _cams():
    wide = geo.Camera.from_lens(3840, 2160, 4.44, 6.4)
    thermal = geo.Camera.from_lens(640, 512, 9.09, 5.12)
    return wide, thermal


def _pairs(true, n):
    wide, thermal = _cams()
    A, s = align.matrix(*true[:3]), true[3]
    tc = geo.Camera(thermal.width, thermal.height, thermal.f * s, thermal.cx, thermal.cy, thermal.dist)
    rng = np.random.default_rng(1)
    out = []
    for _ in range(n):
        t = [float(rng.uniform(60, 580)), float(rng.uniform(60, 450))]
        out.append({"thermal": t, "wide": list(wide.project(A @ tc.ray(*t)))})
    return out


def test_alignment_from_pairs():
    wide, thermal = _cams()
    true = (1.2, -0.8, 0.5, 1.03)
    got = align.fit(wide, thermal, _pairs(true, 6))
    assert got["solved"] == ["yaw", "pitch", "roll", "scale"] and got["rms_px"] < 0.05
    assert abs(got["yaw_deg"] - 1.2) < 0.01 and abs(got["pitch_deg"] + 0.8) < 0.01 and abs(got["roll_deg"] - 0.5) < 0.01 and abs(got["scale"] - 1.03) < 1e-3
    one = align.fit(wide, thermal, _pairs((1.2, -0.8, 0, 1), 1))           # one pair: yaw and pitch only
    assert one["solved"] == ["yaw", "pitch"] and abs(one["yaw_deg"] - 1.2) < 0.01
    bad = _pairs(true, 3)
    bad[0]["wide"] = [100, 2000]                                             # a wrong click: the scale isn't believed
    assert align.fit(wide, thermal, bad)["rms_px"] > 50                    # and it shows
    assert align.fit(wide, thermal, []) is None


def test_projection_inverts_the_ray():
    cam = geo.Camera.from_lens(3840, 2160, 4.44, 6.4, 1.0, (-0.1, 0.03, 0.001, -0.002, 0))
    for x, y in ((100, 100), (1920, 1080), (3700, 2000)):
        px = cam.project(cam.ray(x, y))
        assert abs(px[0] - x) < 0.05 and abs(px[1] - y) < 0.05
    assert cam.project(np.array([0, 0, -1.0])) is None
