"""Follows, steps, behaviours and the metrics worked out from them."""
import asyncio
import csv
import io

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app import metrics
from app.server import App
from conftest import T0, write_airdata, write_srt


def test_follow_metrics(tmp_path, make_video):
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_1.MP4", n=600, fps=30, size=(640, 360), created="2026-08-14T20:42:20.000000Z")
    write_srt(d / "1B" / "DJI_1.SRT", T0 + 20, seconds=20)
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    H = {"X-App": "1"}

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None):
                r = await c.request(m, "/api/" + path, json=body, headers=H)
                return r.status, (await r.json() if r.content_type == "application/json" else await r.text())
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            assert f["resolved"] is None and f["start_utc"] is not None              # not worked out until opened
            f = (await (await c.get("/api/state", headers={"X-Flight": fid})).json())["project"]["flights"][0]
            utc0 = f["resolved"]["sync"]["clips"][cid]["utc0"]
            await call("PUT", "settings", {"annotator": "Tester"})
            _, r = await call("POST", f"flight/{fid}/animals", {"label": ""})
            aid = r["animals"][0]["id"]
            m = lambda t: {"clip": cid, "frame": int(round(t * 30)), "media_s": t}
            s, bd = await call("POST", f"flight/{fid}/follows", {"animal": aid, "start": m(2.0), "end": m(12.0), "interval_s": 1})
            assert s == 200
            b = bd["follows"][0]
            assert b["label"] == "A1" and b["grid0_utc"] >= b["start_utc"] and abs(b["grid0_utc"] - round(b["grid0_utc"])) < 1e-6
            states = ["below", "above", "above", "below", "above", "above", "above", "below", "out", "below", "below"]
            for k, state in enumerate(states):
                t = b["grid0_utc"] + k - utc0
                body = {**m(t), "state": state}
                if state != "out":
                    body["points"] = {"blowholes": [300 + 6 * k, 330]}
                if k == 2:
                    body["heading"] = [[300 + 6 * k, 280], [300 + 6 * k, 355]]          # head end first
                if k == 5:                                       # only the rostrum: the position is the rostrum's, kept apart for speed
                    body["points"] = {"rostrum": [330, 310]}
                    body["others"] = {"scar L": [335, 320]}
                    body["heading"] = [[330, 300], [330, 340]]
                if k == 6:
                    body["points"] = {}                         # in view, nothing marked
                s, bd = await call("PUT", f"flight/{fid}/follows/{b['id']}/steps/{k}", body)
                assert s == 200, bd
            rows = [x for x in bd["steps"] if x["follow"] == b["id"]]
            assert len(rows) == 11 and rows[0]["lat"] and rows[0]["pos_sigma_m"] > 1 and rows[0]["position_part"] == "blowholes"
            assert rows[5]["position_part"] == "rostrum" and rows[5]["lat"] and rows[5]["speed_part"] in (None, "rostrum")
            assert rows[5]["speed_mps"] is None                         # no other step marked the rostrum
            assert rows[2]["heading"] is not None and rows[6]["position_part"] is None and rows[6]["lat"] is None
            assert rows[1]["speed_part"] == "blowholes" and rows[1]["speed_mps"] > 0 and all(x["turn_dps"] is None for x in rows)    # headings at 2 and 5 only
            # both heading lines were drawn from the top of the picture down: both face the way the camera does
            assert abs((rows[2]["heading"] - rows[5]["heading"] + 180) % 360 - 180) < 15     # (not 180° apart)
            g = b["grid0_utc"] - utc0
            for typ, t in (("blow", 1.2), ("blow", 4.1), ("blow", -0.3), ("mouth_open", 4.4)):
                s, bd = await call("POST", f"flight/{fid}/behaviors", {"follow": b["id"], "type": typ, **m(g + t)})
            s, bd = await call("POST", f"flight/{fid}/behaviors", {"follow": b["id"], "type": "other", "name": "Roll", **m(g + 7.0)})
            steps = {x["step"] for x in bd["behaviors"]}
            assert steps == {0, 1, 4, 7} and next(x for x in bd["steps"] if x["k"] == 4)["behaviors"] == ["Blow", "Mouth open"]
            _, M = await call("GET", f"flight/{fid}/metrics")
            S = M["summaries"][0]
            I = S["steps"]
            assert I["above"] == 5 and I["below"] == 5 and I["out"] == 1 and I["position"] == 9 and I["parts"]["rostrum"] == 1 and I["others"] == 1
            assert S["time_above_s"] == 5.0 and S["time_in_view_s"] == 10.0 and S["above_fraction"] == 0.5
            beh = {x["name"]: x for x in S["behaviors"]}
            assert beh["Blow"]["n"] == 3 and beh["Blow"]["per_min"] == pytest.approx(3 / (S["duration_s"] / 60), rel=1e-3)
            assert beh["Blow"]["per_min_in_view"] == pytest.approx(3 / (10 / 60), rel=1e-3) and beh["Roll"]["n"] == 1 and beh["Flukes out"]["n"] == 0
            sf, dv = S["surfacings"], S["dives"]
            assert [(x["k0"], x["k1"]) for x in sf] == [(1, 2), (4, 6)] and not sf[0]["incomplete"] and not sf[1]["incomplete"]
            assert sf[1]["behaviors"] == {"Blow": 1, "Mouth open": 1}
            assert [(x["k0"], x["k1"], x["incomplete"]) for x in dv] == [(0, 0, True), (3, 3, False), (7, 7, True), (9, 10, True)]
            for which, col in (("steps", "position_part"), ("follows", "behaviors"), ("surfacings", "state"), ("behaviors", "behavior"), ("all", "record")):
                s, text = await call("GET", f"flight/{fid}/{which}.csv")
                rows_ = list(csv.DictReader(io.StringIO(text)))
                assert s == 200 and col in rows_[0]
                if which == "all":
                    assert {r["record"] for r in rows_} == {"step", "behavior"} and rows_ == sorted(rows_, key=lambda r: r["utc"])
            s, sug = await call("GET", f"flight/{fid}/follows/{b['id']}/propose?k=3")
            assert s == 200 and sug == []
            await call("PUT", "settings", {"annotator": ""})
            s, no = await call("PUT", f"flight/{fid}/follows/{b['id']}/steps/20", {**m(5.0), "state": "above"})
            assert s == 400 and "annotator" in no["error"]
            s, bd = await call("DELETE", f"flight/{fid}/follows/{b['id']}")
            assert bd["follows"] == [] and bd["steps"] == [] and bd["behaviors"] == []
    asyncio.run(go())


