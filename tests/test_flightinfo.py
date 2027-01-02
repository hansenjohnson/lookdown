"""Setup › Flight's metadata from the survey's flight list (an .xlsx read without other packages, or a CSV), Fit to horizon's
pitch and roll correction, and batch log-video synchronization."""
import asyncio
import json
import math
import zipfile

import numpy as np
from aiohttp.test_utils import TestClient, TestServer

from app import flightlist, geo, horizon
from app.server import App
from test_status import setup_flight

H = {"X-App": "1"}
HEAD = ["Date", "Flight No", "UAS", "PIC", "VO", "Takeoff time", "Sample Type", "Flight Record File", "Group size", "Notes"]
ROWS = [[46201, "1P", "Kraus", "HDJ", "ELM", 0.6215277777777778, "Photogrammetry", "Jul-4th-2026-08-50AM-Flight-Airdata.csv", 1, "Lacrosse"],
        [46248, "1B", "Fin", "AMW", "GCP", 0.7375, "Blow", "Aug-14th-2026-05-42PM-Flight-Airdata.csv", "NA", "4 blows"]]


def write_xlsx(path, head, rows):
    """A minimal workbook as Excel writes one: shared strings, a date style (14) and a time style (20)."""
    strings = []

    def s(v):
        if v not in strings:
            strings.append(v)
        return strings.index(v)

    def cell(r, c, v, style=None):
        ref = f"{chr(65 + c)}{r}"
        if isinstance(v, str):
            return f'<c r="{ref}" t="s"><v>{s(v)}</v></c>'
        return f'<c r="{ref}"{f" s={chr(34)}{style}{chr(34)}" if style else ""}><v>{v}</v></c>'
    xml_rows = ["<row r=\"1\">" + "".join(cell(1, i, h) for i, h in enumerate(head)) + "</row>"]
    for n, r in enumerate(rows, 2):
        xml_rows.append(f'<row r="{n}">' + "".join(cell(n, i, v, 1 if i == 0 else 2 if i == 5 else None) for i, v in enumerate(r)) + "</row>")
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/styles.xml", f'<styleSheet {ns}><cellXfs count="3"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="20"/></cellXfs></styleSheet>')
        z.writestr("xl/sharedStrings.xml", f'<sst {ns}>' + "".join(f"<si><t>{x}</t></si>" for x in strings) + "</sst>")
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(xml_rows)}</sheetData></worksheet>')


def test_reading_a_flight_list(tmp_path):
    write_xlsx(tmp_path / "list.xlsx", HEAD, ROWS)
    t = flightlist.read(tmp_path / "list.xlsx")
    assert t["rows"][0]["Date"] == "2026-06-28" and t["rows"][1]["Takeoff time"] == "17:42" and t["rows"][1]["UAS"] == "Fin"
    assert t["fields"] == {"date": "Date", "flight_no": "Flight No", "drone": "UAS", "pilot": "PIC", "observer": "VO", "takeoff": "Takeoff time",
                           "purpose": "Sample Type", "log_file": "Flight Record File", "notes": "Notes"}
    rec = {"name": "2026-08-14-NEA-DR 1B", "log": {"path": "logs/Aug-14th-2026-05-42PM-Flight-Airdata.csv"}}
    assert flightlist.match(t, rec, None, -3) == (1, "its log file’s name")
    m = flightlist.metadata(t, 1, {"cruise": "GSL 2026", "pilot": "HDJ"})
    got = {x["key"]: (x["value"], x["source"]) for x in m["fields"]}
    assert got["drone"] == ("Fin", "list") and got["pilot"] == ("HDJ", "typed") and got["cruise"] == ("GSL 2026", "typed") and got["area"] == ("", "")
    assert m["extra"] == []                  # "Group size" is NA there: left out
    (tmp_path / "list.csv").write_text("Date,Flight No,Drone,Pilot\n2026-08-14,1B,Fin,AMW\n")
    t2 = flightlist.read(tmp_path / "list.csv")
    assert flightlist.match(t2, {"name": "2026-08-14-NEA-DR 1B"}, 1786740000.0, -3) == (0, "its date and flight number")


