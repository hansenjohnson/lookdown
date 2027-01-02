"""Importers, clocks, heights and geometry, on made-up data whose right answers are known."""
import os
import sys
import json
import math
import re
from pathlib import Path

import numpy as np
import pytest
from conftest import LAT, LON, T0, fly, write_airdata, write_lidar, write_srt

from app import geo, importers, timesync
from app.flight import Flight
from app.importers import dji_srt


# ---------------------------------------------------------------- importers
@pytest.mark.parametrize("feet", [True, False])
def test_airdata_units_and_subsecond_start(tmp_path, feet):
    p = write_airdata(tmp_path / "Aug-14th-2026-05-42PM-Flight-Airdata.csv", start=T0 + 0.37, feet=feet)
    assert importers.identify(p) == ("log", "airdata")
    d = importers.read("log", "airdata", p)
    assert d["t"][0] == pytest.approx(T0 + 0.37, abs=0.1)        # though the file only writes whole seconds
    assert d["height"][500] == pytest.approx(float(fly(50)[2]), abs=0.01)
    assert d["meta"]["local_offset_h"] == -3
    assert d["battery"][0] == 95 and d["battery"][-1] == 86          # the battery's charge, for the timeline


def test_airdata_says_what_is_missing(tmp_path):
    p = tmp_path / "x.csv"
    p.write_text("time(millisecond),datetime(utc),latitude\n0,2026-08-14 20:42:00,1\n")
    with pytest.raises(importers.ImportProblem, match="gimbal_heading"):
        importers.read("log", "airdata", p)


def test_lidar_no_return_codes_are_not_heights(tmp_path):
    p = write_lidar(tmp_path / "LOG.CSV")
    assert importers.identify(p) == ("lidar", "lidar_box")
    d = importers.read("lidar", "lidar_box", p)
    assert d["range_m"][d["valid"]].max() < 30 and 0.2 < d["valid"].mean() < 0.4


# ---------------------------------------------------------------- clocks
def test_srt_matches_log(tmp_path):
    log = importers.read("log", "airdata", write_airdata(tmp_path / "a.csv"))
    s = dji_srt.read(write_srt(tmp_path / "a.srt", T0 - 20))
    # the camera's clock reads 1.5 s less than the log's
    got = timesync.match_srt_to_log([(s["clock"] + 3 * 3600 - 1.5, s["lat"], s["lon"], s["height"])], log)
    assert got["camera_minus_log_s"] == pytest.approx(-1.5, abs=0.12)


def test_a_still_drone_gives_no_match():
    t = np.arange(0, 100, 0.1)
    one = np.ones_like(t)
    log = {"t": T0 + t, "lat": LAT * one, "lon": LON * one, "height": 10 * one}
    rng = np.random.default_rng(1)
    assert timesync.match_srt_to_log([(T0 + t, LAT + rng.normal(0, 1e-6, len(t)), LON * one, 10 + rng.normal(0, .05, len(t)))], log) is None


@pytest.mark.parametrize("late", [2.0, 60.0])       # a flight log's clock can be a minute off GPS time
def test_lidar_matches_log(tmp_path, late):
    log = importers.read("log", "airdata", write_airdata(tmp_path / "a.csv"))
    z = importers.read("lidar", "lidar_box", write_lidar(tmp_path / "L.csv", late=late))
    assert timesync.match_lidar_to_log(z, log)["utc_minus_log_s"] == pytest.approx(late, abs=0.12)


@pytest.mark.parametrize("text,tz,zone", [("5:41:36 PM", -3, -3), ("5:41:36", -3, -3), ("17:41:36", -3, -3), ("20:41:36", -3, 0), ("8:41:36 pm", -3, 0), ("17:41:36", -4, -3)])
def test_filmed_clock(text, tz, zone):
    near = T0 - 24 + 0.16                     # 20:41:36.16 UTC
    utc, z = timesync.read_clock(text, near, tz)
    assert utc == T0 - 24 and z == zone