def test_proposers_plug_in(monkeypatch):
    from app import assist
    monkeypatch.setattr(assist, "PROPOSERS", {})

    @assist.register("still", version="2")
    def still(ctx):
        last = ctx.steps[-1] if ctx.steps else None
        return assist.Suggestion(method="", points=last and {"blowholes": last["pos_px"]}, state="above", confidence=0.5)

    @assist.register("broken")
    def broken(ctx):
        raise RuntimeError("nope")
    ctx = assist.Context(flight=None, follow={}, steps=[{"pos_px": [5, 6]}], k=1, utc=0.0, clip={}, media_s=0.0)
    got = assist.propose(ctx)
    assert got == [{"method": "still.2", "state": "above", "points": {"blowholes": [5, 6]}, "heading": None, "confidence": 0.5}]


def test_old_projects_get_blow_as_a_moment():
    from app.project import _upgrade
    d = {"app_version": "0.6.0", "template": {"events": [{"id": "blow", "span": True}, {"id": "surfacing", "span": True}]}}
    _upgrade(d)
    assert d["template"]["events"][0]["span"] is False and d["template"]["events"][1]["span"] is True


def test_off_track_and_camera_motion_flags():
    rows = [{"follow": "w", "k": k, "position_part": "blowholes", "en": {"blowholes": (float(k), 0.1 * (k % 2))}} for k in range(12)]
    rows[2]["en"]["blowholes"] = (2.0, 3.0)               # 3 m off the line between its neighbours; the others wobble 0.1 m
    rows[10]["position_part"] = "rostrum"                 # another part: not compared with blowholes
    rows[10]["en"] = {"rostrum": (10.0, 9.0)}
    metrics._off_track(rows)
    assert rows[2]["off_track"] and rows[2]["off_track_m"] == 2.9 and rows[1]["off_track_m"] > 1 and not rows[1]["off_track"] and not rows[3]["off_track"]
    assert rows[0]["off_track_m"] is None and rows[10]["off_track_m"] is None and rows[9]["off_track_m"] is None
    base = {"off_nadir": 0, "center_dist": 0, "drone_speed": 0, "drone_turn": 0, "heading_len_m": None, "has_position": True,
            "points_px": {"blowholes": [1, 1]}, "others_px": {}, "heading_px": None}
    assert metrics.flags({**base, "camera_tilt": 46.0}) == ["camera tilting"]
    assert metrics.flags({**base, "drone_turn": 57.0, "camera_tilt": 1.0}) == ["camera turning"]
    assert "off track by 3.0 m" in metrics.flags({**base, "off_track": True, "off_track_m": 3.0})
    assert metrics.flags({**base, "has_position": False}) == ["no camera position"]
    assert metrics.flags({**base, "position_part": "approximate"}) == ["approximate position"]
    rows = [{"follow": "w", "k": k, "position_part": "approximate", "en": {"approximate": (float(k), 0.0)}, "utc": 100.0 + k, "heading": None}
            for k in range(8)]
    metrics._rates(rows, {"w": {"interval_s": 1.0}})
    metrics._off_track(rows)
    assert all(r["speed_mps"] is None and r["off_track_m"] is None for r in rows)      # never used for speed
