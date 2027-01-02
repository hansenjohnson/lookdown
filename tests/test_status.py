"""A flight's status (marked complete, nothing to annotate, reopened) and its setup's review: the same alone and in a team."""
import asyncio
import json

import pytest

from aiohttp.test_utils import TestClient, TestServer

from app.server import App
from conftest import T0, write_airdata, write_srt

H = {"X-App": "1"}


def setup_flight(tmp_path, make_video):
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_1.MP4", n=300, fps=30, size=(640, 360), created="2026-08-14T20:42:20.000000Z")
    write_srt(d / "1B" / "DJI_1.SRT", T0 + 20, seconds=10)
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    return d


def test_marking_a_flight_complete(tmp_path, make_video):
    d = setup_flight(tmp_path, make_video)

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None, h=H):
                r = await c.request(m, "/api/" + path, json=body, headers=h)
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            assert f["status"]["state"] == "not_started" and f["reviewed"] is None
            await call("PUT", "settings", {"annotator": "HJ"})
            s, r = await call("POST", f"flight/{fid}/status", {"state": "complete"})
            assert s == 200 and r["unfinished"] and "Nothing has been annotated" in r["unfinished"][0]
            _, r = await call("POST", f"flight/{fid}/animals", {"label": ""})
            aid = r["animals"][0]["id"]
            m = lambda t: {"clip": cid, "frame": int(round(t * 30)), "media_s": t}
            _, bd = await call("POST", f"flight/{fid}/follows", {"animal": aid, "start": m(2.0), "interval_s": 1})
            st = (await call("GET", "state"))[1]
            assert st["project"]["flights"][0]["status"]["state"] == "in_progress"
            # unfinished things are listed first; marking anyway works
            s, r = await call("POST", f"flight/{fid}/status", {"state": "complete"})
            assert any("has no end" in x for x in r["unfinished"]) and any("no steps" in x for x in r["unfinished"])
            s, r = await call("POST", f"flight/{fid}/status", {"state": "nothing"})
            assert s == 400 and "follows or measurements" in r["error"]
            s, r = await call("POST", f"flight/{fid}/status", {"state": "complete", "confirm": True})
            assert s == 200 and r["status"]["state"] == "complete" and r["status"]["by"] == "HJ"
            # marked complete: its annotations can't be changed until reopened
            s, r = await call("POST", f"flight/{fid}/animals", {"label": ""})
            assert s == 400 and "marked complete" in r["error"]
            assert (await call("GET", f"flight/{fid}/annotations"))[0] == 200          # looking is fine
            st = (await call("GET", "state"))[1]
            assert st["project"]["flights"][0]["status"]["state"] == "complete"
            s, r = await call("POST", f"flight/{fid}/status", {"state": "open"})
            assert s == 200 and r["status"]["state"] == "in_progress"
            kept = list((tmp_path / "settings" / "projects" / "P" / "annotations").glob(f"{fid}.marked-*.json"))
            assert len(kept) == 1 and json.loads(kept[0].read_text())["status"]["state"] == "complete"
            assert (await call("POST", f"flight/{fid}/animals", {"label": ""}))[0] == 200
            hist = json.loads((tmp_path / "settings" / "projects" / "P" / "annotations" / f"{fid}.json").read_text())["status"]["history"]
            assert [x["state"] for x in hist] == ["complete", "open"]

            # the setup checked, and marked reviewed; a later change shows
            s, r = await call("GET", f"flight/{fid}/readiness")
            names = {x["id"]: x["state"] for x in r["items"]}
            assert s == 200 and names["videos"] == "ok" and names["clock"] == "warn" and names["log"] in ("ok", "warn") and r["reviewed"] is None
            s, st = await call("POST", f"flight/{fid}/review", {"reviewed": True})
            rv = st["project"]["flights"][0]["reviewed"]
            assert rv["by"] == "HJ" and not rv["stale"]
            _, st = await call("PATCH", f"flight/{fid}", {"launch_height_m": 2.5})
            assert st["project"]["flights"][0]["reviewed"]["stale"]
            _, st = await call("PATCH", f"flight/{fid}", {"notes": "a note"})                   # notes aren't setup
            _, st = await call("POST", f"flight/{fid}/review", {"reviewed": True})
            _, st = await call("PATCH", f"flight/{fid}", {"notes": "another note"})
            assert not st["project"]["flights"][0]["reviewed"]["stale"]
            _, st = await call("POST", f"flight/{fid}/review", {"reviewed": False})
            assert st["project"]["flights"][0]["reviewed"] is None
    asyncio.run(go())


