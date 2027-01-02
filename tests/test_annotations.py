"""Annotations: storing and checking follows, steps, behaviors and measurements; measurements worked out; the export."""
import asyncio
import csv
import io
import json
import math
from pathlib import Path

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import T0, fly, write_airdata, write_srt

from app import measure
from app.annotations import DEFAULT_TEMPLATE, AnnotationError, Store, check_template, merged
from app.flight import Flight
from app.server import App

MEDIA = {"width": 3840, "height": 2160, "fps": [30, 1], "duration": 100.0, "created": T0 - 20}
CLIPS = {"c": {"id": "c", "media": MEDIA}}
T = check_template(DEFAULT_TEMPLATE, {})


def flight(tmp_path):
    write_airdata(tmp_path / "log.csv"), write_srt(tmp_path / "v.srt", T0 - 20)
    rec = {"id": "f", "platform": "dji_mavic3", "tz_h": -3, "launch_height_m": 1.5, "heading_ref": "true",
           "log": {"path": "log.csv", "importer": "airdata"}, "lidar": None,
           "clips": [{"id": "c", "name": "V", "path": "v.mp4", "srt": "v.srt", "media": MEDIA, "anchor": {"media_s": 0.0, "utc": T0 - 20}}]}
    return Flight(rec, lambda p: tmp_path / p)


def test_store_round_trip(tmp_path):
    s = Store(tmp_path, "f")
    a = s.add_animal("")
    assert a["label"] == "A" and s.add_animal("")["label"] == "B"
    b = s.add_follow({"animal": a["id"], "start": {"clip": "c", "frame": 30, "media_s": 1.0}}, CLIPS, "HJ")
    s.put_step(b["id"], 0, {"clip": "c", "frame": 30, "media_s": 1.0, "state": "above", "points": {"blowholes": [10, 20], "rostrum": [12, 5]},
                            "others": {"scar L": [40, 40]}, "heading": [[12, 5], [12, 60]], "note": "hi"}, CLIPS, "HJ")
    s.put_step(b["id"], 0, {"clip": "c", "frame": 31, "media_s": 1.03, "state": "below", "points": {"rostrum": [3, 4]}}, CLIPS, "HJ")
    st = Store(tmp_path, "f").steps
    assert len(st) == 1 and st[0]["state"] == "below" and st[0]["points"] == {"rostrum": [3, 4]} and st[0]["others"] == {} and st[0]["heading"] is None
    x = s.add_behavior({"follow": b["id"], "type": "blow", "clip": "c", "frame": 40, "media_s": 1.33}, T, CLIPS, "HJ")
    o = s.add_behavior({"follow": b["id"], "type": "other", "name": "Roll", "clip": "c", "frame": 41, "media_s": 1.36}, T, CLIPS, "HJ")
    assert o["name"] == "Roll" and x["name"] == ""
    s.update_behavior(x["id"], {"clip": "c", "frame": 45, "media_s": 1.5}, T, CLIPS)
    m = s.add_measurement({"kind": "animal", "type": "body_condition", "animal": a["id"], "clip": "c", "frame": 50, "media_s": 1.66,
                           "pts": [[100, 100], [200, 110], [300, 100]], "grades": {"focus": 2}}, T, CLIPS, "HJ")
    assert m["landmarks"] == {} and m["widths"] is None and m["grades"] == {"focus": 2}
    lm = s.add_measurement({"kind": "animal", "type": "body_condition", "animal": a["id"], "clip": "c", "frame": 50, "media_s": 1.66,
                            "landmarks": {"rostrum": [10, 10], "fluke_notch": [90, 12]}}, T, CLIPS, "HJ")
    assert lm["pts"] == [] and lm["landmarks"]["rostrum"] == [10, 10]           # landmarks first, the midline after
    s.update_measurement(m["id"], {"landmarks": {"eye_l": [120, 90]}, "grades": {"focus": 1, "roll": 3}, "orientation": "left"}, T, CLIPS)
    got = Store(tmp_path, "f").measurement(m["id"])
    assert got["orientation"] == "left" and m["orientation"] == "left"
    assert got["landmarks"] == {"eye_l": [120, 90]} and got["grades"] == {"focus": 1, "roll": 3} and got["pts"][1] == [200, 110]
    c = s.add_measurement({"kind": "calibration", "type": "rod", "clip": "c", "frame": 50, "media_s": 1.66, "pts": [[1, 1], [9, 9]]}, T, CLIPS, "HJ")
    assert c["animal"] is None
    with pytest.raises(AnnotationError, match="follow"):
        s.remove_animal(a["id"])
    with pytest.raises(AnnotationError, match="step can't change"):
        s.update_follow(b["id"], {"interval_s": 2}, CLIPS)
    assert s.counts() == {"blow": 1, "other": 1, "body_condition": 2, "rod": 1}
    s.remove_follow(b["id"])
    assert s.follows == [] and s.steps == [] and s.behaviors == []
    s.remove_measurement(m["id"]), s.remove_measurement(c["id"]), s.remove_measurement(lm["id"])
    assert Store(tmp_path, "f").measurements == []


