"""Ready to analyze: a flight's setup checked before anyone annotates it (Setup › Flight), and marked reviewed.

The checklist is worked out from what the program already knows of the flight: its videos, logs, clocks, heights, heading
and calibration. Marking it reviewed records who did and when, and a fingerprint of the setup, so a later change to the setup
shows as changed since the review. In a team, only reviewed flights are published.
"""
from __future__ import annotations

import hashlib
import json
import time

from . import measure

LEVEL = {"good": "ok", "fair": "warn", "poor": "warn", "none": "missing"}
# what in a flight's record isn't setup (and so doesn't make a review out of date)
NOT_SETUP = ("reviewed", "published", "name", "notes", "position_tz")       # (metadata is checked in the review, so a change to it shows)


def fingerprint(rec: dict) -> str:
    """A short fingerprint of a flight's setup: everything in its record but its name, notes, review and publishing."""
    s = json.dumps({k: v for k, v in rec.items() if k not in NOT_SETUP}, sort_keys=True, default=str)
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def review_state(rec: dict) -> dict | None:
    """{by, at, stale} for a reviewed flight (stale: its setup has changed since), or None."""
    r = rec.get("reviewed")
    if not r:
        return None
    return {"by": r.get("by", ""), "at": r.get("at"), "stale": r.get("setup") != fingerprint(rec)}


def mark(rec: dict, who: str, on: bool = True) -> None:
    if on:
        rec["reviewed"] = {"by": who, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "setup": fingerprint(rec)}
    else:
        rec.pop("reviewed", None)


def checklist(p, F, store, template) -> list[dict]:
    """[{id, name, state (ok, warn, missing or na), detail}] for flight F."""
    out = []

    def add(i, name, state, detail=""):
        out.append({"id": i, "name": name, "state": state, "detail": detail})
    rec = F.rec
    gone = [c["name"] for c in F.all_clips() if not p.path(c["path"]).is_file()]
    add("videos", "Videos", "missing" if gone else "ok", f"Not there: {', '.join(gone)}" if gone else f"{len(rec['clips'])} clips, all there")
    marks = [c["name"] for c in rec["clips"] if c.get("anchor")]
    cam = F.sync["camera"]
    add("clock", "Clock (GPS clock mark)", "ok" if marks else "warn",
        f"Marked in {', '.join(marks)}" if marks else f"No GPS clock mark: {cam['how'].lower()}")
    if not F.log:
        add("log", "Flight log", "missing", "No flight log: positions, heights and headings can't be worked out")
    else:
        lg = F.sync["log"]
        add("log", "Flight log", LEVEL.get(lg.get("level"), "warn"), f"{rec['log']['path'].split('/')[-1]}: {lg['how']} (±{lg['sigma_s']:.2f} s)")
    if rec.get("match_note"):
        add("match", "Finding flights said", "warn", f"Check: {rec['match_note']} (Setup › Sync)")
        add("motion", "Matched to the picture's movement", "ok" if rec.get("motion") else "warn",
            "Done" if rec.get("motion") else "Not done (Setup › Sync › Match): it times the log to about a tenth of a second")
        for n in lg.get("notes") or []:
            if "differs" in n:
                add("motion_check", "Log timing check", "warn", n)
    h = F.summary()["height"]
    if h.get("launch_assumed"):
        add("height", "Camera height", "warn", f"Launch height not entered (taken as {h['launch_m']:.1f} m); height from {h['source']}")
    else:
        add("height", "Camera height", "ok", f"From {h['source']}, launch height {h['launch_m']:.2f} m")
    if rec.get("lidar"):
        used = h.get("used")
        add("lidar", "Lidar", "ok" if used else "warn", f"{used} good readings" if used else "No good readings used")
    if rec.get("vessel"):
        v = F.vessel_summary() if F.vessel else None
        add("vessel", "Vessel track", "ok" if v and v["covers"] and not v.get("gap_in_flight") else "warn",
            "Covers the flight" if v and v["covers"] and not v.get("gap_in_flight") else "Doesn't cover all of the flight, or has a gap in it" if v else "Can't be read")
    hc = F.heading_check() if F.log else None
    if hc and hc.get("looks"):
        ref = F.rec.get("heading_ref") or F.profile.get("heading_ref", "true")
        agrees = hc["looks"] == ref or (ref == "true" and hc["looks"] == "true")
        add("heading", "Heading", "ok" if agrees and abs(hc.get("after_correction", 0)) < 5 else "warn",
            f"Looks {hc['looks']}, treated as {ref}; within {abs(hc.get('after_correction', 0)):.1f}° of the GPS track after correction")
    cal = [m for m in measure.compute_all(F, store, template) if m.get("kind") == "calibration" and m.get("error_pct") is not None]
    if cal:
        e = sum(m["error_pct"] for m in cal) / len(cal)
        add("calibration", "Calibration", "ok" if abs(e) <= 5 else "warn", f"{len(cal)} measured, {e:+.1f}% on average")
    else:
        add("calibration", "Calibration", "na", "No calibration object measured")
    try:
        M = p.flight_meta(rec["id"])
        got = [x["name"] for x in M["fields"] if x["value"]]
        src = f"from the flight list (row {M['row'] + 2})" if M.get("row") is not None else "typed in" if got else ""
        add("metadata", "Metadata checked", "ok" if got else "warn",
            f"{len(got)} of {len(M['fields'])} filled, {src}: check them in Setup › Flight" if got else "None: fill it in, or choose the flight list (Setup › Flight)")
    except Exception as e:
        add("metadata", "Metadata checked", "warn", f"The flight list can't be read: {e}")
    for n in dict.fromkeys(F.problems):
        add("problem", "Note", "warn", n)
    return out
