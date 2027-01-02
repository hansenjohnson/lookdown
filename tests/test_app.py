"""Video reading, projects and the server."""
import asyncio
import io
import json
import os
import shutil
from pathlib import Path

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import T0, write_airdata, write_lidar, write_srt
from PIL import Image

from app import media
from app.project import Project, ProjectError
from app.server import App

H = {"X-App": "1"}


def level(jpg):
    """The frame number shown by the test picture's ten bars."""
    a = np.asarray(Image.open(io.BytesIO(jpg)).convert("L"))
    w = a.shape[1] / 10
    return sum(1 << b for b in range(10) if a[a.shape[0] // 2, int((b + 0.5) * w)] > 128)


@pytest.mark.parametrize("name,bf", [("a.mp4", 0), ("a.mp4", 3), ("a.MOV", 2)])
def test_every_frame_is_the_right_one(tmp_path, make_video, name, bf):
    f = media.FrameSource(make_video(tmp_path / name, bframes=bf))
    assert len(f) == 90
    for n in (0, 1, 2, 60, 61, 24, 25, 26, 89, 50, 3):            # forwards, backwards and across key frames
        assert level(f.image(n)) == n
        assert f.time_of(n) == pytest.approx(n / 30, abs=1e-4)
        assert f.frame_at(f.time_of(n)) == n and f.frame_at(f.time_of(n) + 0.02) == n


def test_playback_copy_lines_up(tmp_path, make_video):
    src, out = make_video(tmp_path / "a.mp4", size=(2560, 1440), n=40), tmp_path / "p.mp4"
    import threading
    seen = []
    media.make_proxy(src, out, seen.append, threading.Event())
    a, b = media.FrameSource(src), media.FrameSource(out)
    assert len(a) == len(b) and b.s.codec_context.width == 1280 and seen[-1] == 1.0
    assert all(abs(a.time_of(n) - b.time_of(n)) < 1e-3 and level(b.image(n)) == n for n in (0, 7, 31, 39))


def test_unfinished_copy_is_explained(tmp_path, make_video):
    p = make_video(tmp_path / "a.mp4")
    p.write_bytes(p.read_bytes()[:3000])
    with pytest.raises(media.MediaProblem, match="copying"):
        media.probe(p)


@pytest.fixture
def data(tmp_path, make_video):
    d = tmp_path / "drive" / "data"
    make_video(d / "2026-08-14" / "1B" / "DJI_1.MP4", n=300, fps=30)
    write_srt(d / "2026-08-14" / "1B" / "DJI_1.SRT", T0 - 10, seconds=100)
    make_video(d / "2026-07-04" / "1P" / "DJI_2.MOV", n=60, created="2026-07-04T09:49:35.000000Z")   # local UTC-3, labeled Z
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    july = T0 - 41 * 86400 - 7 * 3600 - 52 * 60           # 2026-07-04 12:50:00
    write_airdata(d / "logs" / "Jul-4th-2026-08-50AM-Flight-Airdata.csv", start=july)
    write_lidar(d / "logs" / "LOG_0000.CSV", start=july)
    return d


def test_scan_matches_files_by_time(tmp_path, data):
    p = Project.create(tmp_path / "proj", "Test", data)
    r = p.scan()
    by = {f["name"]: f for f in r["flights"]}
    b, q = by["2026-08-14 1B"], by["2026-07-04 1P"]
    assert "Aug-14" in b["log"]["path"] and b["lidar"] is None and b["tz_h"] == -3 and b["platform"] == "dji_mavic3" and b["clips"][0]["srt"]
    assert "Jul-4" in q["log"]["path"] and "LOG_0000" in q["lidar"]["path"] and q["platform"] == "dji_inspire2_x5s_25mm"
    assert q["created_is_local"] and q["tz_h"] == -3
    p.add_flights(r["flights"])
    assert p.scan()["flights"] == []                                # nothing is offered twice


def test_srt_finds_the_log_without_a_creation_time(tmp_path, make_video):
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_9.MP4", n=60, created=None)
    write_srt(d / "1B" / "DJI_9.SRT", T0 + 20, seconds=2)
    write_airdata(d / "logs" / "flight.csv")
    f = Project.create(tmp_path / "proj", "T", d).scan()["flights"][0]
    assert f["log"] and f["tz_h"] == -3 and not f["created_is_local"]


def test_half_an_hour_cant_slide_clips_into_the_wrong_log():
    """Clips from 12:00 local (UTC-3) partly overlap their own log; another flight's log, half an hour on, would cover them all."""
    from app.project import match_log
    local = 1786708800.0                          # the camera's local clock, written as if UTC
    clip = {"media": {"created": local, "duration": 600.0}}
    own = {"path": "a.csv", "importer": "airdata", "start": local + 3 * 3600 + 240, "end": local + 3 * 3600 + 1500, "local_offset_h": -3.0}
    other = {"path": "b.csv", "importer": "airdata", "start": local + 3.5 * 3600 - 60, "end": local + 3.5 * 3600 + 900, "local_offset_h": -3.0}
    got = match_log([clip], [other, own])
    assert got["log"]["path"] == "a.csv" and got["zone"] == -3.0 and got["note"] is None
    # a log with no zone of its own: the whole hour wins, and the half-hour fit is no rival
    for g in (own, other):
        g["local_offset_h"] = None
    got = match_log([clip], [other, own])
    assert got["log"]["path"] == "a.csv" and got["zone"] == -3.0


def test_gps_in_the_srt_settles_the_log():
    from app.project import match_log
    s0 = 1786708800.0
    track = [[t, 44.0 + t / 1e5, -63.0] for t in range(0, 300, 10)]
    clip = {"media": {"created": None, "duration": 300.0}, "_srt_start": s0, "_track": track}
    good = {"path": "a.csv", "importer": "airdata", "start": s0 + 3 * 3600 - 100, "end": s0 + 3 * 3600 + 500, "local_offset_h": None,
            "track": [[s0 + 3 * 3600 + t, 44.0 + t / 1e5, -63.0] for t in range(-100, 500, 10)]}
    bad = {"path": "b.csv", "importer": "airdata", "start": s0 + 3.5 * 3600 - 100, "end": s0 + 3.5 * 3600 + 500, "local_offset_h": None,
           "track": [[s0 + 3.5 * 3600 + t, 45.0, -64.0] for t in range(-100, 500, 10)]}
    got = match_log([clip], [bad, good])
    assert got["log"]["path"] == "a.csv" and got["zone"] == -3.0 and got["note"] is None


def test_finding_flights_remembers_what_it_read(tmp_path, data):
    p = Project.create(tmp_path / "proj", "Test", data)
    seen = []
    p.scan(progress=lambda d, n: seen.append(n))
    assert seen[0] == 6 and (p.folder / "cache" / "files.json").is_file()       # 2 videos, 1 SRT, 2 logs and a lidar log, read once
    seen.clear()
    r = p.scan(progress=lambda d, n: seen.append(n))
    assert seen == [0] and len(r["flights"]) == 2                               # nothing read again
    assert [f["folder"] for f in p.scan("2026-08-14")["flights"]] == ["2026-08-14/1B"]     # one folder


def test_ignored_folders_and_unique_names(tmp_path, data):
    p = Project.create(tmp_path / "proj", "Test", data)
    p.set_ignored(["2026-07-04/1P"])
    r = p.scan()
    assert {f["folder"]: f["ignored"] for f in r["flights"]} == {"2026-07-04/1P": True, "2026-08-14/1B": False}
    two = [dict(f, name="Same") for f in r["flights"]]
    with pytest.raises(ProjectError, match="different"):
        p.add_flights(two)
    p.add_flights([r["flights"][0]])
    with pytest.raises(ProjectError, match="different"):
        p.add_flights([dict(r["flights"][1], name=r["flights"][0]["name"].upper())])
    again = p.scan()["flights"]                     # a suggested name never repeats one in the project
    assert again[0]["name"] != p.data["flights"][0]["name"]


def test_log_and_lidar_can_be_changed(tmp_path, data):
    p = Project.create(tmp_path / "proj", "Test", data)
    p.add_flights([f for f in p.scan()["flights"] if f["folder"].endswith("1P")])
    fid = p.data["flights"][0]["id"]
    got = p.files_for(fid)
    assert got["logs"][0]["path"].endswith("Jul-4th-2026-08-50AM-Flight-Airdata.csv")          # the clip only films the clock before take-off: nearest first
    assert got["lidars"][0]["path"].endswith("LOG_0000.CSV")
    p.update_flight(fid, {"log_nudge_s": 2.0})
    p.record(fid)["motion"] = {"ok": True}
    p.update_flight(fid, {"log": "logs/Aug-14th-2026-05-42PM-Flight-Airdata.csv", "lidar": None})
    r = p.record(fid)
    assert r["log"]["importer"] == "airdata" and r["lidar"] is None and r["motion"] is None and r["log_nudge_s"] == 0
    with pytest.raises(ProjectError, match="flight log"):
        p.update_flight(fid, {"log": "logs/LOG_0000.CSV"})
    with pytest.raises(ProjectError, match="outside"):
        p.update_flight(fid, {"lidar": "../x.csv"})


def test_project_moves_with_the_drive(tmp_path, data):
    p = Project.new("Test", data)
    p.add_flights(p.scan()["flights"])
    shutil.move(tmp_path / "drive", tmp_path / "renamed")
    q = Project.load(p.folder)
    assert not q.root.is_dir()                                      # the drive has another name: say where it is now
    q.set_root(tmp_path / "renamed" / "data")
    c = q.data["flights"][0]["clips"][0]
    assert q.path(c["path"]).is_file() and q.scan()["flights"] == []       # the catalog follows
    assert "name" in q.data and "lookdown" not in json.dumps(q.data).lower()     # the program's name isn't in the file
    assert "data_root" not in q.data


def test_a_project_kept_on_the_drive_finds_it_moved(tmp_path, data):
    p = Project.create(tmp_path / "drive" / "proj", "Test", data)
    p.add_flights(p.scan()["flights"])
    shutil.move(tmp_path / "drive", tmp_path / "renamed")
    q = Project.load(tmp_path / "renamed" / "proj")
    assert q.path(q.data["flights"][0]["clips"][0]["path"]).is_file()       # by the path relative to the project


def test_paths_stay_inside_the_data_folder(tmp_path, data):
    p = Project.create(tmp_path / "proj", "Test", data)
    for bad in ("../x", "/etc/passwd", "a/../../x"):
        with pytest.raises(ProjectError):
            p.path(bad)


def test_server(tmp_path, data):
    async def go():
        app = App()
        async with TestClient(TestServer(app.build())) as c:
            async def post(path, body, method="POST"):
                r = await c.request(method, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            assert (await c.post("/api/project/close", json={}, headers={"X-App": "0"})).status == 403                        # no header
            assert (await c.get("/api/state", headers={"Host": "evil.example"})).status == 403
            assert (await c.get("/api/state", headers={"Origin": "https://evil.example"})).status == 403
            assert (await c.get("/")).status == 200
            s, r = await post("project/new", {"name": "My: test", "data_root": str(data)})
            home = tmp_path / "settings" / "projects" / "My_ test"
            assert s == 200 and (home / "project.json").is_file() and r["project"]["folder"] == str(home)
            assert str(data) not in (home / "project.json").read_text()                       # the data folder is this computer's
            s, err = await post("project/new", {"name": "Other", "data_root": str(data)})
            assert s == 400 and "Close the project" in err["error"]                          # only with no project open
            await post("project/close", {})
            assert (await post("project/new", {"name": "my: TEST", "data_root": str(data)}))[0] == 400    # names are different
            s, r = await post("project/open", {"folder": str(home)})
            assert r["projects"][0]["name"] == "My: test" and not r["projects"][0]["elsewhere"]
            assert (await post("log", {"message": "TypeError: x is undefined", "stack": "at f (app.js:1:2)"}))[0] == 200     # errors in the page
            _, found = await post("scan", {})
            s, st = await post("flights", {"flights": found["flights"]})
            f = next(x for x in st["project"]["flights"] if "1B" in x["name"])
            cid = f["clips"][0]["id"]
            r = await c.get(f"/api/clip/{cid}/frame.jpg?t=2.0")
            assert r.headers["X-Frame"] == "60" and level(await r.read()) == 60
            r = await c.get(f"/api/clip/{cid}/frame.png?t=2.0")                      # lossless, for measuring: the same frame
            body = await r.read()
            assert r.content_type == "image/png" and body[:4] == b"\x89PNG" and r.headers["X-Frame"] == "60" and level(body) == 60
            assert (await (await c.get(f"/api/clip/{cid}/step?t=2.0&by=-1")).json())["frame"] == 59
            r = await c.get(f"/api/clip/{cid}/video", headers={"Range": "bytes=0-99"})
            assert r.status == 206 and r.content_type == "video/mp4"

            s, st = await post(f"clip/{cid}/anchor", {"t": 1.0, "reading": "5:41:51 PM"})              # clip starts 20:41:50
            sync = next(x for x in st["project"]["flights"] if x["id"] == f["id"])["resolved"]["sync"]
            assert s == 200 and sync["clips"][cid]["utc0"] == pytest.approx(T0 - 10) and sync["log"]["level"] == "good"
            s, r = await post(f"clip/{cid}/anchor", {"t": 1.0, "reading": "nonsense"})
            assert s == 400 and "Type the time" in r["error"]

            text = await (await c.get(f"/api/flight/{f['id']}/frames.csv")).text()
            rows = [x.split(",") for x in text.strip().split("\n")]
            assert rows[1][0] == "2026-08-14T20:41:50.000Z" and rows[1][1].startswith("2026-08-14 17:41:50")
            assert all(r[0].endswith('.000Z') for r in rows[1:]) and len({len(r) for r in rows}) == 1
            s, r = await post(f"flight/{f['id']}", {"launch_height_m": -3}, "PATCH")
            assert s == 400
            s, r = await post(f"flight/{f['id']}", {"clips": []}, "PATCH")
            assert s == 400
            assert (await (await c.get(f"/api/flight/{f['id']}/series")).json())["utc"]
    asyncio.run(go())


def test_settings_about_and_cache(tmp_path):
    async def go():
        async with TestClient(TestServer(App().build())) as c:
            r = await c.put("/api/settings", json={"ui": {"sizes": {"right": 400}, "feeds": {"speed": True}}}, headers=H)
            assert (await r.json())["ui"]["sizes"]["right"] == 400
            r = await c.put("/api/settings", json={"ui": "nope"}, headers=H)
            assert r.status == 400
            st = await (await c.get("/api/state")).json()
            assert st["settings"]["ui"]["feeds"]["speed"] is True
            a = await (await c.get("/api/about")).json()
            assert a["packages"]["av"] and a["python"]
            from app import config
            d = config.cache_dir() / "playback"
            d.mkdir(exist_ok=True)
            (d / "x.mp4").write_bytes(b"123")
            a = await (await c.post("/api/cache/clear", json={}, headers=H)).json()
            assert a["cache_files"] == 0 and not (d / "x.mp4").exists()
    asyncio.run(go())


def test_editing_one_flight_keeps_the_others_worked_out(tmp_path, data):
    p = Project.new("T", data)
    p.add_flights(p.scan()["flights"])
    a, b = (f["id"] for f in p.data["flights"])
    fa, fb = p.flight(a), p.flight(b)
    p.update_flight(a, {"tz_h": -2})
    assert p.flight(b) is fb and p.flight(a) is not fa and p.flight(a).rec["tz_h"] == -2
    p.record(b)["clips"][0]["anchor"] = None              # a change made in place is seen too
    p.record(b)["log_nudge_s"] = 1.5
    assert p.flight(b) is not fb


def test_a_clip_taken_out_and_found_again(tmp_path, data, make_video):
    make_video(data / "2026-08-14" / "1B" / "DJI_0.MP4", n=60, created="2026-08-13T20:41:00.000000Z")      # a day early: copied in by mistake
    p = Project.new("T", data)
    f = next(x for x in p.scan()["flights"] if x["folder"].endswith("1B"))
    assert "DJI_0 is 24 hours from the other clips" in f["match_note"]
    p.add_flights([f])
    fid = p.data["flights"][0]["id"]
    bad = next(c for c in p.record(fid)["clips"] if c["name"] == "DJI_0")
    p.remove_clip(fid, bad["id"])
    assert [c["name"] for c in p.record(fid)["clips"]] == ["DJI_1"]
    with pytest.raises(ProjectError, match="only clip"):
        p.remove_clip(fid, p.record(fid)["clips"][0]["id"])
    got = p.rematch(fid)
    assert got["log"]["path"].endswith("Aug-14th-2026-05-42PM-Flight-Airdata.csv") and got["tz_h"] == -3 and "hours from" not in (got["match_note"] or "")
    assert p.reload_flight(fid) == {"added": ["DJI_0"], "changed": [], "missing": []}     # it can be had back
    assert {c["name"] for c in p.record(fid)["clips"]} == {"DJI_0", "DJI_1"}
    p.remove_clip(fid, next(c for c in p.record(fid)["clips"] if c["name"] == "DJI_0")["id"])
    make_video(data / "2026-08-14" / "1B" / "DJI_1.MP4", n=330, fps=30)                                    # the file changed
    assert p.reload_flight(fid) == {"added": ["DJI_0"], "changed": ["DJI_1"], "missing": []}
    assert p.record(fid)["clips"][-1]["media"]["frames"] == 330 or any(c["media"]["frames"] == 330 for c in p.record(fid)["clips"])


def test_the_x5s_share_of_width_follows_the_frame_rate(tmp_path, data):
    p = Project.new("T", data)
    p.add_flights([dict(f, platform="dji_inspire2_x5s_25mm") for f in p.scan()["flights"]])
    fid = p.data["flights"][0]["id"]
    rec = p.record(fid)
    c = rec["clips"][0]
    for fps, used in (([30000, 1001], 1.0), ([60000, 1001], 0.7273), ([24, 1], 1.0), ([50, 1], 0.7273)):
        c["media"]["fps"] = fps
        assert p.flight(fid).lens(c)["used_width"] == used
    full = p.flight(fid).camera(c).f
    p.update_flight(fid, {"camera": {"used_width": 0.9}})                 # set for the flight: every clip, whatever its rate
    assert p.flight(fid).lens(c)["used_width"] == 0.9 and "used_width_by_fps" not in p.flight(fid).lens(c)
    p.update_flight(fid, {"camera": {"focal_mm": 25.5}})                  # another value changed: the share stays by frame rate
    assert p.flight(fid).lens(c)["used_width"] == 0.7273 and p.flight(fid).camera(c).f == pytest.approx(full * 25.5 / 25)
    mavic = {**c, "media": {**c["media"], "fps": [30000, 1001]}}
    p.update_flight(fid, {"platform": "dji_mavic3", "camera": None})
    assert p.flight(fid).lens(mavic)["used_width"] == 1.0


def test_frames_and_clips_as_shown(tmp_path, data):
    """A saved frame is the original's, with the page's drawing over it and the camera in its metadata; a clip has
    exactly the frames asked for, the drawing where it was sent, and a subtitle file at most every 0.5 s."""
    marked = Image.new("RGBA", (320, 180), (0, 0, 0, 0))
    marked.paste((255, 0, 0, 255), (0, 0, 12, 12))
    buf = io.BytesIO(); marked.save(buf, "PNG"); png = buf.getvalue()

    async def go():
        app = App()
        async with TestClient(TestServer(app.build())) as c:
            async def post(path, body, method="POST"):
                r = await c.request(method, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await post("project/new", {"name": "Clips", "data_root": str(data)})
            _, found = await post("scan", {})
            _, st = await post("flights", {"flights": found["flights"]})
            f = next(x for x in st["project"]["flights"] if "1B" in x["name"])
            cid = f["clips"][0]["id"]
            await post(f"clip/{cid}/anchor", {"t": 1.0, "reading": "5:41:51 PM"})
            save = tmp_path / "chosen"; save.mkdir()
            r = await c.post(f"/api/clip/{cid}/still?t=2.0&picture=" + json.dumps({"brightness": 100}) + "&folder=" + str(save), data=png, headers=H)
            got = await r.json()
            assert Path(got["path"]).parent == save
            img = Image.open(got["path"])
            a = np.asarray(img.convert("RGB"))
            assert r.status == 200 and a[5, 5, 0] > 200 and a[5, 5, 1] < 60 and level(Path(got["path"]).read_bytes()) == 60
            meta = json.loads(Path(got["path"]).with_suffix(".json").read_text())
            assert meta["frame"] == 60 and meta["utc"].startswith("2026-08-14T20:41:52") and meta["annotations_drawn"] and img.getexif()
            s, j = await post(f"flight/{f['id']}/clip", {"segments": [{"clip": cid, "a": 2.0, "b": 3.0}], "overlay": True, "srt": True, "folder": str(save)})
            assert s == 200 and j["count"] == 30 and j["frames"][0]["n"] == 60 and j["frames"][-1]["n"] == 89
            jid = j["job"]
            assert (await c.post(f"/api/job/{jid}/overlay?i=0", data=png, headers=H)).status == 200
            assert (await c.post(f"/api/job/{jid}/overlay?i=1&same=0", data=b"", headers=H)).status == 200
            s, r = await post(f"job/{jid}/go", {})
            for _ in range(300):
                st = await (await c.get(f"/api/job/{jid}")).json()
                if st["done"] or st["error"]:
                    break
                await asyncio.sleep(0.1)
            assert st["done"], st
            assert Path(st["result"]["video"]).parent == save
            out = media.FrameSource(Path(st["result"]["video"]))
            assert len(out) == 30 and level(out.image(0)) == 60 and level(out.image(29)) == 89
            a0, a2 = (np.asarray(Image.open(io.BytesIO(out.image(n))).convert("RGB")) for n in (1, 2))
            assert a0[5, 5, 0] > 180 and a0[5, 5, 1] < 90 and not (a2[5, 5, 0] > 180 and a2[5, 5, 1] < 90)   # drawn on 0 and 1 only
            srt = Path(st["result"]["subtitles"]).read_text()
            assert srt.count(" --> ") == 2 and "00:00:00,500 --> 00:00:01,000" in srt and "20:41:52.5 UTC · 17:41:52.5 local (UTC−3)" in srt and "1B · DJI_1" in srt
    asyncio.run(go())


def test_picture_adjustments_follow_css():
    from app.clips import adjust
    x = np.array([[[0, 128, 255], [10, 20, 30]]], np.uint8)
    assert (adjust(x, {}, True) == x).all() and (adjust(x, {"invert": True}, True) == 255 - x).all()
    assert (adjust(x, {"brightness": 200}, True)[0, 1] == [20, 40, 60]).all()
    assert (adjust(x, {"saturate": 0}, True)[0, 0] == adjust(x, {"saturate": 0}, True)[0, 0][0]).all()       # gray
    assert (adjust(x, {"gamma": 2}, True) == x).all() and (adjust(x, {"gamma": 2}, False) != x).any()        # gamma: paused frames only
    from app.clips import out_size
    assert out_size(3840, 2160, "1080") == (1920, 1080) and out_size(3840, 2160, "full") == (3840, 2160) and out_size(1280, 720, "1080") == (1280, 720)


def test_native_dialogs_as_spyhop(monkeypatch, tmp_path):
    """The computer's own dialogs: AppleScript on a Mac, PowerShell on Windows; a cancel is None; none here raises Unavailable."""
    import subprocess
    from app import native
    ran = []

    def fake(cmd, out="", code=0):
        def run(c, **k):
            ran.append(c)
            return subprocess.CompletedProcess(c, code, stdout=out, stderr="")
        return run
    monkeypatch.setattr(native.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(native.subprocess, "run", fake(None, str(tmp_path) + "/\n"))
    assert native.choose_folder(str(tmp_path / "gone" / "deeper"), 'Save "it" in') == str(tmp_path)
    assert ran[-1][0] == "osascript" and f'POSIX file "{tmp_path}"' in ran[-1][2] and 'Save \\"it\\" in' in ran[-1][2]   # the nearest folder there
    monkeypatch.setattr(native.subprocess, "run", fake(None, "", 1))
    assert native.choose_save(str(tmp_path), "a.mp4") is None                     # cancelled
    monkeypatch.setattr(native.platform, "system", lambda: "Windows")
    monkeypatch.setattr(native.subprocess, "run", fake(None, "C:\\x\\a.csv\r\n"))
    assert native.choose_save(str(tmp_path), "a.csv", "Save the table as") == "C:\\x\\a.csv"
    assert ran[-1][0] == "powershell" and "SaveFileDialog" in ran[-1][-1] and "TopMost" in ran[-1][-1] and "OverwritePrompt" in ran[-1][-1]
    monkeypatch.setattr(native.platform, "system", lambda: "Linux")

    def missing(c, **k):
        raise FileNotFoundError(c[0])
    monkeypatch.setattr(native.subprocess, "run", missing)
    with pytest.raises(native.Unavailable):
        native.choose_folder(None)


def test_one_copy_per_computer(tmp_path, monkeypatch):
    """A second start finds the lock held, and where the first one runs."""
    import subprocess
    import sys
    from app import instance
    monkeypatch.setenv("APP_SETTINGS_DIR", str(tmp_path))
    other = [sys.executable, "-c", "import json; from app import instance; print(json.dumps([instance.acquire(9999), instance.running()]))"]
    env = {**os.environ, "APP_SETTINGS_DIR": str(tmp_path), "PYTHONPATH": str(Path(__file__).parents[1])}
    assert instance.acquire(8771)
    try:
        got = json.loads(subprocess.run(other, capture_output=True, text=True, env=env, check=True).stdout)
        assert got[0] is False and got[1]["port"] == 8771
    finally:
        instance.release()
    assert json.loads(subprocess.run(other, capture_output=True, text=True, env=env, check=True).stdout)[0] is True   # freed when it stops


def test_diagnostics_and_copies_for_reading(tmp_path, data):
    """Save diagnostics: logs, settings and versions, never annotations. Background work reads a copy of the annotations."""
    import zipfile
    from app.annotations import AnnotationError

    async def go():
        app = App()
        async with TestClient(TestServer(app.build())) as c:
            await c.post("/api/project/new", json={"name": "D", "data_root": str(data)}, headers=H)
            s = app.need().store((await (await c.post("/api/flights", json={"flights": (await (await c.post("/api/scan", json={}, headers=H)).json())["flights"]},
                                                      headers=H)).json())["project"]["flights"][0]["id"])
            s.add_animal("A")
            snap = s.frozen()
            s.add_animal("B")
            assert [a["label"] for a in snap.data["animals"]] == ["A"]
            with pytest.raises(AnnotationError):
                snap.save()
            r = await (await c.post("/api/diagnostics", json={"folder": str(tmp_path)}, headers=H)).json()
            assert "path" in r, r
            names = zipfile.ZipFile(r["path"]).namelist()
            assert "system.json" in names and "project/project.json" in names and "project/data_folder.txt" in names
            assert not [n for n in names if "annotations/" in n or n.endswith((".MP4", ".mp4"))]
            info = json.loads(zipfile.ZipFile(r["path"]).read("system.json"))
            assert info["packages"]["aiohttp"] and info["version"]
    asyncio.run(go())


def test_thermal_videos_go_with_their_clips(tmp_path, make_video):
    """A Mavic 3TA films its wide (_V) and thermal (_T) cameras together, and a split screen of both (_S): the thermal
    video joins the clip as its `thermal` (its own id, size and lens, the clip's clock), and the split screen is left out.
    A card copied whole is named by the folders above DCIM."""
    from app.flight import PLATFORMS
    from app.project import pair_views
    root = tmp_path / "data"
    d = root / "2026-08-13-NEA-DR" / "1T" / "DCIM" / "DJI_202608131312_001"
    for s, size in (("V", (384, 216)), ("T", (320, 256)), ("S", (192, 108))):
        make_video(d / f"DJI_20260813132003_0005_{s}.MP4", n=60, size=size)
        write_srt(d / f"DJI_20260813132003_0005_{s}.SRT", T0, seconds=2)
    make_video(d / "DJI_20260813133138_0009_T.MP4", n=30, size=(320, 256))        # a thermal video filmed alone
    write_airdata(root / "logs" / "Aug-13.csv")
    (d.parent.parent / "MISC").mkdir()
    p = Project.create(tmp_path / "proj", "P", root)
    got = p.scan()
    [f] = got["flights"]
    assert f["name"] == "2026-08-13-NEA-DR 1T"
    names = {c["name"]: c for c in f["clips"]}
    assert set(names) == {"DJI_20260813132003_0005_V", "DJI_20260813133138_0009_T"}
    assert names["DJI_20260813132003_0005_V"]["thermal"]["name"] == "DJI_20260813132003_0005_T"
    assert names["DJI_20260813133138_0009_T"]["sensor"] == "thermal"
    assert "M3TA" in PLATFORMS["dji_mavic3ta"]["match"]["encoder"][0] and PLATFORMS["dji_mavic3ta"]["thermal"]["focal_mm"] > 0
    f["platform"] = "dji_mavic3ta"
    p.add_flights([f])
    rec = p.data["flights"][0]
    clip = next(c for c in rec["clips"] if c.get("thermal"))
    F = p.flight(rec["id"])
    th = F.clip(clip["thermal"]["id"])
    assert th["sensor"] == "thermal" and th["view_of"] == clip["id"] and th["media"]["width"] == 320
    assert F.sync["clips"][th["id"]]["utc0"] == F.sync["clips"][clip["id"]]["utc0"]           # the clip's clock
    assert F.lens(th)["focal_mm"] == PLATFORMS["dji_mavic3ta"]["thermal"]["focal_mm"] != F.lens(clip)["focal_mm"]
    assert abs(F.camera(th).f - 320 * 9.09 / 5.12) < 0.5
    assert p.find_clip(th["id"])[1]["path"].endswith("_T.MP4")
    assert len(F.all_clips()) == 3
    # nothing new is offered again, and pairing alone leaves other names as they are
    assert p.scan()["flights"] == []
    assert pair_views([{"name": "DJI_0478"}, {"name": "x_S"}]) == [{"name": "DJI_0478"}, {"name": "x_S"}]


def test_annotating_a_thermal_video(tmp_path, make_video):
    """A measurement or follow step made on the thermal video names it, and is placed with the thermal camera's lens."""
    root = tmp_path / "data"
    d = root / "2026-08-14" / "1T" / "DCIM" / "DJI_202608142041_001"
    make_video(d / "DJI_20260814204150_0001_V.MP4", n=60, size=(384, 216), created="2026-08-14T20:42:30.000000Z")
    make_video(d / "DJI_20260814204150_0001_T.MP4", n=60, size=(320, 256), created="2026-08-14T20:42:30.000000Z")
    write_airdata(root / "logs" / "log.csv")
    p = Project.create(tmp_path / "proj", "P", root)
    [f] = p.scan()["flights"]
    f["platform"] = "dji_mavic3ta"
    p.add_flights([f])
    rec = p.data["flights"][0]
    tid = rec["clips"][0]["thermal"]["id"]

    async def go():
        app = App(); app.project = p
        async with TestClient(TestServer(app.build())) as c:
            await c.put("/api/settings", json={"annotator": "HJ"})
            r = await c.post(f"/api/flight/{rec['id']}/measurements", json={"kind": "calibration", "type": "rod", "clip": tid, "frame": 30, "media_s": 1.0,
                                                                           "pts": [[100, 128], [220, 128]]})
            assert r.status == 200, await r.text()
            m = (await r.json())["measurements"][0]
            assert m["clip"] == tid and m["length_m"], m
            # the same span of pixels measures as the two lenses say (their focal lengths in pixels), not the same
            F = p.flight(rec["id"])
            wc, tc = F.clip(rec["clips"][0]["id"]), F.clip(tid)
            wide = F.locate(wc, 1.0, [[100, 108], [220, 108]])
            w_len = ((wide[0]["east"] - wide[1]["east"]) ** 2 + (wide[0]["north"] - wide[1]["north"]) ** 2) ** 0.5
            assert abs(m["length_m"] / w_len - F.camera(wc).f / F.camera(tc).f) < 0.05
            r = await c.get(f"/api/clip/{tid}/frame.jpg?t=1.0")
            assert r.status == 200 and Image.open(io.BytesIO(await r.read())).size == (320, 256)
            assert (await c.get(f"/api/clip/{tid}/pose?t=1.0")).status == 200
            st = await (await c.get("/api/state")).json()
            th = st["project"]["flights"][0]["clips"][0]["thermal"]
            assert th["play"]["ready"] and th["missing"] is False
            # a markup drawn on the thermal video shows on the RGB video too: its middle on the middle, as the lenses say
            wid = rec["clips"][0]["id"]
            r = await c.post(f"/api/flight/{rec['id']}/markups", json={"shape": "polygon", "clip": tid, "frame": 30, "media_s": 1.0,
                                                                      "pts": [[160, 128], [200, 128], [200, 160]]})
            mk = (await r.json())["markups"][0]
            assert mk["sensor"] == "thermal" and mk["views"][0]["clip"] == wid and mk["views"][0]["sensor"] == "wide"
            v = mk["views"][0]["pts"]
            assert abs(v[0][0] - 192) < 0.01 and abs(v[0][1] - 108) < 0.01
            k = F.camera(wc).f / F.camera(tc).f                   # a thermal pixel is this many wide ones, near the middle
            assert abs((v[1][0] - v[0][0]) - 40 * k) < 0.5
            # aligned from pairs clicked in both videos: the thermal camera turned a degree right
            from app import align
            A = align.matrix(1.0, 0, 0)
            pairs = [[t, list(F.camera(wc).project(A @ F.camera(tc).ray(*t)))] for t in ([60, 60], [260, 70], [160, 200])]
            for t, w in pairs:
                r = await c.post(f"/api/flight/{rec['id']}/thermal-align", json={"clip": wid, "media_s": 1.0, "wide": w, "thermal": t})
                assert r.status == 200, await r.text()
            al = p.record(rec["id"])["thermal_align"]
            assert abs(al["yaw_deg"] - 1.0) < 0.01 and al["rms_px"] < 0.05 and len(al["pairs"]) == 3
            mk = (await (await c.get(f"/api/flight/{rec['id']}/annotations")).json())["markups"][0]
            assert abs(mk["views"][0]["pts"][0][0] - (192 + F.camera(wc).f * np.tan(np.radians(1.0)))) < 0.2
            assert (await c.post(f"/api/flight/{rec['id']}/thermal-align", json={"clip": tid, "wide": [1, 1], "thermal": [1, 1]})).status == 400
            assert (await c.delete(f"/api/flight/{rec['id']}/thermal-align/0")).status == 200
            assert len(p.record(rec["id"])["thermal_align"]["pairs"]) == 2
            assert (await c.delete(f"/api/flight/{rec['id']}/thermal-align")).status == 200
            assert p.record(rec["id"])["thermal_align"] is None
    asyncio.run(go())


def test_checking_for_updates(tmp_path, monkeypatch):
    """About › Check for updates asks GitHub's latest release (here, a stand-in) and compares its version with this one."""
    from aiohttp import web as aweb
    from app import __version__, updates
    assert updates.is_newer("v99.0.0") and not updates.is_newer(__version__) and not updates.is_newer("0.1") and updates.parse_version("v1.2") == (1, 2, 0)
    answer = {"tag_name": "v99.1.0", "name": "Lookdown v99.1.0", "published_at": "2027-01-02T10:00:00Z", "body": "Better things.",
              "html_url": "https://github.com/x/y/releases/tag/v99.1.0"}

    async def go():
        gh = aweb.Application()
        status = {"code": 200}

        async def latest(req):
            return aweb.json_response(answer, status=status["code"])
        gh.router.add_get("/releases/latest", latest)
        async with TestServer(gh) as srv:
            monkeypatch.setenv("APP_UPDATE_API", str(srv.make_url("")).rstrip("/"))
            async with TestClient(TestServer(App().build())) as c:
                r = await (await c.post("/api/updates/check", json={})).json()
                u = r["update"]
                assert u["newer"] and u["latest"] == "99.1.0" and u["current"] == __version__ and u["notes"] == "Better things." and u["url"].endswith("v99.1.0")
                answer["tag_name"] = "v" + __version__
                assert (await (await c.post("/api/updates/check", json={})).json())["update"]["newer"] is False
                status["code"] = 404
                r = await c.post("/api/updates/check", json={})
                assert r.status == 400 and "No release" in (await r.json())["error"]
            monkeypatch.setenv("APP_UPDATE_API", "http://127.0.0.1:9")                          # nothing there: said plainly
            async with TestClient(TestServer(App().build())) as c:
                r = await c.post("/api/updates/check", json={})
                assert r.status == 400 and "Couldn't reach GitHub" in (await r.json())["error"]
    asyncio.run(go())


def test_the_zone_where_the_drone_flew_settles_the_cameras():
    """AirData keeps the zone of the phone that wrote it (here Eastern, UTC-4); the camera's clock was on local time where
    the drone flew (the Gulf of St. Lawrence, Atlantic: UTC-3). In the phone's zone the clips would overlap a later
    flight's log a little; local time puts them in their own log (2025-07-09 5P)."""
    from app.project import match_log
    gulf = (47.572, -64.106)
    logs = [{"path": p, "importer": "airdata", "start": s, "end": e, "local_offset_h": -4.0, "track": [[s, *gulf]]}
            for p, s, e in [("17-00.csv", 1752094811.5, 1752095949.0), ("16-36.csv", 1752093411.2, 1752094259.4),
                            ("16-18.csv", 1752092279.95, 1752093009.45)]]
    clips = [{"media": {"created": c, "duration": d}} for c, d in [(1752081414, 327.6), (1752081743, 327.7), (1752082071, 145.0)]]
    got = match_log(clips, logs)
    assert got["log"]["path"] == "16-18.csv" and got["zone"] == -3.0 and got["note"] is None
    # a camera left on home time (Eastern) that only fits there: still found, with a note to check it
    only = [{**logs[0], "start": 1752081414 + 4 * 3600 - 30, "end": 1752082216 + 4 * 3600 + 30}]
    got = match_log(clips, only)
    assert got["zone"] == -4.0 and "isn't local time where the drone flew (UTC−3)" in got["note"]


def test_clock_readings_follow_a_change_of_the_cameras_zone(tmp_path, data):
    """A filmed GPS clock is read in the camera's zone; when that changes, it's read again from what was typed, and one
    that no longer fits the camera's clock is taken away with a note."""
    p = Project.create(tmp_path / "proj", "T", data)
    p.add_flights(p.scan()["flights"])
    rec = next(f for f in p.data["flights"] if "1P" in f["name"])
    c = rec["clips"][0]
    start = c["media"]["created"] + 3 * 3600                  # 09:49:35 local, UTC-3
    assert rec["tz_h"] == -3 and rec["created_is_local"]
    c["anchor"] = {"media_s": 1.0, "utc": start + 1, "reading": "9:49:36 AM", "tz_h": -3.0}
    p.update_flight(rec["id"], {"tz_h": -4})
    assert c["anchor"]["utc"] == pytest.approx(start + 3600 + 1, abs=0.01) and "read it again" not in (rec.get("match_note") or "")
    c["anchor"] = {"media_s": 1.0, "utc": start + 1, "reading": "9:12:00 AM", "tz_h": -3.0}
    p.update_flight(rec["id"], {"tz_h": -3})
    assert c["anchor"] is None and "read it again in Setup › Sync" in rec["match_note"]
    p.update_flight(rec["id"], {"name": "1P again"})          # other changes leave readings alone


def test_deleting_a_saved_project(tmp_path, data, monkeypatch):
    """Project › Saved › Delete: a project in the projects folder goes to the Trash (with a note of where it was, so the
    file manager can put it back); one opened from another folder only leaves the list; the open one can't be deleted."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "share"))

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def post(path, body):
                r = await c.post("/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await post("project/new", {"name": "Gone", "data_root": str(data)})
            st = await (await c.get("/api/state", headers=H)).json()
            gone = st["project"]["folder"]
            s, r = await post("project/remove", {"folder": gone})
            assert s == 400 and "Close this project" in r["error"]
            await post("project/close", {})
            other = tmp_path / "elsewhere" / "Kept"
            Project.create(other, "Kept", data)
            await post("project/open", {"folder": str(other)})
            await post("project/close", {})
            st = await (await c.get("/api/state", headers=H)).json()
            assert {x["name"] for x in st["projects"]} == {"Gone", "Kept"}
            s, r = await post("project/remove", {"folder": gone})
            assert s == 200 and r["done"] == "trash" and [x["name"] for x in r["state"]["projects"]] == ["Kept"]
            trash = tmp_path / "share" / "Trash"
            assert (trash / "files" / "Gone" / "project.json").is_file() and not Path(gone).exists()
            assert "Path=" in (trash / "info" / "Gone.trashinfo").read_text()
            s, r = await post("project/remove", {"folder": str(other)})
            assert s == 200 and r["done"] == "forgotten" and r["state"]["projects"] == [] and (other / "project.json").is_file()
    asyncio.run(go())


def test_trash_on_a_mac(tmp_path, monkeypatch):
    """On a Mac a folder goes to ~/.Trash, under another name if one of that name is there already."""
    from app import config
    monkeypatch.setattr(config.sys, "platform", "darwin")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    for _ in range(2):
        d = tmp_path / "P"
        (d / "annotations").mkdir(parents=True)
        (d / "project.json").write_text("{}")
        config.to_trash(d)
        assert not d.exists()
    assert sorted(p.name for p in (tmp_path / "home" / ".Trash").iterdir()) == ["P", "P 2"]