@pytest.mark.parametrize("raw,msg", [
    ({"kind": "point", "type": "rostrum"}, "animal or of a calibration"),
    ({"kind": "animal", "type": "tail"}, "kind of animal"),
    ({"kind": "calibration", "type": "nope"}, "calibration object"),
    ({"kind": "calibration", "type": "rod", "pts": [[1, 1], [2, 2], [3, 3]]}, "number of points"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [5000, 1]]}, "outside"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [2, 2]], "clip": "nope"}, "clip"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [2, 2]], "media_s": 500}, "time"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [2, 2]], "animal": "zzz"}, "animal"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [2, 2]], "grades": {"focus": 4}}, "1 .good"),
    ({"kind": "animal", "type": "body_condition", "pts": [[1, 1], [2, 2]], "landmarks": {"nose": [1, 1]}}, "can be marked"),
    ({"kind": "animal", "type": "no_such_kind", "pts": [[1, 1], [2, 2]]}, "kind of animal"),
])
def test_store_refuses(tmp_path, raw, msg):
    s = Store(tmp_path, "f")
    a = s.add_animal("")
    with pytest.raises(AnnotationError, match=msg):
        s.add_measurement({"clip": "c", "frame": 1, "media_s": 1.0, "animal": a["id"], **raw}, T, CLIPS, "")


def test_step_refuses(tmp_path):
    s = Store(tmp_path, "f")
    a = s.add_animal("")
    b = s.add_follow({"animal": a["id"], "start": {"clip": "c", "frame": 30, "media_s": 1.0}}, CLIPS, "HJ")
    with pytest.raises(AnnotationError, match="state"):
        s.put_step(b["id"], 1, {"clip": "c", "frame": 60, "media_s": 2.0, "state": "up"}, CLIPS, "")
    with pytest.raises(AnnotationError, match="can be marked"):
        s.put_step(b["id"], 1, {"clip": "c", "frame": 60, "media_s": 2.0, "state": "above", "points": {"other": [1, 1]}}, CLIPS, "")
    with pytest.raises(AnnotationError, match="number of points"):
        s.put_step(b["id"], 1, {"clip": "c", "frame": 60, "media_s": 2.0, "state": "above", "heading": [[1, 1]]}, CLIPS, "")
    with pytest.raises(AnnotationError, match="name"):
        s.add_behavior({"follow": b["id"], "type": "other", "clip": "c", "frame": 1, "media_s": 0.1}, T, CLIPS, "")
    with pytest.raises(AnnotationError, match="definitions"):
        s.add_behavior({"follow": b["id"], "type": "breach", "clip": "c", "frame": 1, "media_s": 0.1}, T, CLIPS, "")


def test_template_checks():
    assert check_template(T, {}) == T
    beh = T["follow"]["behaviors"]
    with pytest.raises(AnnotationError, match="same key"):
        check_template({**T, "follow": {**T["follow"], "behaviors": beh + [{"name": "Breach", "key": "b"}]}}, {})
    with pytest.raises(AnnotationError, match="already used"):
        check_template({**T, "follow": {**T["follow"], "behaviors": [{"name": "Breach", "key": "a"}]}}, {})
    with pytest.raises(AnnotationError, match="still used"):
        check_template({**T, "follow": {**T["follow"], "behaviors": []}}, {"blow": 3})
    with pytest.raises(AnnotationError, match="still used"):
        check_template({**T, "measure": {**T["measure"], "calibration": []}}, {"rod": 1})
    added = check_template({**T, "follow": {**T["follow"], "behaviors": beh + [{"name": "Breach", "key": "k", "color": "#123456"}]}}, {})
    assert added["follow"]["behaviors"][-1]["id"] == "breach"
    with pytest.raises(AnnotationError, match="divide 100"):
        check_template({**T, "measure": {**T["measure"], "width_step_pct": 3}}, {})
    with pytest.raises(AnnotationError, match="height:width"):
        check_template({**T, "measure": {**T["measure"], "volume_method": "ellipse"}}, {})
    ok = check_template({**T, "measure": {**T["measure"], "volume_method": "ellipse", "hw_ratios": {"10": 0.7, "5": "0.6"}}}, {})
    assert list(ok["measure"]["hw_ratios"]) == ["5.0", "10.0"]
    m = merged({})
    assert m["follow"].pop("defaults_seen") and m == json.loads(json.dumps(DEFAULT_TEMPLATE)) and merged(None) == merged({})