def test_filmed_clock_over_midnight():
    midnight = T0 + (24 - 20) * 3600 - 42 * 60
    assert timesync.read_clock("23:59:59", midnight + 0.4, 0)[0] == midnight - 1
    assert timesync.read_clock("00:00:01", midnight - 0.4, 0)[0] == midnight + 1


@pytest.mark.parametrize("bad", ["", "5:41", "25:00:00", "13:00:00 PM", "17:20:36"])
def test_filmed_clock_refuses(bad):
    with pytest.raises(ValueError):
        timesync.read_clock(bad, T0 - 24, -3)


def test_one_filmed_clock_serves_the_flight():
    clips = [{"id": "a", "name": "A", "camera_start": T0, "source": "srt", "anchor": {"media_s": 5.0, "utc": T0 + 4.8}},
             {"id": "b", "name": "B", "camera_start": T0 + 300, "source": "srt", "anchor": None}]
    r = timesync.resolve(clips, {"camera_minus_log_s": -1.2, "height_rms_m": 0.03, "position_rms_m": 0.4}, None)
    assert r["clips"]["a"]["utc0"] == pytest.approx(T0 - 0.2)
    assert r["clips"]["b"]["utc0"] == pytest.approx(T0 + 299.8) and r["clips"]["b"]["level"] == "good"
    assert r["log"]["offset_s"] == pytest.approx(-1.4)


def test_no_filmed_clock_is_flagged_and_lidar_helps():
    clips = [{"id": "a", "name": "A", "camera_start": T0, "source": "srt", "anchor": None}]
    m = {"camera_minus_log_s": -1.2, "height_rms_m": 0.03, "position_rms_m": 0.4}
    r = timesync.resolve(clips, m, None)
    assert r["clips"]["a"]["level"] == "poor" and r["clips"]["a"]["sigma_s"] >= 2
    r = timesync.resolve(clips, m, {"utc_minus_log_s": -0.5, "position_error_m": 4})
    assert r["clips"]["a"]["utc0"] == pytest.approx(T0 + 0.7) and r["clips"]["a"]["level"] == "fair"
    assert r["log"]["offset_s"] == pytest.approx(-0.5)


# ---------------------------------------------------------------- geometry
CAM = geo.Camera.from_lens(3840, 2160, 25, 17.3)


def at(x, y, hdg, pitch, roll=0, h=30.0):
    return geo.to_surface(CAM.ray(x, y), geo.rotation(hdg, pitch, roll), h)


def test_straight_down():
    half = 30 * 17.3 / 2 / 25
    assert at(1920, 1080, 77, -90) == pytest.approx((0, 0), abs=1e-9)
    assert at(3840, 1080, 0, -90) == pytest.approx((half, 0), abs=1e-9)        # right of the picture is east
    assert at(1920, 0, 0, -90)[1] > 0                                          # top is north
    assert at(3840, 1080, 90, -90) == pytest.approx((0, -half), abs=1e-9)      # facing east, right is south


def test_tilted():
    e, n = at(1920, 1080, 90, -45)
    assert (e, n) == pytest.approx((30, 0), abs=1e-9)


def test_roll_turns_clockwise():
    # the camera rolled clockwise: what is at its right edge is lower, so nearer
    r, l = at(3840, 1080, 0, -30, roll=5), at(0, 1080, 0, -30, roll=5)
    assert math.hypot(*r) < math.hypot(*l)


def test_no_position_at_the_horizon():
    assert at(1920, 1080, 0, 0) is None and at(1920, 1080, 0, -2) is None and at(1920, 0, 0, -10) is None


def test_distortion_is_undone():
    d = (-0.12, 0.05, 0.001, -0.0008, 0.0)
    cam = geo.Camera(3840, 2160, 3000, 1930, 1070, d)
    u, v = 0.41, -0.22
    r2, (k1, k2, p1, p2, k3) = u * u + v * v, d
    k = 1 + k1 * r2 + k2 * r2 ** 2 + k3 * r2 ** 3
    x, y = u * k + 2 * p1 * u * v + p2 * (r2 + 2 * u * u), v * k + p1 * (r2 + 2 * v * v) + 2 * p2 * u * v
    assert cam.ray(x * 3000 + 1930, y * 3000 + 1070)[:2] == pytest.approx((u, v), abs=1e-7)


