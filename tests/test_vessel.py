import math

import numpy as np
import pytest

from app import vessel
from app.importers import identify, read, vessel_track

LAT0, LON0 = 47.8, -63.9
N, E = 111132.95 - 559.82 * math.cos(2 * math.radians(LAT0)), 111412.84 * math.cos(math.radians(LAT0))


def write(path, rows, time_col="TrkTime (ADT)", extra=True):
    path.parent.mkdir(parents=True, exist_ok=True)
    head = [time_col, "TrkLatitude", "TrkLongitude", "TrkAltitude (m)", "HeadingPlatTrue (M)", "PlatformSpeed (kts)"] + (["SIGHT NOTES"] if extra else [])
    with open(path, "w", encoding="utf-8") as f:
        f.write(",".join(head) + "\n")
        for t, la, lo in rows:
            f.write(",".join([t, f"{la:.8f}", f"{lo:.8f}", "13.5", "999", "99"] + ([""] if extra else [])) + "\n")
    return path


def test_reads_only_time_and_position_with_the_zone_from_the_column(tmp_path):
    p = write(tmp_path / "2026-08-14-CWI-NEA.csv", [("2026-08-14T17:42:00.8", LAT0, LON0), ("2026-08-14T17:42:30.8", LAT0 + 1e-4, LON0),
                                                    ("2026-08-14T17:42:30.8", LAT0 + 2e-4, LON0), ("2026-08-14T17:43", LAT0 + 3e-4, LON0)])
    assert identify(p) == ("vessel", "vessel_track")
    d = read("vessel", "vessel_track", p)
    assert d["t"][0] == pytest.approx(1786740120.8) and len(d["t"]) == 3 and d["meta"]["zone_h"] == -3 and d["meta"]["zone_source"] == "column"
    assert set(d) == {"t", "lat", "lon", "meta"} and d["lat"][1] == pytest.approx(LAT0 + 1e-4)            # the same time twice: the first
    q = write(tmp_path / "b.csv", [("2026-08-14T20:42:00Z", LAT0, LON0), ("2026-08-14T20:42:30Z", LAT0, LON0)], time_col="TrkTime")
    assert read("vessel", "vessel_track", q)["meta"]["zone_source"] == "times" and read("vessel", "vessel_track", q)["t"][0] == pytest.approx(1786740120)
    r = write(tmp_path / "c.csv", [("2026-08-14 20:42:00", LAT0, LON0), ("2026-08-14 20:42:30", LAT0, LON0)], time_col="Trk Time")
    got = read("vessel", "vessel_track", r)
    assert got["meta"]["zone_source"] == "assumed" and "UTC" in got["meta"]["notes"][0] and got["t"][0] == pytest.approx(1786740120)
    assert vessel_track.zone_of("TrkTime (UTC-3)") == -3 and vessel_track.zone_of("TrkTime (AST)") == -4 and vessel_track.zone_of("TrkTime") is None


def track(seconds=600, step=30.0, speed=4.0, course=90.0, gap=None, start=1000.0):
    t = np.arange(start, start + seconds + 1e-9, step)
    if gap:
        t = t[(t < gap[0]) | (t > gap[1])]
    d = (t - start) * speed
    x, y = d * math.sin(math.radians(course)), d * math.cos(math.radians(course))
    return {"t": t, "lat": LAT0 + y / N, "lon": LON0 + x / E, "meta": {}}


def test_position_speed_course_and_gaps():
    V = vessel.Track(track(gap=(1300, 1500)))
    v = V.at(1100)
    assert v["speed"] == pytest.approx(4, rel=0.01) and v["course"] == pytest.approx(90, abs=0.5) and v["sigma_m"] == pytest.approx(vessel.GPS_M, abs=0.5)
    assert (v["lon"] - LON0) * E == pytest.approx(400, abs=1)
    assert V.at(1400) is None and V.at(900) is None and V.at(1550) is not None        # not across a gap, nor outside
    assert vessel.Track(track(), offset_s=60).at(1100)["lon"] == pytest.approx(LON0 + 160 / E, abs=1e-6)       # the clock correction


def test_turns_make_the_position_less_sure():
    a, b = track(300, course=0), track(300, course=90, start=1300)
    joined = {"t": np.concatenate([a["t"], b["t"][1:]]), "lat": np.concatenate([a["lat"], b["lat"][1:] + (a["lat"][-1] - LAT0)]),
              "lon": np.concatenate([a["lon"], b["lon"][1:]]), "meta": {}}
    v = vessel.Track(joined).at(1315)
    assert "turning" in v["flags"] and v["sigma_m"] > 10


