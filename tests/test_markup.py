"""Annotate › Markup: points, paths, polygons, frames and clips, numbered in the flight (never reused), with fixed categories
(and Other, named); lengths and areas on the water (never in Metrics); flags kept open until resolved; allowed on a flight
marked complete; a record of each saved frame or clip; in exports and Project › Summary."""
import asyncio
import csv
import io

from aiohttp.test_utils import TestClient, TestServer

from app import markup
from app.server import App
from test_status import setup_flight

H = {"X-App": "1"}


def test_markup(tmp_path, make_video):
    d = setup_flight(tmp_path, make_video)

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None, flight=None):
                r = await c.request(m, "/api/" + path, json=body, headers={**H, **({"X-Flight": flight} if flight else {})})
                return r.status, await r.json()
            await call("PUT", "settings", {"annotator": "HJ"})
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            T = st["project"]["template"]
            assert [x["id"] for x in T["markup"]["categories"]] == ["none", "measurement", "region", "showcase", "flag", "issue", "other"]
            at = {"clip": cid, "frame": 60, "media_s": 2.0}
            add = lambda b: call("POST", f"flight/{fid}/markups", {**at, **b}, fid)
            # tools, each with the right number of points
            s, r = await add({"shape": "path", "pts": [[100, 100]]})
            assert s == 400 and "wrong number of points" in r["error"]
            assert (await add({"shape": "note", "text": "x"}))[0] == 400
            s, r = await add({"shape": "point", "category": "nope", "pts": [[10, 10]]})
            assert s == 400 and "category" in r["error"]
            s, r = await add({"shape": "point", "category": "other", "pts": [[10, 10]]})
            assert s == 400 and "Other" in r["error"]
            s, r = await add({"shape": "clip"})
            assert s == 400 and "end" in r["error"]
            await add({"shape": "point", "pts": [[320, 180]], "text": "Nice shot"})            # category None by default
            await add({"shape": "path", "category": "measurement", "pts": [[200, 330], [300, 330], [300, 350]], "text": "Scar"})
            await add({"shape": "polygon", "category": "region", "pts": [[100, 320], [200, 320], [200, 350], [100, 350]]})
            await add({"shape": "frame", "category": "flag", "text": "Lead: same animal as B?"})
            await add({"shape": "frame", "category": "other", "other": "  Entanglement ", "text": "Line on the peduncle"})
            _, r = await add({"shape": "clip", "category": "showcase", "end": {"clip": cid, "frame": 150, "media_s": 5.0}})
            ms = {m["label"]: m for m in r["markups"]}
            assert sorted(ms) == ["M1", "M2", "M3", "M4", "M5", "M6"] and all(m["utc"] is not None for m in ms.values())
            pt, path, poly, flag, ent, clip = (ms[f"M{i}"] for i in range(1, 7))
            assert pt["category"] == "none" and ent["other"] == "Entanglement" and clip["end_utc"] - clip["utc"] == 3.0
            assert path["length_px"] == 120.0 and poly["area_px"] == 3000
            assert path["length_m"] > 0 and path["straight_m"] < path["length_m"] and poly["area_m2"] > 0 and poly["perimeter_m"] > 0
            assert any("from straight down" in w for w in path["warnings"])      # the test log's camera looks nearly level
            assert flag["status"] == "open" and pt["status"] is None
            # only a clip has an end; it comes after the start
            s, r = await call("PATCH", f"flight/{fid}/markups/{flag['id']}", {"end": {"clip": cid, "frame": 90, "media_s": 3.0}}, fid)
            assert s == 400 and "Only a clip" in r["error"]
            s, r = await call("PATCH", f"flight/{fid}/markups/{clip['id']}", {"end": {"clip": cid, "frame": 30, "media_s": 1.0}}, fid)
            assert s == 400 and "after its start" in r["error"]
            # a number is never given again
            await call("DELETE", f"flight/{fid}/markups/{clip['id']}", flight=fid)
            _, r = await add({"shape": "frame"})
            assert {m["label"] for m in r["markups"]} == {"M1", "M2", "M3", "M4", "M5", "M7"}
            _, r = await add({k: clip[k] for k in ("id", "n", "shape", "category", "end", "text", "created")})    # undo puts M6 back
            assert {m["label"] for m in r["markups"]} >= {"M6", "M7"}
            # moving points; a link to an animal; Other renamed, then another category
            _, r = await call("POST", f"flight/{fid}/animals", {"label": "", "catalog": "1234"}, fid)
            aid = r["animals"][0]["id"]
            _, r = await call("PATCH", f"flight/{fid}/markups/{path['id']}", {"pts": [[200, 330], [400, 330]], "animal": aid}, fid)
            p2 = next(m for m in r["markups"] if m["id"] == path["id"])
            assert p2["length_px"] == 200.0 and p2["animal"] == aid
            _, r = await call("PATCH", f"flight/{fid}/markups/{ent['id']}", {"category": "issue"}, fid)
            e2 = next(m for m in r["markups"] if m["id"] == ent["id"])
            assert e2["other"] == "" and e2["status"] == "open"
            # a saved frame recorded on its markup
            s, r = await call("POST", f"flight/{fid}/markups/{pt['id']}/saves", {"kind": "frame", "path": "/tmp/x/frame.jpg", "settings": {"layers": True}}, fid)
            assert s == 200 and next(m for m in r["markups"] if m["id"] == pt["id"])["saves"][0]["by"] == "HJ"
            assert (await call("POST", f"flight/{fid}/markups/{pt['id']}/saves", {"kind": "frame"}, fid))[0] == 400
            # Mark complete lists the open flag; markup can still be added once complete, other annotations can't
            _, r = await call("POST", f"flight/{fid}/status", {"state": "complete"}, fid)
            assert any(u.startswith("M4, flag, still open") for u in r["unfinished"]), r["unfinished"]
            await call("POST", f"flight/{fid}/status", {"state": "complete", "confirm": True}, fid)
            assert (await call("POST", f"flight/{fid}/animals", {"label": ""}, fid))[0] == 400
            s, r = await call("PATCH", f"flight/{fid}/markups/{flag['id']}", {"status": "resolved"}, fid)
            assert s == 200 and next(m for m in r["markups"] if m["id"] == flag["id"])["resolved_by"] == "HJ"
            s, r = await call("PATCH", f"flight/{fid}/markups/{path['id']}", {"status": "resolved"}, fid)
            assert s == 400                                            # a measurement isn't kept open
            assert (await add({"shape": "frame", "category": "issue", "text": "Glare"}))[0] == 200
            # not in Metrics; in the table, the export and Project › Summary
            _, met = await call("GET", f"flight/{fid}/metrics", flight=fid)
            assert "markup" not in str(met.get("measurements", {})).lower()
            r = await c.get(f"/api/flight/{fid}/markup.csv", headers={**H, "X-Flight": fid})
            rows = {x["markup"]: x for x in csv.DictReader(io.StringIO(await r.text()))}
            assert len(rows) == 8 and {x["tool"] for x in rows.values()} == {"point", "path", "polygon", "frame", "clip"}
            assert rows["M2"]["egno"] == "1234" and rows["M2"]["n_points"] == "2" and rows["M1"]["saved_files"] == "/tmp/x/frame.jpg"
            assert rows["M6"]["duration_s"] == "3.0" and rows["M1"]["category"] == "None"
            _, pm = await call("GET", "project/markups")
            assert len(pm["markups"]) == 8 and pm["markups"][0]["flight_id"] == fid and {m["ref"] for m in pm["markups"]} >= {"1B-M1", "1B-M6"}
            # the categories are the program's own: a template can't change them
            t2 = {**T, "markup": {"categories": [{"name": "Scar", "key": "q", "color": "#ffffff"}]}}
            _, r = await call("PUT", "project/template", t2)
            assert [x["id"] for x in r["project"]["template"]["markup"]["categories"]][0] == "none"
            # a label moved on the frame (only drawing), and put back
            _, r = await call("PUT", f"flight/{fid}/labels", {"key": f"k:{poly['id']}", "off": [12, -30.04]}, fid)
            assert r["labels"] == {f"k:{poly['id']}": [12.0, -30.0]}
            assert (await call("PUT", f"flight/{fid}/labels", {"key": "x:1", "off": [1, 1]}, fid))[0] == 400
            _, r = await call("PUT", f"flight/{fid}/labels", {"key": f"k:{poly['id']}", "off": None}, fid)
            assert r["labels"] == {}
            # deleting
            _, r = await call("DELETE", f"flight/{fid}/markups/{poly['id']}", flight=fid)
            assert poly["id"] not in {m["id"] for m in r["markups"]}
    asyncio.run(go())


def test_polygon_area():
    sq = [{"east": 0, "north": 0}, {"east": 3, "north": 0}, {"east": 3, "north": 2}, {"east": 0, "north": 2}]
    assert markup._area(sq) == 6 and markup._area(sq[::-1]) == 6