def test_degrees_and_meters():
    n, e = geo.meters_per_degree(45.0)
    assert n == pytest.approx(111131.8, abs=1) and e == pytest.approx(78846.8, abs=1)
    lat, lon = geo.offset(LAT, LON, 12.0, -7.0)
    assert np.allclose(geo.to_local(lat, lon, LAT, LON), (12, -7))


def test_sun():
    """The equinox sun at the equator: due east at 6:00 solar time, overhead at noon."""
    from datetime import datetime, timezone
    az, el = geo.sun_position(datetime(2026, 3, 20, 12, 7, 30, tzinfo=timezone.utc).timestamp(), 0, 0)
    assert el > 89
    az, el = geo.sun_position(datetime(2026, 3, 20, 6, 8, tzinfo=timezone.utc).timestamp(), 0, 0)
    assert az == pytest.approx(90, abs=0.5) and abs(el) < 1


def test_declination():
    assert geo.declination(T0, LAT, LON) == pytest.approx(-16.9, abs=0.3)


# ---------------------------------------------------------------- a whole flight
MEDIA = {"width": 3840, "height": 2160, "fps": [30, 1], "duration": 100.0, "created": T0 - 20}


def flight(tmp_path, **kw):
    write_airdata(tmp_path / "log.csv"), write_srt(tmp_path / "v.srt", T0 - 20), write_lidar(tmp_path / "z.csv")
    rec = {"id": "f", "platform": "dji_mavic3", "tz_h": -3, "launch_height_m": 1.5, "heading_ref": "true", "log": {"path": "log.csv", "importer": "airdata"}, "lidar": None,
           "clips": [{"id": "c", "name": "V", "path": "v.mp4", "srt": "v.srt", "media": MEDIA, "anchor": {"media_s": 0.0, "utc": T0 - 20}}], **kw}
    return Flight(rec, lambda p: tmp_path / p)


def test_pose_and_position(tmp_path):
    f = flight(tmp_path)
    c = f.rec["clips"][0]
    assert not f.pose(c, 10.0)["position"]                       # filmed before the log starts
    p = f.pose(c, 95.0)                                          # 75 s into the flight, looking straight down
    la, lo, h, hd, _ = (float(x) for x in fly(75))
    assert geo.to_local(p["lat"], p["lon"], la, lo) == pytest.approx((0, 0), abs=0.6)
    assert p["height"] == pytest.approx(h + 1.5, abs=0.1) and p["heading"] == pytest.approx(hd, abs=0.5)
    mid = f.locate(c, 95.0, [[1920, 1080]])[0]
    assert (mid["east"], mid["north"]) == pytest.approx((0, 0), abs=1e-6)


def test_magnetic_heading_is_corrected(tmp_path):
    a, b = flight(tmp_path), flight(tmp_path, heading_ref="magnetic")
    d = a.pose(a.rec["clips"][0], 95)["heading"] - b.pose(b.rec["clips"][0], 95)["heading"]
    assert d % 360 == pytest.approx(16.9, abs=0.3)


def test_lidar_corrects_the_barometer(tmp_path):
    f = flight(tmp_path, lidar={"path": "z.csv", "importer": "lidar_box"})
    assert f.height_source == "lidar" and f.laser["median"] == pytest.approx(2.0, abs=0.1)
    assert float(f.height_at(T0 + 75)) == pytest.approx(float(fly(75)[2]) + 2.0, abs=0.2)
    f = flight(tmp_path, lidar={"path": "z.csv", "importer": "lidar_box"}, height_source="barometer")
    assert float(f.height_at(T0 + 75)) == pytest.approx(float(fly(75)[2]) + 1.5, abs=0.1)


def test_unknown_launch_height_is_said_to_be_assumed(tmp_path):
    assert flight(tmp_path, launch_height_m=None).summary()["height"]["launch_assumed"]