def test_metadata_in_setup_and_exports(tmp_path, make_video):
    d = setup_flight(tmp_path, make_video)
    write_xlsx(d / "Flight log.xlsx", HEAD, ROWS)

    async def go():
        async with TestClient(TestServer(App().build())) as c:
            async def call(m, path, body=None):
                r = await c.request(m, "/api/" + path, json=body, headers=H)
                return r.status, await r.json()
            await call("POST", "project/new", {"name": "P", "data_root": str(d)})
            _, found = await call("POST", "scan", {})
            _, st = await call("POST", "flights", {"flights": found["flights"]})
            f = st["project"]["flights"][0]
            _, M = await call("GET", f"flight/{f['id']}/meta")
            assert M["list"] is None and M["fields"][0]["value"] == ""
            _, got = await call("GET", "project/flight-lists")
            assert got["files"] == ["Flight log.xlsx"]
            await call("PUT", "project/flight-list", {"path": "Flight log.xlsx"})
            _, M = await call("GET", f"flight/{f['id']}/meta")
            vals = {x["key"]: x["value"] for x in M["fields"]}
            assert M["row"] == 1 and M["how"] == "its log file’s name" and vals["drone"] == "Fin" and vals["purpose"] == "Blow"
            before = review_fp = st["project"]["flights"][0].get("reviewed")
            _, st = await call("PATCH", f"flight/{f['id']}", {"meta": {"cruise": "GSL 2026", "bogus": "x"}})
            assert st["project"]["flights"][0]["meta"] == {"cruise": "GSL 2026"} and before == review_fp
            # Setup › Review checks the metadata; a change to it after the review shows
            _, rv = await call("GET", f"flight/{f['id']}/readiness")
            item = next(x for x in rv["items"] if x["id"] == "metadata")
            assert item["name"] == "Metadata checked" and item["state"] == "ok" and "row 3" in item["detail"], item
            _, st = await call("POST", f"flight/{f['id']}/review", {"reviewed": True, "annotator": "HJ"})
            assert st["project"]["flights"][0]["reviewed"]["stale"] is False
            _, st = await call("PATCH", f"flight/{f['id']}", {"list_row": 0})
            assert st["project"]["flights"][0]["reviewed"]["stale"] is True
            _, M = await call("GET", f"flight/{f['id']}/meta")
            assert {x["key"]: x["value"] for x in M["fields"]}["drone"] == "Kraus" and M["how"] == "chosen"
            out = tmp_path / "out"
            out.mkdir()
            s, r = await call("POST", f"flight/{f['id']}/export", {"folder": str(out), "include": ["metrics"]})
            assert s == 200, r
            meta = json.loads(open(f"{r['folder']}/settings.json").read())["metadata"]
            assert meta["drone"] == "Kraus" and meta["cruise"] == "GSL 2026"
            # batch log-video synchronization: none of these clips can be read for movement here, so none matched
            _, mo = await call("GET", "project/motion")
            assert mo["flights"][0]["state"] == "not_matched"
    asyncio.run(go())


def _horizon_pixels(cam, heading, pitch, roll, height, n=4):
    """Where the real horizon is in the picture, for a camera pointing this way (no lens distortion)."""
    rot, dip, out = geo.rotation(heading, pitch, roll), math.radians(horizon.dip_deg(height)), []
    for a in np.linspace(-25, 25, n):
        az = math.radians(heading + a)
        d = np.array([math.sin(az) * math.cos(dip), math.cos(az) * math.cos(dip), math.sin(dip)])
        c = rot.T @ d
        out.append([cam.f * c[0] / c[2] + cam.cx, cam.f * c[1] / c[2] + cam.cy])
    return out


def test_fit_to_horizon():
    """Marks of the real horizon on frames whose log pitch is 1.2° too high and roll 0.4° off give back the correction; with
    a field of view that is off, frames at two tilts suggest its scale."""
    cam = geo.Camera.from_lens(3840, 2160, 12.3, 17.3)
    true = [(10.0, -12.0, 0.0), (80.0, -25.0, 0.0)]
    marks = [{"heading": h, "pitch": p + 1.2, "roll": r - 0.4, "cam": cam, "dip": horizon.dip_deg(30), "pts": _horizon_pixels(cam, h, p, r, 30)}
             for h, p, r in true]
    pr, res = horizon._solve(marks, (0, 1))
    assert abs(pr[0] + 1.2) < 0.01 and abs(pr[1] - 0.4) < 0.01 and np.abs(res).max() < 0.01
    wide = geo.Camera(cam.width, cam.height, cam.f * 1.08, cam.cx, cam.cy)        # the real lens is 8% longer than set
    marks = [{**m, "pts": _horizon_pixels(wide, h, p, r, 30)} for m, (h, p, r) in zip(marks, true)]
    p3, res3 = horizon._solve(marks, (0, 1, 2))
    assert abs(p3[2] - 1.08) < 0.01 and abs(p3[0] + 1.2) < 0.05


def test_local_time_from_where_the_flight_was(tmp_path, make_video):
    """The time zone at a place (land, territorial waters, and the nearest coast's offshore), and a flight's local time by
    default from its log's position on its date, apart from the camera's clock."""
    from app import timezones
    assert timezones.zone_at(47.71, -63.53) == "America/Moncton"            # the Gulf of St. Lawrence
    assert timezones.zone_at(43.0, -69.0) == "America/New_York"             # the Gulf of Maine, beyond territorial waters
    assert timezones.zone_at(36.0, -40.0) == "Etc/GMT+3"                    # mid-Atlantic: the nautical zone
    assert timezones.zone_at(-34.5, 19.0) == "Africa/Johannesburg"
    summer, winter = 1786641654, 1798700000                                 # August and December 2026
    assert timezones.local_at(47.71, -63.53, summer)["offset_h"] == -3 and timezones.local_at(47.71, -63.53, winter)["offset_h"] == -4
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
            st = await (await c.get("/api/state", headers={**H, "X-Flight": f["id"]})).json()      # the flight worked out
            f = st["project"]["flights"][0]
            where = f["position_tz"]
            assert where and where["zone"] and f["local_h"] == where["offset_h"]
            s, _ = await call("PATCH", f"flight/{f['id']}", {"local_tz_h": 2})
            assert s == 400                          # no separate setting: local time is where the flight was
    asyncio.run(go())