def test_new_default_behaviors_join_a_project_once():
    """Behaviors added to the defaults since a project was made join it (before Other, without a key that's taken), once:
    one taken out afterwards stays out. "Flukes out" becomes "Fluke dive"."""
    old = json.loads(json.dumps(DEFAULT_TEMPLATE))
    old["follow"]["behaviors"] = [{"id": "blow", "name": "Blow", "key": "b", "color": "#9fd8ff"},
                                  {"id": "flukes_out", "name": "Flukes out", "key": "f", "color": "#ff4da6"},
                                  {"id": "lunge", "name": "Lunge", "key": "s", "color": "#123456"},
                                  {"id": "other", "name": "Other behavior", "key": "o", "color": "#d0d0d0"}]
    m = merged(old)
    beh = {b["id"]: b for b in m["follow"]["behaviors"]}
    assert beh["flukes_out"]["name"] == "Fluke dive" and beh["right_side"]["key"] == "r" and beh["belly"]["name"] == "Belly"
    assert beh["fluke_slap"]["key"] is None                                     # S was the project's own Lunge
    assert m["follow"]["behaviors"][-1]["id"] == "other"
    kept = check_template({**m, "follow": {**m["follow"], "behaviors": [b for b in m["follow"]["behaviors"] if b["id"] != "belly"]}}, {})
    assert "belly" not in {b["id"] for b in merged(kept)["follow"]["behaviors"]}     # taken out: stays out


def test_parts_come_from_the_program():
    """A project's template from 0.10 (four parts, no approximate) gets the parts added since, keeping its colors; the
    fluke notch is taken out of where a step's position comes from."""
    t = json.loads(json.dumps(DEFAULT_TEMPLATE))
    t["follow"]["parts"] = [{"id": "rostrum", "name": "Rostrum tip", "key": "1", "color": "#123456"}]
    t["follow"]["position_order"] = ["rostrum", "blowholes", "fluke_notch"]
    m = merged(t)
    assert [p["id"] for p in m["follow"]["parts"]] == ["rostrum", "blowholes", "fluke_notch", "approximate", "other"]
    assert m["follow"]["parts"][0]["color"] == "#123456" and m["follow"]["position_order"][-1] == "approximate"
    assert check_template(m, {})["follow"]["position_order"] == ["rostrum", "blowholes", "approximate"]      # the fluke notch no longer gives a position