# ---------------------------------------------------------------- the name
def test_the_name_is_written_once():
    """Renaming the program must stay a change to app/branding.py."""
    from app.branding import NAME, SLUG
    root = Path(__file__).parent.parent
    files = [p for p in (root / "app").rglob("*") if p.suffix in (".py", ".js", ".html", ".css", ".json", ".svg") and "vendor" not in p.parts]
    files += [root / "Start (Mac).command", root / "Start (Windows).bat", root / "pyproject.toml", root / "requirements.txt"]
    found = [p.name for p in files if p.name != "branding.py" and re.search(rf"\b({re.escape(NAME)}|{re.escape(SLUG)})\b", p.read_text(encoding="utf-8"))]
    assert not found


def test_saved_files_survive_damage(tmp_path):
    """A JSON file is written whole or not at all, keeps its last good version, and a damaged one is set aside (never
    lost) while the good copy is used, with a notice."""
    from app import config
    f = tmp_path / "annotations" / "f1.json"
    config.write_json(f, {"n": 1})
    config.write_json(f, {"n": 2})
    assert config.read_json(f) == {"n": 2} and json.loads((f.parent / ".f1.json.bak").read_text()) == {"n": 1}
    assert not [p for p in f.parent.iterdir() if p.suffix == ".tmp"]
    f.write_text('{"n": 3, "half wr')                                         # a power cut during a save
    config.NOTICES.clear()
    assert config.read_json(f, None, "The annotations") == {"n": 1}
    aside = [p for p in f.parent.iterdir() if ".damaged-" in p.name]
    assert len(aside) == 1 and aside[0].read_text().startswith('{"n": 3') and "copy from the save before" in config.NOTICES[0]
    assert not f.exists() and config.read_json(f, "none") == {"n": 1}         # no file (set aside, or a save stopped): the copy
    (f.parent / ".f1.json.bak").unlink()
    assert config.read_json(f, "none") == "none"


def test_a_locked_file_says_so(tmp_path, monkeypatch):
    """On Windows a file open in Excel can't be replaced: a few tries, then a message that says what to do."""
    from app import config
    monkeypatch.setattr(config.time, "sleep", lambda s: None)

    def locked(a, b):
        raise PermissionError(13, "locked")
    monkeypatch.setattr(config.os, "replace", locked)
    with pytest.raises(config.WriteError, match="open in another program"):
        config.write_text(tmp_path / "steps.csv", "a,b\n")
    assert not list(tmp_path.iterdir())


def test_python_versions_and_pinned_requirements_agree():
    """The supported Python versions are written in several places, and the start files install the exact versions in
    requirements.lock, which pins everything requirements.txt asks for."""
    from app import PYTHON_TESTED, python_supported
    root = Path(__file__).parents[1]
    lo, hi = (".".join(map(str, v)) for v in PYTHON_TESTED)
    pyproject = (root / "pyproject.toml").read_text()
    assert f'requires-python = ">={lo},<3.{PYTHON_TESTED[1][1] + 1}"' in pyproject
    for f in ("Start (Mac).command", "Start (Windows).bat"):
        s = (root / f).read_text()
        assert f"({lo.replace('.', ', ')}) <= v[:2] <= ({hi.replace('.', ', ')})" in s and f"Python {lo} to {hi}" in s, f
        assert "-r requirements.lock" in s and "requirements.txt" not in s, f
    assert f"Python {lo} to {hi}" in (root / "README.md").read_text()
    lock = (root / "requirements.lock").read_text()
    for line in (root / "requirements.txt").read_text().splitlines():
        name = re.split(r"[<>=;\s#]", line.strip())[0].lower()
        if name:
            assert re.search(rf"^{re.escape(name)}==", lock, re.M), name
    assert "--hash=sha256:" in lock
    assert python_supported((3, 12, 1, "final", 0)) and not python_supported((3, 99, 0, "final", 0))