def test_measures_toward_a_whale_and_the_drone():
    V = vessel.Track(track(course=90))           # heading east at 4 m/s
    v = V.at(1100)
    w = vessel.whale_measures(v, v["lat"], v["lon"] + 200 / E, heading=270.0)     # 200 m dead ahead, facing the vessel
    assert w["vessel_whale_m"] == pytest.approx(200, abs=0.5) and w["bearing_vessel_to_whale_deg"] == pytest.approx(90, abs=0.5)
    assert w["vessel_course_rel_whale_deg"] == pytest.approx(0, abs=0.5) and w["vessel_toward_whale_mps"] == pytest.approx(4, abs=0.05)
    assert w["vessel_rel_whale_heading_deg"] == pytest.approx(0, abs=0.5)          # the vessel is straight ahead of the whale
    w = vessel.whale_measures(v, v["lat"] + 100 / N, v["lon"], heading=None)       # to the north, heading unknown
    assert w["vessel_course_rel_whale_deg"] == pytest.approx(90, abs=0.5) and w["vessel_rel_whale_heading_deg"] is None and w["vessel_toward_whale_mps"] == pytest.approx(0, abs=0.05)
    d = vessel.drone_measures(v, v["lat"] - 50 / N, v["lon"])
    assert d["vessel_drone_m"] == pytest.approx(50, abs=0.2) and d["bearing_vessel_to_drone_deg"] == pytest.approx(180, abs=0.5) and d["bearing_drone_to_vessel_deg"] == pytest.approx(0, abs=0.5)
    assert set(vessel.whale_measures(None, 1, 1, 1)) >= {m["id"] for m in vessel.WHALE_MEASURES}


def test_launch_and_landing_check_the_vessels_clock():
    V = vessel.Track(track(1200, course=0), offset_s=0)
    # the drone took off at 1200 and landed at 1800, from a spot 20 m to the right of the antenna; the vessel's clock is 15 s slow
    late = vessel.Track(track(1200, course=0), offset_s=-15)
    log = {"t": np.arange(1200, 1800.01, 0.1)}
    up = (log["t"] > 1205) & (log["t"] < 1795)
    log["height"] = np.where(up, 30.0, 0.0)
    pos = [V.at(u) for u in log["t"]]
    log["lat"] = np.array([p["lat"] for p in pos])
    log["lon"] = np.array([p["lon"] for p in pos]) + 20 / E
    got = vessel.launch_check(late, log, 0.0)
    a, b = got["points"]
    assert a["what"] == "takeoff" and a["closest_m"] == pytest.approx(20, abs=1) and a["clock_s"] == pytest.approx(15, abs=1)
    assert b["clock_s"] == pytest.approx(15, abs=1) and got["suggested_offset_s"] == pytest.approx(15, abs=1)
    still = vessel.Track(track(1200, speed=0.2), offset_s=0)
    assert vessel.launch_check(still, log, 0.0)["points"][0]["clock_note"]


def test_found_with_flights_and_in_the_steps(tmp_path, make_video):
    """A vessel track in the data folder is matched to the flight its times cover; follow steps and the series carry it."""
    from datetime import datetime, timedelta, timezone

    from conftest import T0, write_airdata, write_srt

    from app import metrics
    from app.project import Project
    d = tmp_path / "data"
    make_video(d / "2026-08-14" / "1B" / "DJI_1.MP4", n=300, fps=30)
    write_srt(d / "2026-08-14" / "1B" / "DJI_1.SRT", T0 - 10, seconds=100)
    write_airdata(d / "logs" / "Aug-14th-2026-05-42PM-Flight-Airdata.csv")
    adt = lambda u: (datetime.fromtimestamp(u, timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-5]   # noqa: E731
    write(d / "effort" / "2026-08-14-CWI-NEA.csv", [(adt(T0 - 600 + 30 * i), 47.7995 + 1e-5 * i, -63.8895) for i in range(60)])
    p = Project.new("V", d)
    s = p.scan()
    f = s["flights"][0]
    assert f["vessel"] == {"path": "effort/2026-08-14-CWI-NEA.csv", "importer": "vessel_track"} and s["vessels"]
    p.add_flights(s["flights"])
    fid = p.data["flights"][0]["id"]
    F = p.flight(fid)
    vs = F.vessel_summary()
    assert vs["covers"] and vs["zone_h"] == -3 and vs["launch"]["points"][0]["what"] == "takeoff"
    se = F.series()
    assert se["vessel"]["track"]["utc"] and any(x is not None for x in se["vessel"]["vessel_drone_m"])
    assert "vessel_whale_m" in metrics.STEP_COLUMNS and "vessel_closest_m" in metrics.FOLLOW_COLUMNS
    p.update_flight(fid, {"vessel_offset_s": 12})
    assert p.flight(fid).vessel_summary()["offset_s"] == 12
    p.update_flight(fid, {"vessel": None})
    assert p.flight(fid).vessel is None