def test_geometry(tmp_path):
    """Looking straight down 75 s into the made-up flight: a body condition measurement of known size."""
    F = flight(tmp_path)
    t, h = 95.0, float(fly(75)[2]) + 1.5
    f = 12.01 / 17.3 * 3840
    px = lambda m: m / h * f                       # meters to pixels at the center, looking down
    s = Store(tmp_path, "f")
    a = s.add_animal("")
    # 12 m long, pointing up the picture (the rostrum at the top): the animal faces the way the camera does
    top, x0 = 1080 - px(6), 1920
    pts = [[x0, top], [x0, top + px(6)], [x0, top + px(12)]]
    st = [{"f": k / 20, "l": px(1), "r": px(1.5), "skipped": k == 4} for k in range(1, 20)]
    m = s.add_measurement({"kind": "animal", "type": "body_condition", "animal": a["id"], "clip": "c", "frame": 2850, "media_s": t, "pts": pts,
                           "landmarks": {"rostrum": [x0, top], "fluke_notch": [x0, top + px(12)], "eye_l": [x0 - px(0.8), top + px(1.5)], "eye_r": [x0 + px(0.8), top + px(1.5)], "blowholes": [x0, top + px(1.2)],
                                         "insertion": [x0, top + px(10.2)], "fluke_l": [x0 - px(2), top + px(12)], "fluke_r": [x0 + px(2), top + px(12)]},
                           "widths": {"step_pct": 5, "stations": st}, "grades": {g: 1 for g in ("focus", "straightness", "roll", "arch", "pitch", "length", "width")}},
                          T, CLIPS, "")
    got = measure.compute(F, m, T, {})
    hd = float(fly(75)[3])
    assert got["length_m"] == pytest.approx(12, rel=0.01) and got["bearing"] == pytest.approx(hd, abs=0.6)
    w = got["widths_m"][2]
    assert w["width_m"] == pytest.approx(2.5, rel=0.01) and w["left_m"] == pytest.approx(1.0, rel=0.01) and w["right_m"] == pytest.approx(1.5, rel=0.01)
    assert got["widths_m"][3]["skipped"] and got["widths_m"][3]["width_m"] is None
    L = got["landmarks_m"]
    assert L["eye_width_m"] == pytest.approx(1.6, rel=0.02) and L["fluke_span_m"] == pytest.approx(4, rel=0.02)
    assert L["rostrum_to_blowholes_m"] == pytest.approx(1.2, rel=0.02) and L["insertion_pct"] == pytest.approx(85, abs=0.2)
    assert got["grade"] == 1 and got["grades_complete"]
    c = got["condition"]           # a cylinder 2.5 m across from 5% to 95% (one width filled in): pi r^2 x 0.9 L
    assert c["volume_circle_m3"] == pytest.approx(math.pi * 1.25 ** 2 * 0.9 * 12, rel=0.02) and "filled in" in c["volume_note"]
    assert c["bai_parabola"] == pytest.approx(100 * 2.5 / 6, rel=0.02) and c["sa_parabola_m2"] == pytest.approx(2.5 * 6, rel=0.02)
    assert len([q for q in got["points"] if q["role"] != "curve"]) == 3 + 8 + 19 * 3 - 2 and all(q["lat"] for q in got["points"])
    cal = s.add_measurement({"kind": "calibration", "type": "rod", "clip": "c", "frame": 2850, "media_s": t, "pts": [[1000, 1000], [1000 + px(1.24), 1000]]}, T, CLIPS, "")
    c2 = measure.compute(F, cal, T, {})
    assert c2["error_pct"] == pytest.approx(0, abs=1) and "bearing" not in c2 and c2["object"] == "Calibration rod"
    # the same pixels on an object on deck 3 m above the water: measured at the deck, 3 m nearer the camera
    H = F.pose(F.rec["clips"][0], t)["height"]
    T2 = check_template({**T, "measure": {**T["measure"], "calibration": [{**T["measure"]["calibration"][0], "above_water_m": 3}] + T["measure"]["calibration"][1:]}}, {})
    c3 = measure.compute(F, cal, T2, {})
    assert c3["above_water_m"] == 3 and c3["length_m"] == pytest.approx(c2["length_m"] * (H - 3) / H, rel=0.002)
    S = measure.summary(measure.compute_all(F, s, T), T, {a["id"]: "A"})
    assert S["calibration"][0]["error_pct"]["n"] == 1 and {g["type"] for g in S["animals"]} == {"body_condition"}


def test_condition_formulas():
    S = {**T["measure"]}
    pct = [5 * k for k in range(1, 20)]
    w = [{"pct": p, "width_m": 2 * math.sqrt(p * (100 - p)) / 50} for p in pct]     # a made-up body: widths up to 2 m
    c = measure.condition(10, w, S)
    v = sum(math.pi * 0.5 / 3 * ((a / 2) ** 2 + a * b / 4 + (b / 2) ** 2) for a, b in zip([x["width_m"] for x in w], [x["width_m"] for x in w][1:]))
    assert c["volume_circle_m3"] == pytest.approx(v, rel=1e-3) and c["volume_note"] == ""
    trap = sum((a + b) / 2 * 0.5 for a, b in zip([x["width_m"] for x in w][3:13], [x["width_m"] for x in w][4:14]))
    assert c["sa_trapezoid_m2"] == pytest.approx(trap, rel=1e-3) and c["bai_trapezoid"] == pytest.approx(100 * trap / 25, rel=1e-3)
    # a parabola fits a parabolic outline exactly
    par = [{"pct": p, "width_m": 1 + 0.01 * p - 0.0001 * p * p} for p in pct]
    c = measure.condition(10, par, S)
    F = lambda x: x + 0.01 * x * x / 2 * 10 - 0.0001 * 100 * x ** 3 / 3     # x in meters along a 10 m body
    assert c["sa_parabola_m2"] == pytest.approx(F(7) - F(2), rel=1e-4)
    assert measure.condition(10, par, {**S, "volume_range": [0, 100]})["volume_m3"] > c["volume_m3"]          # the ends count, as zero width
    gone = [{**x, "width_m": None} if x["pct"] == 95 else x for x in par]
    assert measure.condition(10, gone, S)["volume_m3"] is None and "95%" in measure.condition(10, gone, S)["volume_note"]
    ell = measure.condition(10, par, {**S, "volume_method": "ellipse", "hw_ratios": {"5": 1.0, "95": 1.0}})
    assert ell["volume_ellipse_m3"] == pytest.approx(ell["volume_circle_m3"], rel=1e-9)


