"""Working as a team: the lead shares and publishes, analysts annotate their assignments and their work is copied to the
team folder; the lead sees the status and gets every analyst's annotations together. Working alone is unchanged."""
import asyncio
import csv
import json

from aiohttp.test_utils import TestClient, TestServer

from app import team
from app.server import App
from test_status import setup_flight

H = {"X-App": "1"}


def test_a_team_from_share_to_combined_export(tmp_path, make_video, monkeypatch):
    d = setup_flight(tmp_path, make_video)
    shared = tmp_path / "OneDrive" / "Whales"
    shared.mkdir(parents=True)
    (shared / "other.txt").write_text("not ours")             # a folder with other things in it: the team gets its own folder
    out = tmp_path / "out"
    out.mkdir()

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None, flight=None):
                r = await c.request(m, "/api/" + path, json=body, headers={**H, **({"X-Flight": flight} if flight else {})})
                return r.status, await r.json()
            await call("PUT", "settings", {"annotator": "Lead"})
            _, st = await call("POST", "project/new", {"name": "Survey", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            P = st["project"]
            fid, cid = P["flights"][0]["id"], P["flights"][0]["clips"][0]["id"]
            lead_folder = P["folder"]
            assert P["team"] is None and (await call("GET", "team"))[1] == {"role": None}        # alone: as before
            # the lead shares, adds analysts, publishes (reviewed flights only) and assigns
            s, st = await call("POST", "team/share", {"folder": str(shared)})
            assert s == 200 and st["project"]["team"]["role"] == "lead"
            tf = shared / "Survey team"
            assert (tf / "master" / "team.json").is_file() and (tf / "master" / "project.json").is_file()
            assert (await call("PUT", "team/analysts", {"names": ["Ana", "Ben", "../x"]}))[0] == 400
            assert (await call("PUT", "team/analysts", {"names": ["Ana", "Ben"]}))[0] == 200
            s, r = await call("POST", "team/publish", {"flights": [fid]})
            assert s == 400 and "reviewed" in r["error"]
            await call("POST", f"flight/{fid}/review", {"reviewed": True})
            s, r = await call("POST", "team/publish", {"flights": [fid]})
            assert s == 200 and r["published"] == 1 and r["state"]["project"]["flights"][0]["published"]["stale"] is False
            s, r = await call("POST", "team/assignments", {"flight": fid, "analyst": "Ana", "type": "follows", "notes": "Pilot"})
            assert s == 200
            await call("POST", "team/assignments", {"flight": fid, "analyst": "Ana", "type": "body_condition"})       # a second round
            _, ov = await call("GET", "team")
            assert [(a["analyst"], a["round"], a["status"]["state"]) for a in ov["assignments"]] == [("Ana", 1, "not_started"), ("Ana", 2, "not_started")]
            assert (await call("PUT", "team/analysts", {"names": ["Ben"]}))[0] == 400                 # Ana has assignments
            await call("POST", "project/close", {})

            # Ana joins on her computer (here: the same one, with her own name)
            await call("PUT", "settings", {"annotator": "Ana"})
            got = await (await c.get("/api/team/peek", params={"folder": str(tf)}, headers=H)).json()
            assert got["analysts"] == ["Ana", "Ben"] and got["flights"] == 1 and not got["too_old"]
            s, r = await call("POST", "team/join", {"folder": str(tf), "name": "Zed", "data_root": str(d)})
            assert s == 400 and "isn't one of" in r["error"]
            s, st = await call("POST", "team/join", {"folder": str(tf), "name": "Ana", "data_root": str(d)})
            assert s == 200 and st["project"]["team"]["role"] == "analyst" and st["project"]["name"] == "Survey (Ana)"
            ana_folder = st["project"]["folder"]
            assert [f["id"] for f in st["project"]["flights"]] == [fid]
            # setup is the lead's
            s, r = await call("PATCH", f"flight/{fid}", {"launch_height_m": 3})
            assert s == 400 and "only the lead" in r["error"]
            assert (await call("PUT", "project/template", st["project"]["template"]))[0] == 400
            _, mine = await call("GET", "team")
            assert [(a["round"], a["type"]) for a in mine["assignments"]] == [(1, "follows"), (2, "body_condition")]
            # round 1: annotate, copied on Sync now
            _, r = await call("POST", f"flight/{fid}/animals", {"label": "", "catalog": "1234 "}, fid)
            aid = r["animals"][0]["id"]
            _, r = await call("POST", f"flight/{fid}/follows", {"animal": aid, "start": {"clip": cid, "frame": 60, "media_s": 2.0}}, fid)
            w = r["follows"][0]
            for k in range(3):
                await call("PUT", f"flight/{fid}/follows/{w['id']}/steps/{k}", {"clip": cid, "frame": 60 + 30 * k, "media_s": 2.0 + k, "state": "above"}, fid)
            s, st = await call("POST", "team/sync", {})
            sync = st["project"]["team"]["sync"]
            assert sync["last_error"] is None and sync["dirty"] == 0, sync
            copy = tf / "analysts" / "Ana" / "annotations" / f"{fid}.json"
            assert json.loads(copy.read_text())["sync"]["analyst"] == "Ana"
            # marking complete copies straight away
            await call("PATCH", f"flight/{fid}/follows/{w['id']}", {"end": {"clip": cid, "frame": 150, "media_s": 5.0}}, fid)
            await call("POST", f"flight/{fid}/status", {"state": "complete", "confirm": True}, fid)
            status = json.loads((tf / "analysts" / "Ana" / "status.json").read_text())
            assert status["flights"][fid]["status"]["state"] == "complete"
            # round 2: annotations of its own
            _, st = await call("POST", "team/round", {"flight": fid, "round": 2})
            assert st["project"]["flights"][0]["round"] == 2 and st["project"]["flights"][0]["status"]["state"] == "not_started"
            _, r = await call("POST", f"flight/{fid}/animals", {"label": "", "catalog": "1234"}, fid)
            assert r["animals"][0]["label"] == "A"                                  # field IDs are each analyst's (and round's) own
            await call("POST", "project/close", {})                                 # closing copies the last changes
            assert (tf / "analysts" / "Ana" / "annotations" / f"{fid}.r2.json").is_file()

            # another computer copied the same round later, while this one changed it too: both kept until Ana chooses
            await call("POST", "project/open", {"folder": ana_folder})
            await call("POST", "team/round", {"flight": fid, "round": 2})
            c2 = tf / "analysts" / "Ana" / "annotations" / f"{fid}.r2.json"
            other = json.loads(c2.read_text())
            other["sync"].update(computer="laptop", at="2999-01-01T00:00:00Z")
            c2.write_text(json.dumps(other))
            await call("POST", f"flight/{fid}/animals", {"label": ""}, fid)
            _, st = await call("POST", "team/sync", {})
            conf = st["project"]["team"]["sync"]["conflicts"]
            assert [x["computer"] for x in conf] == ["laptop"]
            _, st = await call("POST", "team/sync", {"key": f"{fid}.r2", "use": "mine"})
            assert not st["project"]["team"]["sync"]["conflicts"]
            assert json.loads(c2.read_text())["sync"]["computer"] == team.computer()
            await call("POST", "project/close", {})

            # the lead: status from the team folder, metrics and every analyst's tables together
            await call("PUT", "settings", {"annotator": "Lead"})
            await call("POST", "project/open", {"folder": lead_folder})
            _, ov = await call("GET", "team")
            assert [a["status"]["state"] for a in ov["assignments"]] == ["complete", "in_progress"]
            assert ov["analysts"][0]["synced_at"] and ov["totals"] == {"complete": 1, "in_progress": 1}
            # the lead looks at Ana's annotations of the flight, read only, then at their own again
            _, cv = await call("GET", f"team/view?flight={fid}")
            assert [(c["analyst"], c["round"]) for c in cv["copies"]] == [("Ana", 1), ("Ana", 2)] and cv["viewing"] is None
            _, st = await call("POST", "team/view", {"flight": fid, "assignment": cv["copies"][0]["assignment"]}, fid)
            g = st["project"]["flights"][0]
            assert g["viewing"]["analyst"] == "Ana" and g["status"]["state"] == "complete"
            _, ann = await call("GET", f"flight/{fid}/annotations", flight=fid)
            assert ann["animals"][0]["catalog"].strip() == "1234" and len(ann["follows"]) == 1
            s, r = await call("POST", f"flight/{fid}/animals", {"label": ""}, fid)
            assert s == 400 and "read only" in r["error"]
            assert (await call("POST", f"flight/{fid}/status", {"state": "open"}, fid))[0] == 400
            assert (await call("POST", f"flight/{fid}/markups", {"shape": "note", "category": "flag", "clip": cid, "frame": 60, "media_s": 2.0, "text": "?"}, fid))[0] == 400
            _, met = await call("GET", f"flight/{fid}/metrics", flight=fid)
            assert len(met["summaries"]) == 1
            _, st = await call("POST", "team/view", {"flight": fid, "assignment": None}, fid)
            assert st["project"]["flights"][0]["viewing"] is None
            _, ann = await call("GET", f"flight/{fid}/annotations", flight=fid)
            assert ann["animals"] == []                                     # the lead's own: nothing annotated
            _, M = await call("GET", "project/metrics?source=team")
            assert [(r["analyst"], r["round"]) for r in M["flights"]] == [("Ana", 1), ("Ana", 2)] and M["flights"][0]["follows"] == 1
            s, r = await call("POST", "team/export", {"folder": str(out)})
            assert s == 200 and not r["problems"], r
            rows = list(csv.DictReader(open(f"{r['path']}/follows.csv")))
            assert rows[0]["analyst"] == "Ana" and rows[0]["egno"] == "1234" and rows[0]["animal"] == "A"
            assert {x.name for x in __import__("pathlib").Path(r["path"]).iterdir()} >= {"follows.csv", "steps.csv", "measurements.csv", "flights.csv",
                                                                                          "individuals.csv", "assignments.csv", "README.txt"}
            # a flight changed after publishing says so
            await call("PATCH", f"flight/{fid}", {"launch_height_m": 2.0})
            st = (await call("GET", "state"))[1]
            assert st["project"]["flights"][0]["published"]["stale"]
            # a newer version needed: the analyst can look, not annotate
            info = json.loads((tf / "master" / "team.json").read_text())
            info["min_version"] = "99.0.0"
            (tf / "master" / "team.json").write_text(json.dumps(info))
            await call("POST", "project/close", {})
            _, st = await call("POST", "project/open", {"folder": ana_folder})
            assert st["project"]["team"]["too_old"] == "99.0.0"
            s, r = await call("POST", f"flight/{fid}/animals", {"label": ""}, fid)
            assert s == 400 and "99.0.0 or newer" in r["error"]
            assert (await call("GET", f"flight/{fid}/annotations"))[0] == 200
    asyncio.run(go())


def test_another_computer_gets_the_copies(tmp_path, make_video):
    """Joining again on a second computer (or after losing the project), the copies in the team folder come back."""
    d = setup_flight(tmp_path, make_video)
    from app.project import Project
    p = Project.new("S", d)
    t = team.share(p, tmp_path, "Lead")
    team.set_analysts(p, t, ["Ana"])
    fid = p.data["flights"][0]["id"] if p.data["flights"] else None
    assert fid is None                                  # nothing published yet: joining waits for the lead
    dest = t.analyst_dir("Ana") / "annotations"
    dest.mkdir(parents=True)
    (dest / "f1.json").write_text(json.dumps({"format": 2, "flight": "f1", "animals": [{"id": "x", "label": "A"}], "follows": [], "steps": [],
                                              "behaviors": [], "measurements": [], "sync": {"computer": "desk", "at": "2026-01-01T00:00:00Z"}}))
    (dest / "f1.marked-1.json").write_text("{}")         # not a flight's annotations
    team.publish(p, t, [])
    a = team.join(t.folder, "Ana", d)
    assert json.loads((a.folder / "annotations" / "f1.json").read_text())["animals"][0]["label"] == "A"
    assert not (a.folder / "annotations" / "f1.marked-1.json").exists()
    assert team.Sync(a).dirty() == []                   # what came from the team folder isn't copied straight back
