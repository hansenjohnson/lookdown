"""Video reading, projects and the server."""
import asyncio
import io
import json
import shutil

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
        assert level(f.jpeg(n)) == n
        assert f.time_of(n) == pytest.approx(n / 30, abs=1e-4)
        assert f.frame_at(f.time_of(n)) == n and f.frame_at(f.time_of(n) + 0.02) == n


def test_playback_copy_lines_up(tmp_path, make_video):
    src, out = make_video(tmp_path / "a.mp4", size=(2560, 1440), n=40), tmp_path / "p.mp4"
    import threading
    seen = []
    media.make_proxy(src, out, seen.append, threading.Event())
    a, b = media.FrameSource(src), media.FrameSource(out)
    assert len(a) == len(b) and b.s.codec_context.width == 1280 and seen[-1] == 1.0
    assert all(abs(a.time_of(n) - b.time_of(n)) < 1e-3 and level(b.jpeg(n)) == n for n in (0, 7, 31, 39))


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
            assert (await c.post("/api/project/close", json={})).status == 403                        # no header
            assert (await c.get("/api/state", headers={"Host": "evil.example"})).status == 403
            assert (await c.get("/api/state", headers={"Origin": "https://evil.example"})).status == 403
            assert (await c.get("/")).status == 200
            s, r = await post("project/new", {"name": "My: test", "data_root": str(data)})
            home = tmp_path / "settings" / "projects" / "My_ test"
            assert s == 200 and (home / "project.json").is_file() and r["project"]["folder"] == str(home)
            assert str(data) not in (home / "project.json").read_text()                       # the data folder is this computer's
            assert (await post("project/new", {"name": "my: TEST", "data_root": str(data)}))[0] == 400    # names are different
            assert r["projects"][0]["name"] == "My: test" and not r["projects"][0]["elsewhere"]
            _, found = await post("scan", {})
            s, st = await post("flights", {"flights": found["flights"]})
            f = next(x for x in st["project"]["flights"] if "1B" in x["name"])
            cid = f["clips"][0]["id"]
            r = await c.get(f"/api/clip/{cid}/frame.jpg?t=2.0")
            assert r.headers["X-Frame"] == "60" and level(await r.read()) == 60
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