def test_volume_needs_enough_widths_and_grades_count_where_they_bear():
    S = {**T["measure"]}
    w = [{"pct": 5 * k, "width_m": 2.0 if 5 * k not in (25, 30, 35, 40, 45, 50, 55, 60, 65) else None} for k in range(1, 20)]
    c = measure.condition(10, w, S)          # only 20% and 70% measured in 20-70%: two widths
    assert c["volume_m3"] is None and "at least 3 widths from 20% to 70% (2 measured)" in c["volume_note"]
    assert measure.condition(10, w, {**S, "volume_min_widths": 2})["volume_m3"] is not None
    good = {g: 1 for g in ("focus", "straightness", "roll", "arch", "pitch", "length")}
    mk = lambda grades, L: {"type": "body_condition", "grades": grades, "grade_for": measure.grade_for({"grades": grades}, T), "length_m": L,
                            "kind": "animal", "animal": "a", "name": "", "widths_m": [], "condition": {"bai": 20.0}, "landmarks_m": {"eye_width_m": 1.0}, "complete": True,
                            "view": "top", "length_from": "rostrum", "length_to": "fluke_notch"}
    xs = [mk({**good, "width": 3}, 12.0), mk({**good, "width": 1}, 12.4), mk({**good, "width": 1, "roll": 3}, 12.2)]
    assert xs[0]["grade_for"] == {"length": 1, "body": 3, "landmarks": 1}
    S = measure.summary(xs, T, {"a": "A"})["animals"][0]
    assert (S["n_used"], S["n_used_body"], S["n_used_landmarks"]) == (3, 1, 2) and S["length_m"]["n"] == 3 and S["bai"]["n"] == 1
    assert measure.summary(xs, {**T, "measure": {**T["measure"], "exclude_grade": None}}, {"a": "A"})["animals"][0]["n_used_body"] == 3


def test_curve_and_along():
    c = measure.spline([[0, 0], [10, 10], [20, 0]])
    assert c[0] == [0, 0] and c[-1] == [20, 0] and [10, 10] in c and max(p[1] for p in c) == pytest.approx(10, abs=0.01)   # through every point
    assert measure.spline([[0, 0], [10, 0]]) == [[0, 0], [10, 0]]
    (x, y), (nx, ny) = measure.along([[0, 0], [10, 0], [10, 10]], 0.75)
    assert (x, y) == (10, 5) and (nx, ny) == (1, 0)
    assert measure.project([[0, 0], [10, 0]], (2.5, 3)) == pytest.approx(0.25)


