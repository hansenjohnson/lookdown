"""Metrics › Project: the metrics of every flight of a project together, and of each identified individual (EGNO) across
flights. Flights that haven't been started are left out.

Each flight's results are worked out as in Metrics › This flight (metrics.summaries, measure.compute_all), from its setup and
its annotations, and kept until either changes. The same is used for a team's results (one row per flight and analyst).
"""
from __future__ import annotations

import csv
import io

import numpy as np

from . import measure, metrics


def _st(v):
    v = [x for x in v if x is not None]
    if not v:
        return {"n": 0, "mean": None, "sd": None}
    a = np.array(v, float)
    return {"n": len(v), "mean": round(float(a.mean()), 4), "sd": round(float(a.std(ddof=1)), 4) if len(v) > 1 else None}


def egno(a: dict | None) -> str:
    """An animal's EGNO, as typed but without stray spaces (so "1234 " and "1234" are one individual)."""
    return str((a or {}).get("catalog") or "").strip()


def one_flight(F, store, template: dict, extra: dict | None = None) -> dict:
    """A flight's row (follows: time, blows; measurements) and its complete body condition measurements with their EGNO."""
    animals = {a["id"]: a["label"] for a in store.data["animals"]}
    by_id = {a["id"]: a for a in store.data["animals"]}
    rows = metrics.step_rows(F, store, template, animals)
    behs = metrics.behavior_rows(F, store, template, animals)
    sums = metrics.summaries(F, store, template, rows, behs, animals)
    meas = measure.compute_all(F, store, template)
    dur = sum(s["duration_s"] or 0 for s in sums)
    blows = sum(s["blows"]["n"] for s in sums)
    in_view = sum(s["time_in_view_s"] or 0 for s in sums)
    worst = template["measure"].get("exclude_grade")
    bc = [m for m in meas if m.get("type") == "body_condition"]
    st = store.status()
    row = {"flight": F.rec["name"], "flight_id": F.rec["id"], "status": st["name"], "marked_by": st["by"], **(extra or {}),
           "animals": len(store.data["animals"]), "identified": sum(1 for a in store.data["animals"] if egno(a)),
           "follows": len(sums), "follow_s": round(dur, 1), "time_above_s": round(sum(s["time_above_s"] for s in sums), 1),
           "time_below_s": round(sum(s["time_below_s"] for s in sums), 1), "time_out_s": round(sum(s["time_out_s"] for s in sums), 1),
           "blows": blows, "blows_per_min": round(blows / (dur / 60), 3) if dur else None,
           "blows_per_min_in_view": round(blows / (in_view / 60), 3) if in_view else None,
           "body_condition": len(bc), "body_condition_complete": sum(1 for m in bc if m.get("complete")),
           "calibration": sum(1 for m in meas if m.get("kind") == "calibration")}
    cal = [m["error_pct"] for m in meas if m.get("kind") == "calibration" and m.get("error_pct") is not None]
    sp = lambda s: (s.get("swim_speed_mps") or {}).get("all", {}).get("median") if isinstance(s.get("swim_speed_mps"), dict) else None
    # what opens under the flight's row: each follow, each body condition measurement, and its calibration
    row["detail"] = {
        "follows": [{"label": s["label"], "animal": s["animal"], "egno": egno(by_id.get(s["animal_id"])), "duration_s": s["duration_s"],
                     "time_above_s": s["time_above_s"], "time_below_s": s["time_below_s"], "time_out_s": s["time_out_s"],
                     "blows": s["blows"]["n"], "blows_per_min": s["blows"]["per_min"], "swim_speed_mps": sp(s), "open": s["open"]} for s in sums],
        "body_condition": [{"field_id": (by_id.get(m.get("animal")) or {}).get("label", "?"), "egno": egno(by_id.get(m.get("animal"))),
                            "utc": m.get("utc"), "view": m.get("view"), "complete": bool(m.get("complete")), "grade": m.get("grade"),
                            "length_m": m.get("length_m"), "bai": m.get("bai"), "volume_m3": m.get("volume_m3")} for m in bc],
        "calibration": {"n": len(cal), "mean_error_pct": round(sum(cal) / len(cal), 2) if cal else None},
        "marked_at": st["at"]}
    individual = []
    for m in bc:
        if not (m.get("complete") and m.get("body_condition")):
            continue
        a = by_id.get(m.get("animal"))
        individual.append({"egno": egno(a), "field_id": (a or {}).get("label", "?"), "flight": F.rec["name"], "flight_id": F.rec["id"],
                           **(extra or {}), "utc": m.get("utc"),
                           "length_m": m.get("length_m") if measure.usable(m, "length", worst) else None,
                           "bai": m.get("bai") if measure.usable(m, "body", worst) else None,
                           "volume_m3": m.get("volume_m3") if measure.usable(m, "body", worst) else None})
    return {"row": row, "measurements": individual}


def combine(parts: list[dict]) -> dict:
    """Every flight's row, and each EGNO's body condition across flights (unidentified animals counted apart)."""
    flights = [x["row"] for x in parts]
    ms = [m for x in parts for m in x["measurements"]]
    by = {}
    for m in ms:
        if m["egno"]:
            by.setdefault(m["egno"], []).append(m)
    individuals = []
    for e, xs in sorted(by.items()):
        individuals.append({"egno": e, "flights": len({m["flight_id"] for m in xs}), "measurements": len(xs),
                            "length_m": _st([m["length_m"] for m in xs]), "bai": _st([m["bai"] for m in xs]),
                            "volume_m3": _st([m["volume_m3"] for m in xs]),
                            "first_utc": min((m["utc"] for m in xs if m["utc"]), default=None),
                            "last_utc": max((m["utc"] for m in xs if m["utc"]), default=None)})
    tot = {"flights": len(flights), "follows": sum(f["follows"] for f in flights), "follow_s": round(sum(f["follow_s"] for f in flights), 1),
           "blows": sum(f["blows"] for f in flights), "body_condition_complete": sum(f["body_condition_complete"] for f in flights),
           "individuals": len(individuals), "unidentified": sum(1 for m in ms if not m["egno"])}
    fs = tot["follow_s"]
    tot["blows_per_min"] = round(tot["blows"] / (fs / 60), 3) if fs else None
    return {"flights": flights, "individuals": individuals, "measurements": ms, "totals": tot}


def csv_text(rows: list[dict], columns: list[str] | None = None) -> str:
    """Rows of dicts as CSV; a summary {n, mean, sd} becomes three columns."""
    flat = []
    for r in rows:
        f = {}
        for k, v in r.items():
            if k == "detail":                   # what the page opens under a flight's row: not a column
                continue
            if isinstance(v, dict) and "mean" in v:
                f.update({f"{k}_n": v["n"], f"{k}_mean": v["mean"], f"{k}_sd": v["sd"]})
            else:
                f[k] = v
        flat.append(f)
    cols = columns or list(dict.fromkeys(k for r in flat for k in r))
    out = io.StringIO()
    w = csv.DictWriter(out, cols, lineterminator="\n", extrasaction="ignore")
    w.writeheader()
    for r in flat:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in cols})
    return out.getvalue()
