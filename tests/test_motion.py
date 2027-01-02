"""Timing the log by the picture's movement."""
import av
import numpy as np
import pytest

from app import motion, timesync


def turning_log(seconds=240, step=0.1):
    """Irregular turns, as a pilot makes them: smoothed random turning rates."""
    t = np.arange(0, seconds, step)
    rng = np.random.default_rng(7)
    smooth = lambda x, n: np.convolve(x, np.ones(n) / n, "same")
    heading = (200 + np.cumsum(smooth(rng.normal(0, 3, len(t)), 15))) % 360
    pitch = -25 + 10 * np.tanh(smooth(rng.normal(0, 1.5, len(t)), 25).cumsum() / 40)
    return {"t": t, "heading": heading, "pitch": pitch, "height": np.full_like(t, 30.0), "lat": t * 0, "lon": t * 0}


def fake_measure(log, cam0, true_cml, f, seconds=120, noise=0.7, seed=1):
    """What measure() would see if the log were cam clock minus true_cml."""
    rng = np.random.default_rng(seed)
    t = np.arange(0.05, seconds, 0.1)
    q0, q1 = t - 0.05 + cam0 - true_cml, t + 0.05 + cam0 - true_cml
    T, hd, pt = log["t"], np.unwrap(np.radians(log["heading"])), np.radians(log["pitch"])
    p = np.interp(q0, T, pt)
    dx = -f * np.cos(p) * (np.interp(q1, T, hd) - np.interp(q0, T, hd)) + rng.normal(0, noise, len(t))
    dy = f * (np.interp(q1, T, pt) - p) + rng.normal(0, noise, len(t))
    return {"t": t, "dt": np.full_like(t, 0.1), "dx": np.round(dx), "dy": np.round(dy), "q": np.full_like(t, 0.3), "scale": 6.0}


@pytest.mark.parametrize("true", [-1.37, 0.0, 4.2])
def test_match_finds_the_offset(true):
    log, f = turning_log(), 600.0
    m = fake_measure(log, 1000.0 + 50, true + 1000.0, f)    # camera clock 1000 s ahead of the log, clip starts 50 s in
    got = motion.match([(m, 1050.0, f)], log, guess=1000.0 + true + 7)
    assert got["ok"], got
    assert abs(got["camera_minus_log_s"] - (1000 + true)) < 0.04
    assert got["r"] > 0.8 and got["sigma_s"] < 0.2 and 0.9 < got["pan_scale"] < 1.1


def test_match_refuses_a_still_camera():
    log = turning_log()
    m = fake_measure(log, 50.0, 0.0, 600.0)
    m["dx"] = np.random.default_rng(3).normal(0, 1, len(m["dx"])).round()
    m["dy"] = np.random.default_rng(4).normal(0, 1, len(m["dy"])).round()
    got = motion.match([(m, 50.0, 600.0)], log, guess=0.0)
    assert got is None or not got["ok"]


def test_measure_reads_the_slide(tmp_path, monkeypatch):
    """A texture sliding 4 px a frame to the right at 30 fps is 12 px per 0.1 s at full size, 6 px at 320 wide."""
    rng = np.random.default_rng(0)
    big = rng.integers(0, 255, (360, 1400), dtype=np.uint8)
    big = (big.astype(float) + np.roll(big, 1, 1) + np.roll(big, 1, 0)) / 3
    path = tmp_path / "slide.mp4"
    with av.open(str(path), "w") as c:
        s = c.add_stream("libx264", rate=30)
        s.codec_context.width, s.codec_context.height, s.codec_context.pix_fmt = 640, 360, "yuv420p"
        s.codec_context.options = {"crf": "12"}
        for i in range(60):
            g = big[:, 600 - 4 * i: 1240 - 4 * i].astype(np.uint8)
            c.mux(s.encode(av.VideoFrame.from_ndarray(np.ascontiguousarray(np.repeat(g[:, :, None], 3, 2)), format="rgb24")))
        c.mux(s.encode(None))
    m = motion.measure(path)
    assert len(m["t"]) >= 15 and m["scale"] == 2.0
    assert np.median(m["dx"]) == 6 and np.median(np.abs(m["dy"])) == 0
    assert np.allclose(m["dt"], 0.1, atol=0.01)
    again = motion.measure(path)                 # from the cache
    assert np.array_equal(again["dx"], m["dx"])


def test_resolve_prefers_motion_to_lidar_and_says_so():
    clips = [{"id": "c", "name": "C", "camera_start": 1000.0, "source": "container", "anchor": {"media_s": 5.0, "utc": 1015.0}}]
    lidar = {"utc_minus_log_s": -0.46, "position_error_m": 4.3}
    s = timesync.resolve(clips, None, lidar, 0.0, {"camera_minus_log_s": 8.44, "sigma_s": 0.05, "r": 0.91, "pairs": 3500})
    # camera clock is 10 s slow: log offset = 8.44 + 10
    assert abs(s["log"]["offset_s"] - 18.44) < 1e-9 and "movement" in s["log"]["how"]
    assert any("lidar box" in n for n in s["log"]["notes"])
    assert s["log"]["sigma_s"] > 0.5                  # the camera clock's container-time error counts...
    s = timesync.resolve(clips, None, lidar, 0.0, {"camera_minus_log_s": 8.44, "sigma_s": 0.05, "r": 0.91, "pairs": 3500, "clip": "c"})
    assert s["log"]["sigma_s"] < 0.15 and s["log"]["level"] == "good"   # ...unless it was measured in the marked clip
    s2 = timesync.resolve(clips, None, lidar, 0.0)
    assert "lidar" in s2["log"]["how"] and s2["log"]["notes"] == []