def test_the_computers_dialogs_can_be_turned_off(monkeypatch):
    from app import native
    monkeypatch.setenv("APP_NATIVE_DIALOGS", "0")
    for call in (lambda: native.choose_folder(None), lambda: native.choose_save(None, "a.csv")):
        try:
            call()
            raise AssertionError("a dialog was opened")
        except native.Unavailable:
            pass


def test_the_guide_and_changelog_are_served_and_their_links_go_somewhere():
    """Settings › Guide and About's changelog read the program's own files; every link to a heading in the guide has one
    (headings get ids as guide.js's slug makes them)."""
    import asyncio
    from aiohttp.test_utils import TestClient, TestServer
    from app.server import App
    root = Path(__file__).parent.parent

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            g = await c.get("/api/guide")
            assert g.status == 200 and g.content_type == "text/markdown"
            assert (await g.text()) == (root / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
            assert (await (await c.get("/api/changelog")).text()).startswith("# Changelog")
            assert (await c.get("/api/other")).status == 404
    asyncio.run(go())

    def slug(s):
        s = re.sub(r"[*`]", "", s.lower())
        return re.sub(r"\s+", "-", re.sub(r"[^\w\s-]", "", s).strip())
    guide = (root / "docs" / "USER_GUIDE.md").read_text(encoding="utf-8")
    heads = {slug(m) for m in re.findall(r"^#{1,4}\s+(.*)$", guide, re.M)}
    links = re.findall(r"\]\(#([^)]+)\)", guide)
    assert links and not [x for x in links if x not in heads]
    # the guide names every tab the program has
    tabs = re.findall(r"\['([A-Z][\w ]+)', ", (root / "app" / "web" / "js" / "app.js").read_text(encoding="utf-8").split("const TABS")[1].split("};")[0])
    assert "Guide" in tabs and not [t for t in tabs if t not in guide]


def test_the_desktop_icon(tmp_path, monkeypatch):
    """The start files make a double-clickable icon once (Mac: an app in Applications and a link on the Desktop; Linux: a
    menu entry and one on the Desktop), with the program's icon, opening the start file in a window."""
    import plistlib
    from app import branding, shortcut
    root = Path(__file__).parent.parent
    for f in ("app.icns", "app.ico", "app.png", "icon.svg"):
        assert (root / "app" / "web" / "img" / f).stat().st_size > 1000, f
    apps, desk = tmp_path / "Applications", tmp_path / "Desktop"
    apps.mkdir(); desk.mkdir()
    made = shortcut.install_mac(apps, desk)
    app = apps / f"{branding.NAME}.app"
    info = plistlib.loads((app / "Contents" / "Info.plist").read_bytes())
    assert info["CFBundleExecutable"] == branding.NAME and info["CFBundleIdentifier"] == shortcut.BUNDLE_ID
    assert (app / "Contents" / "Resources" / f"{branding.NAME}.icns").read_bytes() == (root / "app" / "web" / "img" / "app.icns").read_bytes()
    exe = (app / "Contents" / "MacOS" / branding.NAME)
    assert os.access(exe, os.X_OK) and "Start (Mac).command" in exe.read_text() and "open -a Terminal" in exe.read_text()
    assert made == [app, desk / branding.NAME] and (desk / branding.NAME).resolve() == app.resolve()
    shortcut.install_mac(apps, desk)                     # again: replaced, not doubled
    assert len(list(apps.iterdir())) == 1
    entries = shortcut.install_linux(tmp_path / "menu", desk)
    text = entries[0].read_text()
    assert f"Name={branding.NAME}" in text and "app.png" in text and "Terminal=true" in text and entries[1].parent == desk
    # the start files make it, once
    for f in ("Start (Mac).command", "Start (Windows).bat"):
        assert "--install-shortcut --if-needed" in (root / f).read_text(), f
    monkeypatch.setattr(shortcut, "MARKER", tmp_path / "marker.txt")
    monkeypatch.setattr(sys, "platform", "linux")
    assert not shortcut.installed()
    shortcut.MARKER.write_text(str(shortcut.ROOT))                    # made for this folder, but another icon: made again
    assert not shortcut.installed()
    shortcut.MARKER.write_text(shortcut._made_for())
    assert shortcut.installed() and shortcut.main(if_needed=True) == 0


def test_a_closed_frame_source_opens_again(tmp_path, make_video):
    """The pool closes the oldest video to keep few open; a request that still has it reads it again, not an error."""
    from app import media
    v = make_video(tmp_path / "a.mp4", n=30, fps=30, size=(320, 180))
    s = media.FrameSource(v)
    s.image(3)
    s.close()
    assert s.image(10)[:2] == b"\xff\xd8" and s.closed is False
    s.close()
    s.close()                              # twice is fine


def test_playback_copies_keep_the_originals_color(tmp_path, make_video):
    """A playback copy carries its original's color tags (or HD's where it has none), for players that would guess."""
    import threading
    import av
    from app import media
    src = make_video(tmp_path / "a.mp4", n=30, size=(320, 180))
    new = tmp_path / "new.mp4"
    media.make_proxy(src, new, lambda x: None, threading.Event(), width=160)
    with av.open(str(new)) as c:
        f = next(c.decode(video=0))
        assert (int(f.color_range), int(f.colorspace), int(f.color_primaries), int(f.color_trc)) == (1, 1, 1, 1)


def test_videos_are_sent_in_pieces(tmp_path):
    """A video is sent as the ranges the browser asks for, at most PIECE bytes each, so a clip over 2 GB plays on Windows
    (which can't send more than 2 GB at once); the start, the middle, the end, a suffix, past the end, and no range."""
    import asyncio
    from aiohttp import web as W
    from aiohttp.test_utils import TestClient, TestServer
    from app.server import PIECE, send_pieces
    big = tmp_path / "big.mp4"
    with open(big, "wb") as fh:                          # 4.2 GB, sparse: no room taken
        fh.seek(4_200_000_000 - 4)
        fh.write(b"tail")
    size = big.stat().st_size

    async def run(f, *a):
        return await asyncio.get_running_loop().run_in_executor(None, f, *a)

    async def go():
        async def v(req):
            return await send_pieces(req, big, "video/mp4", run)
        app = W.Application()
        app.router.add_get("/v", v)
        async with TestClient(TestServer(app)) as c:
            r = await c.get("/v", headers={"Range": "bytes=0-"})
            assert r.status == 206 and r.headers["Content-Range"] == f"bytes 0-{PIECE - 1}/{size}" and len(await r.read()) == PIECE
            r = await c.get("/v", headers={"Range": "bytes=3000000000-3000000099"})
            assert r.status == 206 and r.headers["Content-Range"] == f"bytes 3000000000-3000000099/{size}" and len(await r.read()) == 100
            r = await c.get("/v", headers={"Range": f"bytes={size - 10}-"})
            assert (await r.read()).endswith(b"tail") and r.headers["Content-Range"] == f"bytes {size - 10}-{size - 1}/{size}"
            r = await c.get("/v", headers={"Range": "bytes=-4"})
            assert await r.read() == b"tail"
            assert (await c.get("/v", headers={"Range": f"bytes={size}-"})).status == 416
            small = tmp_path / "small.mp4"
            small.write_bytes(b"x" * 1000)
            async def s_(req):
                return await send_pieces(req, small, "video/mp4", run)
            app2 = W.Application()
            app2.router.add_get("/s", s_)
        async with TestClient(TestServer(app2)) as c2:
            r = await c2.get("/s")
            assert r.status == 200 and len(await r.read()) == 1000 and r.headers["Accept-Ranges"] == "bytes"
    asyncio.run(go())


def _flight_and_box(wander_m=0.0, late=0.0, seed=0):
    """A 600 s log (10 Hz) and a lidar box's 1 Hz track of the same flight, its GPS `late` seconds behind the log's clock
    and wandering slowly by about `wander_m`."""
    t = np.arange(0, 600, 0.1)
    la, lo, h, *_ = fly(t)
    log = {"t": T0 + t, "lat": la, "lon": lo, "height": h}
    s = np.arange(-20, 620, 1.0)
    bla, blo, *_ = fly(np.clip(s - late, 0, 599.9))
    drift = wander_m * np.column_stack([np.sin(s / 97 + seed), np.cos(s / 131 + seed)])     # slow wander, in metres
    box = {"t": T0 + s, "lat": bla + drift[:, 0] / 111_000, "lon": blo + drift[:, 1] / 75_000}
    return log, box


def test_lidar_with_wandering_gps_matches_roughly():
    """The box's GPS wandering 20-40 m still gives its time (all the heights need), counted as good to about 2 s."""
    log, box = _flight_and_box(wander_m=20, late=1.0, seed=1)
    got = timesync.match_lidar_to_log(box, log)
    assert got and abs(got["utc_minus_log_s"] - 1.0) < 1 and 15 < got["position_error_m"] <= 40 and got["sigma_s"] == 2.0
    log2, box2 = _flight_and_box(late=1.0)
    good = timesync.match_lidar_to_log(box2, log2)
    assert good["sigma_s"] == timesync.LIDAR_SIGMA and good["position_error_m"] < 15
    r = timesync.resolve([], None, got)
    assert r["log"]["sigma_s"] == 2.0 and "about 2 s" in r["log"]["how"]


def test_lidar_isnt_matched_on_a_sliver_of_overlap():
    """A time that overlaps only the drone sitting on the deck fits well and means nothing: each time tried must cover at
    least half as much of the flight as the best-covering one. Here the box's flight part is nothing like the log's
    (no true match), and its file ends with the log's, so far-off times overlap only deck time."""
    t = np.arange(0, 300, 0.1)
    deck = (t < 120) | (t > 180)
    la, lo, h, *_ = fly(t)
    log = {"t": T0 + t, "lat": np.where(deck, LAT, la), "lon": np.where(deck, LON, lo), "height": np.where(deck, 0, h)}
    s = np.arange(0, 300, 1.0)
    away = (s >= 120) & (s <= 180)
    box = {"t": T0 + s, "lat": np.where(away, LAT + 3e-3 * np.sin(s / 7), LAT), "lon": np.where(away, LON + 3e-3 * np.cos(s / 11), LON)}
    assert timesync.match_lidar_to_log(box, log) is None


def test_lidar_tilt_from_the_aircraft_or_the_box():
    """A box fixed to the drone reads a slant range; the drone's own pitch and roll turn it into a height. The box's own
    tilt reading, shaken by the motors (20-45 degrees with the drone near level), pulls the heights down; it's still
    there to choose (as CollatriX uses it), and used when the log has no attitude for the drone."""
    from app.flight import lidar_heights
    t = np.arange(0, 300, 0.1)
    log = {"t": T0 + t, "height": np.full_like(t, 38.0), "aircraft_pitch": np.full_like(t, 5.0), "aircraft_roll": np.full_like(t, 3.0)}
    s = np.arange(5, 295, 1.0)
    rng = np.random.default_rng(2)
    true_h = 38.0 + 2.5                                          # launch 2.5 m above the water
    slant = true_h / (np.cos(np.radians(5)) * np.cos(np.radians(3)))
    box = {"t": T0 + s, "range_m": np.full_like(s, slant) + rng.normal(0, 0.1, len(s)), "tilt": rng.uniform(10, 42, len(s)),
           "valid": np.ones(len(s), bool)}
    got = lidar_heights(log, box, 0.0)
    assert got["tilt"] == "aircraft" and got["median"] == pytest.approx(2.5, abs=0.05) and got["tilt_median_deg"] == pytest.approx(5.8, abs=0.2)
    shaken = lidar_heights(log, box, 0.0, "box")
    assert shaken["tilt"] == "box" and shaken["median"] < 0            # cos(10-42 degrees) takes metres off every reading
    bare = lidar_heights({k: v for k, v in log.items() if not k.startswith("aircraft")}, box, 0.0)
    assert bare["tilt"] == "box"