def test_server_and_export(tmp_path, make_video, monkeypatch):
    from PIL import Image
    d = tmp_path / "data"
    make_video(d / "1B" / "DJI_1.MP4", n=300, fps=30, size=(640, 360), created="2026-08-14T20:42:20.000000Z")
    write_srt(d / "1B" / "DJI_1.SRT", T0 + 20, seconds=10)
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    H = {"X-App": "1"}

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None):
                r = await c.request(m, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            assert st["kinds"]["grades"][0]["letter"] == "A" and st["project"]["template"]["measure"]["calibration"][0]["known_m"] == 1.24
            f = st["project"]["flights"][0]
            fid, cid = f["id"], f["clips"][0]["id"]
            await call("PUT", "settings", {"annotator": ""})
            _, r = await call("POST", f"flight/{fid}/animals", {"label": ""})
            aid = r["animals"][0]["id"]
            body = {"kind": "animal", "type": "body_condition", "animal": aid, "clip": cid, "frame": 270, "media_s": 9.0,
                    "pts": [[320, 250], [322, 300], [320, 350]], "landmarks": {"rostrum": [320, 250], "blowholes": [320, 258], "fluke_notch": [320, 350]},  # low in the frame: the camera looks ahead here
                    "widths": {"step_pct": 5, "stations": [{"f": k / 20, "l": 6, "r": 7} for k in range(1, 20)]}, "grades": {"focus": 1, "roll": 2}}
            s, no = await call("POST", f"flight/{fid}/measurements", body)
            assert s == 400 and "annotator" in no["error"]
            await call("PUT", "settings", {"annotator": "Tester"})
            s, r = await call("POST", f"flight/{fid}/measurements", body)
            m = r["measurements"][0]
            assert s == 200 and m["annotator"] == "Tester" and m["length_m"] and m["condition"]["bai"] and m["camera"]["altitude_m"]
            s, r = await call("POST", f"flight/{fid}/measurements", {"kind": "calibration", "type": "rod", "clip": cid, "frame": 270, "media_s": 9.0, "pts": [[10, 330], [60, 330]]})
            # landmarks only, no midline yet: it's kept, and exported, but not counted
            s, r = await call("POST", f"flight/{fid}/measurements", {"kind": "animal", "type": "body_condition", "animal": m["animal"], "clip": cid, "frame": 270, "media_s": 9.0,
                                                                     "landmarks": {"rostrum": [100, 100], "blowholes": [130, 104]}})
            assert s == 200 and any(x["pts"] == [] and x["length_m"] is None and not x["complete"] for x in r["measurements"])
            s, r = await call("PATCH", f"flight/{fid}/measurements/{m['id']}", {"grades": {"focus": 3}})
            assert next(x for x in r["measurements"] if x["id"] == m["id"])["grade"] == 3
            s, r = await call("POST", f"flight/{fid}/follows", {"animal": aid, "start": {"clip": cid, "frame": 150, "media_s": 5.0}})
            w = r["follows"][0]
            assert r["follows"][0]["label"] == "A1"
            for k in range(5):
                s, r = await call("PUT", f"flight/{fid}/follows/{w['id']}/steps/{k}", {"clip": cid, "frame": 150 + 30 * k, "media_s": 5.0 + k, "state": "above",
                                                                                     "points": {"blowholes": [300 + 5 * k, 320]}, "heading": [[300, 300], [300, 340]]})
            assert s == 200 and len(r["steps"]) == 5 and r["steps"][2]["speed_mps"] is not None
            s, r = await call("POST", f"flight/{fid}/behaviors", {"follow": w["id"], "type": "blow", "clip": cid, "frame": 196, "media_s": 6.53})
            k = r["behaviors"][0]["step"]
            assert k in (1, 2) and next(x for x in r["steps"] if x["k"] == k)["behaviors"] == ["Blow"]
            s, r = await call("GET", f"flight/{fid}/metrics")
            assert r["summaries"][0]["blows"] == {"n": 1, "per_min": pytest.approx(12, rel=0.01), "per_min_in_view": pytest.approx(12, rel=0.01)}
            assert r["measurements"]["animals"][0]["n_used"] == 0        # a grade of 3 is left out
            for which in ("steps", "follows", "behaviors", "measurements", "widths", "all"):
                text = await (await c.get(f"/api/flight/{fid}/{which}.csv")).text()
                rows = list(csv.DictReader(io.StringIO(text)))
                assert rows, which
            text = await (await c.get(f"/api/flight/{fid}/measurements.csv")).text()
            row = next(r for r in csv.DictReader(io.StringIO(text)) if r["type"] == "body_condition")
            assert row["grade"] == "3" and row["width_50pct_m"] and row["bai"] and row["length_in_averages"] == "False" and row["orientation"] == "dorsal"
            import app.server as srv
            opened = []
            srv.open_folder = opened.append
            s, r = await call("POST", f"flight/{fid}/export", {"open": True})
            assert s == 400 and "Choose a folder" in r["error"]            # it asks where
            save = tmp_path / "saved here"; save.mkdir()
            s, r = await call("POST", f"flight/{fid}/export", {"open": True, "folder": str(save)})
            assert s == 200 and opened == [r["folder"]] and Path(r["folder"]).parent == save
            full = {str(x.relative_to(r["folder"])) for x in Path(r["folder"]).rglob("*.csv")}
            assert {"follows/steps.csv", "follows/follows.csv", "measurements/averages.csv", "all_annotations.csv", "frames.csv"} <= full
            # only the parts chosen (Export › Data), with the settings and README always
            s, part = await call("POST", f"flight/{fid}/export", {"open": False, "folder": str(save), "include": ["steps", "metrics"]})
            got = {str(x.relative_to(part["folder"])) for x in Path(part["folder"]).rglob("*") if x.is_file()}
            assert got == {"follows/steps.csv", "follows/step_points.csv", "follows/follows.csv", "measurements/averages.csv",
                           "measurements/calibration.csv", "settings.json", "README.txt"}
            assert "Chosen to export: Follow steps, Metrics" in (Path(part["folder"]) / "README.txt").read_text()
            assert (await call("POST", f"flight/{fid}/export", {"folder": str(save), "include": []}))[0] == 400
            assert (await call("POST", f"flight/{fid}/export", {"folder": str(save), "include": ["nope"]}))[0] == 400
            s1, r1 = await call("POST", f"flight/{fid}/steps.csv", {"folder": str(save)})
            s2, r2 = await call("POST", f"flight/{fid}/steps.csv", {"folder": str(save)})
            assert s1 == s2 == 200 and Path(r1["path"]).read_text().startswith("follow_id") and r2["path"].endswith("_steps_2.csv")
            from app import native
            asked = []
            monkeypatch.setattr(native, "choose_save", lambda start, name, prompt: asked.append((start, name)) or str(save / "mine"))
            s3, r3 = await call("POST", f"flight/{fid}/follows.csv", {"ask": True, "start": str(save)})
            assert s3 == 200 and r3["path"] == str(save / "mine.csv") and asked[0][1].endswith("_follows.csv")    # the computer's own Save dialog
            monkeypatch.setattr(native, "choose_save", lambda *a: None)
            assert (await call("POST", f"flight/{fid}/follows.csv", {"ask": True}))[1] == {"cancelled": True}

            def none(*a):
                raise native.Unavailable("no")
            monkeypatch.setattr(native, "choose_save", none)
            monkeypatch.setattr(native, "choose_folder", none)
            assert (await call("POST", f"flight/{fid}/follows.csv", {"ask": True}))[1] == {"unavailable": True}
            assert (await call("POST", "pick/folder", {"start": str(save)}))[1] == {"path": None, "unavailable": True}
            monkeypatch.setattr(native, "choose_folder", lambda start, prompt: start)
            assert (await call("POST", "pick/folder", {"start": str(save), "prompt": "x"}))[1] == {"path": str(save)}
            return r["folder"]
    out = Path(asyncio.run(go()))
    for p in ("README.txt", "settings.json", "follows/steps.csv", "follows/behaviors.csv", "follows/step_points.csv",
              "measurements/measurements.csv", "measurements/points.csv", "measurements/widths.csv", "measurements/images.csv", "measurements/averages.csv"):
        assert (out / p).is_file(), p
    imgs = sorted((out / "measurements" / "images").glob("*.jpg"))
    clean = next(p for p in imgs if "annotated" not in p.name and "body_condition" in p.name)
    im = Image.open(clean)
    assert im.size == (640, 360)
    gps = im.getexif().get_ifd(0x8825)
    assert gps[1] == "N" and float(gps[6]) > 5
    assert b"drone-dji:RelativeAltitude" in clean.read_bytes() and b"lk:PixelSizeMM" in clean.read_bytes()
    meta = json.loads(clean.with_suffix(".json").read_text())
    assert meta["focal_length_mm"] == 12.01 and meta["altitude_m"] > 5
    assert np.asarray(Image.open(str(clean).replace(".jpg", "_annotated.jpg"))).std() > 0
    pts = list(csv.DictReader((out / "measurements" / "points.csv").open()))
    assert {"midline 1", "blowholes", "width 10 left"} <= {p["point"] for p in pts}


def test_width_template_and_mirroring(tmp_path):
    W = dict(T["measure"]["width_template"]["pct_bl"])
    assert len(W) == 19 and W[35] == 22.4 and W[90] == W[85] == 3.9 and W[95] == W[70] == 13.6       # flukes past 85%
    bad = json.loads(json.dumps(T))
    bad["measure"]["width_template"]["pct_bl"] = [[5, 10]]
    with pytest.raises(AnnotationError, match="width template"):
        check_template(bad, {})
    bad["measure"]["width_template"]["pct_bl"] = [[5, 10], [120, 3]]
    with pytest.raises(AnnotationError):
        check_template(bad, {})
    s = Store(tmp_path, "f")
    a = s.add_animal({"label": "A"})
    m = s.add_measurement({"kind": "animal", "type": "body_condition", "animal": a["id"], "clip": "c", "frame": 50, "media_s": 1.66,
                           "pts": [[100, 100], [200, 100], [300, 100]]}, T, CLIPS, "HJ")
    s.update_measurement(m["id"], {"background": [[50, 300], [400, 20.5]]}, T, CLIPS)            # points on water, for training
    assert Store(tmp_path, "f").measurement(m["id"])["background"] == [[50, 300], [400, 20.5]]
    with pytest.raises(AnnotationError, match="number of points"):
        s.update_measurement(m["id"], {"background": [[1, 1]] * 21}, T, CLIPS)
    st = [{"f": k / 20, "l": 30, "r": 30, "mirrored": "r" if k == 3 else None} for k in range(1, 20)]
    s.update_measurement(m["id"], {"widths": {"step_pct": 5, "stations": st}}, T, CLIPS)
    got = Store(tmp_path, "f").measurement(m["id"])["widths"]["stations"]
    assert got[2]["mirrored"] == "r" and got[0]["mirrored"] is None
    with pytest.raises(AnnotationError, match="mirrored"):
        s.update_measurement(m["id"], {"widths": {"stations": [{"f": 0.5, "l": 1, "r": 1, "mirrored": "x"}]}}, T, CLIPS)


def test_the_log_file(tmp_path, monkeypatch):
    import logging
    from app import config
    root = logging.getLogger()
    keep = list(root.handlers)
    try:
        from app import diag
        path = config.setup_logging()
        diag.log_startup("/somewhere")
        logging.getLogger("app.server").info("GET /api/x refused: something")
        logging.getLogger("aiohttp.access").info("every request, not wanted")
        for hd in root.handlers:
            hd.flush()
        text = path.read_text(encoding="utf-8")
        assert path.parent == config.settings_dir() / "logs" and "starting: Python" in text and "packages aiohttp" in text and "refused: something" in text
        assert "every request" not in text
    finally:
        import sys
        sys.excepthook = sys.__excepthook__
        for hd in root.handlers[:]:
            if hd not in keep:
                root.removeHandler(hd)
                hd.close()


def test_side_views_measure_heights_and_keep_their_span():
    """From the side the midline ends at the insertion by default; its measures across are heights; it isn't body condition and is
    averaged apart from views from above, with the landmarks its length runs between."""
    from app import annotations
    assert annotations.midline_for({"orientation": "left"}) == ["rostrum", "insertion"]
    assert annotations.midline_for({"orientation": "dorsal"}) == ["rostrum", "blowholes", "insertion", "fluke_notch"]
    assert annotations.midline_for({"orientation": "dorsal", "midline": ["rostrum", "insertion"]}) == ["rostrum", "insertion"]
    s = annotations.Store.__new__(annotations.Store)
    with pytest.raises(annotations.AnnotationError):
        s._measure_fields({"type": "body_condition", "kind": "animal"}, {"midline": ["rostrum"]}, T, {}, partial=True)
    x = {"type": "body_condition", "kind": "animal"}
    s._measure_fields(x, {"midline": ["fluke_notch", "rostrum", "insertion"]}, T, {}, partial=True)
    assert x["midline"] == ["rostrum", "insertion", "fluke_notch"]          # in body order
    lm = {"rostrum": [0, 0], "insertion": [80, 0], "fluke_notch": [100, 0]}
    assert measure.span({"orientation": "left", "landmarks": lm, "pts": [[0, 0], [80, 0]]}) == ("rostrum", "insertion")
    assert measure.span({"orientation": "dorsal", "landmarks": lm, "pts": [[0, 0], [100, 0]]}) == ("rostrum", "fluke_notch")
    assert measure.span({"orientation": "dorsal", "landmarks": {"rostrum": [0, 0]}, "pts": [[0, 0], [100, 0]]}) == (None, None)
    good = {d["id"]: 1 for d in annotations.GRADES}
    mk = lambda view, to, L: {"type": "body_condition", "grades": good, "grade_for": measure.grade_for({"grades": good}, T), "length_m": L,
                              "kind": "animal", "animal": "a", "name": "", "widths_m": [{"pct": 50, "width_m": 2.0, "pct_of_length": 20}],
                              "condition": {"bai": 20.0} if view == "top" and to == "fluke_notch" else None, "landmarks_m": {},
                              "complete": True, "view": view, "length_from": "rostrum", "length_to": to}
    S = measure.summary([mk("top", "fluke_notch", 12.0), mk("side", "insertion", 10.0), mk("side", "insertion", 10.2)], T, {"a": "A"})["animals"]
    assert [(g["view"], g["cross"], g["length_to"], g["body_condition"], g["n"]) for g in S] == \
        [("top", "width", "fluke_notch", True, 1), ("side", "height", "insertion", False, 2)]
    assert S[0]["bai"]["n"] == 1 and S[1]["bai"]["n"] == 0 and S[1]["length_m"]["mean"] == pytest.approx(10.1)
