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


def test_a_zoomed_stretch_narrows_the_lens(tmp_path, make_video):
    """A DJI camera zooms in the middle of a clip (its SRT's focal_len): the lens is scaled as much, frame by frame, so a
    span of pixels on a zoomed frame is that much shorter on the water, and the horizon is where the zoom puts it."""
    from conftest import T0, write_airdata, write_srt
    from app.project import Project
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_1.MP4", n=300, fps=30, size=(640, 360), created="2026-08-14T20:42:20.000000Z")
    write_srt(d / "1B" / "DJI_1.SRT", T0 + 20, seconds=10, zoom=(4.0, 6.0, 48.0))
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    p = Project.create(tmp_path / "proj", "P", d)
    [f] = p.scan()["flights"]
    f["platform"] = "dji_mavic3"
    p.add_flights([f])
    F = p.flight(p.data["flights"][0]["id"])
    c = F.rec["clips"][0]
    assert F.zoom(c, 2.0) == 1.0 and F.zoom(c, 5.0) == 2.0 and F.zoom(c, 7.0) == 1.0
    assert F.zoomed(c) == [[4.0, 5.97, 2.0]] and F.summary()["zoomed"] == {c["id"]: [[4.0, 5.97, 2.0]]}
    assert abs(F.camera(c, 5.0).f / F.camera(c, 2.0).f - 2.0) < 1e-9 and F.camera(c).f == F.camera(c, 2.0).f
    p1, p2 = F.pose(c, 5.0), F.pose(c, 5.0 + 1 / 30)
    assert p1["zoom"] == 2.0 and abs(p1["cam"]["f"] / F.camera(c, 2.0).f - 2.0) < 1e-9
    span = lambda t: (lambda q: ((q[0]["east"] - q[1]["east"]) ** 2 + (q[0]["north"] - q[1]["north"]) ** 2) ** 0.5)(
        F.locate(c, t, [[300, 170], [340, 190]], pose={**p1, "rot": geo.rotation(0, -90, 0).tolist()}))    # looking straight down
    assert abs(span(5.0) / span(3.9) - 0.5) < 1e-6 and p2["zoom"] == 2.0