def test_match_refuses_a_repeating_orbit():
    """Turning in the same rhythm over and over: several offsets fit, so none is claimed."""
    t = np.arange(0, 240, 0.1)
    log = {"t": t, "heading": (200 + 40 * np.sin(t / 7)) % 360, "pitch": -20 + 0 * t, "height": 30 + 0 * t}
    m = fake_measure(log, 50.0, 0.0, 600.0)
    got = motion.match([(m, 50.0, 600.0)], log, guess=0.0)
    assert not got["ok"] and "more than one" in got["why"].lower()


def _legs_flight(offset_deg, ref):
    """A flight flown in straight legs, its log heading `offset_deg` from the track."""
    from app.flight import Flight, PLATFORMS
    from conftest import T0
    t = np.arange(0, 400, 0.1)
    courses = np.repeat([20, 140, 260, 330, 80], 800)[: len(t)]
    v = 6.0
    e = np.cumsum(v * np.sin(np.radians(courses)) * 0.1)
    n = np.cumsum(v * np.cos(np.radians(courses)) * 0.1)
    lat, lon = 48.1 + n / 111_200, -63.9 + e / (111_200 * np.cos(np.radians(48.1)))
    F = Flight.__new__(Flight)
    F.rec = {"heading_ref": ref, "heading_offset_deg": 0}
    F.profile, F.problems = next(iter(PLATFORMS.values())), []
    F.log = {"t": T0 + t, "lat": lat, "lon": lon, "heading": (courses + offset_deg) % 360}
    return F


def test_heading_check_tells_true_from_magnetic():
    mag = _legs_flight(17.0, "magnetic").heading_check()       # declination there is about -17°
    assert mag["looks"] == "magnetic" and abs(mag["log_minus_track"] - 17) < 1 and abs(mag["after_correction"]) < 2
    tru = _legs_flight(0.5, "magnetic").heading_check()        # treated as magnetic, but it is true
    assert tru["looks"] == "true" and abs(tru["after_correction"] + 16.5) < 2


def test_a_failed_match_tries_the_next_log_and_zone(monkeypatch):
    """The picture's movement doesn't follow the log the clips were given (the wrong one, an hour away): the next best
    log and zone that Match again ranks are tried on the clips already measured, and the first that fits is put in the
    flight's setup, marked as found by the picture."""
    from types import SimpleNamespace as NS
    from app import server
    base = turning_log()
    right = {**base, "t": base["t"] + 1_752_092_000.0}
    fpx, width = 600.0, motion.WIDTH
    local = 1_752_081_250.0                              # the camera's clock, local time (UTC-3) written as if UTC
    s0 = local + 3 * 3600                                # media 0 in UTC
    m = fake_measure(right, s0, 0.0, fpx)                # the camera clock and the log clock agree (both UTC)
    clip = {"id": "c", "name": "DJI_0283", "media": {"created": local, "width": width}}
    rec = {"id": "f", "tz_h": -4.0, "created_is_local": True, "log": {"path": "wrong.csv"}, "tz_from": "place"}
    alt = {"log": {"path": "right.csv", "importer": "airdata"}, "lidar": None, "vessel": None, "tz_h": -3.0, "created_is_local": True}
    changed = []
    p = NS(record=lambda fid: rec, rematch=lambda fid, zone=None: {"others": [alt]}, path=lambda x: x,
           update_flight=lambda fid, ch: changed.append(ch))
    f = NS(rec=rec, srt={}, camera=lambda c: NS(f=fpx))
    monkeypatch.setattr(server, "parsed", lambda kind, imp, path: right)
    got = server.App._other_log(p, f, [(clip, local + 4 * 3600, m)])
    assert got and got[1]["ok"] and abs(got[1]["camera_minus_log_s"]) < 0.1 and got[0][0][1] == s0
    assert changed[0]["log"] == "right.csv" and changed[0]["tz_h"] == -3.0 and changed[0]["tz_from"] == "picture"
    assert "didn't follow wrong.csv" in changed[0]["match_note"]
    # nothing else the picture follows: False; nothing else to try: None
    still = {**m, "dx": np.zeros_like(m["dx"]), "dy": np.zeros_like(m["dy"])}
    changed.clear()
    assert server.App._other_log(p, f, [(clip, local + 4 * 3600, {**still, "dx": np.random.default_rng(1).normal(0, 3, len(m["t"]))})]) is False
    assert not changed
    p.rematch = lambda fid, zone=None: {"others": []}
    assert server.App._other_log(p, f, [(clip, local + 4 * 3600, m)]) is None