def test_playback_copies_kept_with_the_raw_data(tmp_path, make_video, capsys):
    """Videos too big to play get a copy kept in the data folder's playback folder: checked against the original, used by
    every project on the drive, never offered as a flight, and made from a terminal the same way."""
    from app import media, prepare
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_1.MP4", n=45, fps=30, size=(2400, 1350), created="2026-08-14T20:42:20.000000Z")
    make_video(d / "1B" / "DJI_2.MP4", n=30, fps=30, size=(640, 360), created="2026-08-14T20:42:40.000000Z")     # small: plays as it is
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None):
                r = await c.request(m, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            clips = {x["name"]: x for x in st["project"]["flights"][0]["clips"]}
            assert not clips["DJI_1"]["play"]["ready"] and clips["DJI_2"]["play"]["ready"]
            got = (await call("GET", "project/prepare"))[1]
            assert got["todo"] == 1 and len(got["names"]) == 1 and got["names"][0].endswith("DJI_1")
            s, st = await call("POST", "project/prepare", {})
            assert s == 200 and st["prepare"]["total"] == 1
            for _ in range(200):
                st = (await call("GET", "state"))[1]
                if st["prepare"]["done"]:
                    break
                await asyncio.sleep(0.1)
            assert st["prepare"]["made"] == 1 and not st["prepare"]["errors"], st["prepare"]
            copy = d / media.SHARED_DIR / "1B" / "DJI_1.MP4.mp4"
            info = json.loads(copy.with_suffix(".json").read_text())
            assert copy.is_file() and info["source"] == "1B/DJI_1.MP4" and info["frames"] == 45
            assert media.probe(copy)["width"] == 1920
            clips = {x["name"]: x for x in st["project"]["flights"][0]["clips"]}
            assert clips["DJI_1"]["play"]["ready"] and clips["DJI_1"]["play"]["src"].startswith("DJI_1.MP4.mp4-")     # plays from the copy, named so the page loads it afresh
            assert not media.proxy_path(d / "1B" / "DJI_1.MP4").is_file()
            r = await c.get(f"/api/clip/{clips['DJI_1']['id']}/video", headers=H)
            assert r.status in (200, 206)
            assert (await call("GET", "project/prepare"))[1]["todo"] == 0
            s, r = await call("POST", "project/prepare", {})
            assert s == 400 and "has one" in r["error"]
            _, again = await call("POST", "scan", {})
            assert again["flights"] == []                                          # the copies aren't flights
    asyncio.run(go())
    # from a terminal: nothing left to do; a changed original needs its copy made again
    assert prepare.main(str(d)) == 0 and "has one" in capsys.readouterr().out
    make_video(d / "2C" / "DJI_9.MP4", n=30, fps=30, size=(2400, 1350))
    assert prepare.main(str(d)) == 0
    assert (d / media.SHARED_DIR / "2C" / "DJI_9.MP4.mp4").is_file() and "made in" in capsys.readouterr().out
    with open(d / "2C" / "DJI_9.MP4", "ab") as f:
        f.write(b"\0" * 10)
    assert media.shared_copy(d, "2C/DJI_9.MP4", d / "2C" / "DJI_9.MP4") is None


def test_project_metrics(tmp_path, make_video):
    """Metrics › Project: started flights together; EGNOs trimmed; kept until a flight changes; saved as CSV."""
    d = setup_flight(tmp_path, make_video)

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None):
                r = await c.request(m, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            await call("PUT", "settings", {"annotator": "HJ"})
            _, M = await call("GET", "project/metrics")
            assert M["flights"] == [] and M["totals"]["flights"] == 0
            _, r = await call("POST", f"flight/{fid}/animals", {"label": "", "catalog": " 1234 "})
            aid = r["animals"][0]["id"]
            _, r = await call("POST", f"flight/{fid}/follows", {"animal": aid, "start": {"clip": cid, "frame": 60, "media_s": 2.0}})
            w = r["follows"][0]
            for k in range(4):
                await call("PUT", f"flight/{fid}/follows/{w['id']}/steps/{k}", {"clip": cid, "frame": 60 + 30 * k, "media_s": 2.0 + k, "state": "above",
                                                                              "points": {"blowholes": [300, 320]}})
            await call("POST", f"flight/{fid}/behaviors", {"follow": w["id"], "type": "blow", "clip": cid, "frame": 90, "media_s": 3.0})
            _, M = await call("GET", "project/metrics")
            row = M["flights"][0]
            assert row["follows"] == 1 and row["blows"] == 1 and row["identified"] == 1 and row["status"] == "In progress", row
            assert M["totals"]["blows_per_min"] == row["blows_per_min"]
            await call("POST", f"flight/{fid}/behaviors", {"follow": w["id"], "type": "blow", "clip": cid, "frame": 120, "media_s": 4.0})
            _, M = await call("GET", "project/metrics")
            assert M["flights"][0]["blows"] == 2                          # worked out again once annotations change
            dt = M["flights"][0]["detail"]
            assert dt["follows"][0]["blows"] == 2 and dt["follows"][0]["egno"] == "1234" and dt["calibration"]["n"] == 0
            for which in ("flights", "individuals", "measurements"):
                r = await c.get(f"/api/project/metrics/{which}.csv", headers=H)
                assert r.status == 200 and (await r.text()).count("\n") >= 1
            out = tmp_path / "out"
            out.mkdir()
            s, r = await call("POST", "project/metrics/flights.csv", {"folder": str(out)})
            assert s == 200 and "blows_per_min" in open(r["path"]).read() and "detail" not in open(r["path"]).read()
            assert (await c.get("/api/project/metrics/nope.csv", headers=H)).status == 400
    asyncio.run(go())


def test_combined_individuals():
    """Each EGNO's measurements across flights; animals without one counted apart."""
    from app import projectmetrics as pm
    m = lambda e, fid, L: {"egno": e, "field_id": "A", "flight": fid, "flight_id": fid, "utc": 1.0, "length_m": L, "bai": 30.0, "volume_m3": None}
    row = lambda fid: {"flight": fid, "flight_id": fid, "follows": 0, "follow_s": 0, "blows": 0, "body_condition_complete": 1}
    got = pm.combine([{"row": row("f1"), "measurements": [m("1234", "f1", 12.0), m("", "f1", 9.0)]},
                      {"row": row("f2"), "measurements": [m("1234", "f2", 13.0)]}])
    ind = got["individuals"][0]
    assert ind["egno"] == "1234" and ind["flights"] == 2 and ind["length_m"]["mean"] == 12.5 and ind["volume_m3"]["n"] == 0
    assert got["totals"]["unidentified"] == 1 and got["totals"]["blows_per_min"] is None
    text = pm.csv_text(got["individuals"])
    assert text.splitlines()[0].startswith("egno,flights,measurements,length_m_n,length_m_mean,length_m_sd")


def test_camera_zone_chosen_by_hand(tmp_path, make_video):
    """The camera's zone, chosen by hand, matches the logs again in that zone (Match again with a zone); setting it moves
    the clips by whole hours. Local time shown stays where the flight was."""
    d = setup_flight(tmp_path, make_video)

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None, flight=None):
                r = await c.request(m, "/api/" + path, json=body, headers={**H, **({"X-Flight": flight} if flight else {})})
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            st = (await call("GET", "state", flight=fid))[1]
            f = st["project"]["flights"][0]
            assert f["local_h"] == f["tz_h"] and f["tz_from"] in ("place", "srt", "utc")
            before = f["resolved"]["sync"]["clips"][cid]["utc0"]
            _, s = await call("GET", f"flight/{fid}/rematch")
            assert s["tz_h"] == f["tz_h"] and s["log"] == f["log"] and s["tz_from"] == f["tz_from"]
            _, s = await call("GET", f"flight/{fid}/rematch?zone={f['tz_h'] + 1}")
            assert s["tz_h"] == f["tz_h"] + 1 and s["tz_from"] == "hand"
            assert (await call("GET", f"flight/{fid}/rematch?zone=abc"))[0] == 400
            _, st = await call("PATCH", f"flight/{fid}", {"tz_h": s["tz_h"], "tz_from": "hand", "created_is_local": True}, fid)
            g = st["project"]["flights"][0]
            assert g["tz_from"] == "hand" and g["local_h"] == f["local_h"]
            assert g["resolved"]["sync"]["clips"][cid]["utc0"] == pytest.approx(before - 3600, abs=3)
    asyncio.run(go())

