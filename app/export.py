"""Export a flight's analysis to a folder: follows and measurements in detail, and for each measurement two pictures:
the frame at full resolution with nothing drawn on it (its camera details in its EXIF and XMP metadata, and beside it in a
JSON file), and the same frame with the measurement drawn on it.

Coordinates on the water (east_m, north_m) are meters east and north of the point straight below the camera.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import __version__, branding, measure, metrics, vessel
from .annotations import GRADES, LANDMARKS, stations

README = """{name} export of {flight}
Made {made} with {app} {version}.
Status of the flight's annotations: {status}.
Chosen to export: {chosen}. Files of the parts not chosen aren't in this folder.

Times are UTC (ISO 8601, Z) unless a column says local. Lengths are meters, areas square meters, volumes cubic meters,
angles degrees (headings true, clockwise from north). Pixels are of the original video frame, x right and y down from
its top left corner. east_m and north_m are meters east and north of the point straight below the camera.

follows/
  follows.csv        one row per follow: time above and below water and out of view, speeds, blows and the blow rate
  steps.csv          one row per step of every follow
  step_points.csv    every point marked at every step, in pixels and on the water
  behaviors.csv      every behavior, with the step it belongs to
markup.csv           one row per markup (points, paths, polygons and remarks): category, text, time, its points in pixels
                     and on the water, a path's length or a polygon's area, open or resolved, and warnings. Not part of metrics.
vessel.csv           the survey vessel along the flight, every second: its position and uncertainty, the drone's, and the
                     measures between them (distance along the surface, bearings, speed, course over ground)
measurements/
  measurements.csv   one row per measurement: lengths, landmarks, body condition, quality grades, camera; widths by percent
  widths.csv         every width (or height, from the side) of every body condition measurement: total, and each side
  points.csv         every point of every measurement (midline, landmarks, width ends), in pixels and on the water
  averages.csv       per animal and kind (body condition: also per view and length), averaged; each measure leaves out measurements graded {worst} (or worse, 3) in a category it relies on
                     that bears on it (which grades bear on which measures: grade_use in settings.json)
  calibration.csv    per calibration object: measured against known length
  images.csv         the pictures, with what other programs ask for: altitude, focal length, pixel size
  images/            <name>.jpg (full resolution, nothing drawn, camera metadata inside), <name>.json (the same details),
                     <name>_annotated.jpg (with the measurement drawn on it)
all_annotations.csv  steps, behaviors and measurements in one list, in time order
frames.csv           one row per whole UTC second: time, frame, and the camera's position, height and direction
settings.json        the settings used: volume and body area index methods and ranges, width spacing, and so on

The survey vessel (when the flight has its track): positions between its GPS fixes are interpolated along a straight line,
not across gaps; vessel_sigma_m is how far off that may be (more between sparse fixes and in turns), and vessel_flags says
when it was turning or far from a fix. Its course is over the ground, from its positions. In steps.csv, at each step:
vessel_whale_m (distance along the surface), bearing_vessel_to_whale_deg, vessel_rel_whale_heading_deg (where the vessel
is relative to the whale's heading: 0 dead ahead, positive to the whale's right), vessel_course_rel_whale_deg (0 heading
straight at the whale, positive to the right of it), vessel_toward_whale_mps (the part of the vessel's speed toward the
whale; negative away). follows.csv has each follow's closest approach and median distance.

What a body condition measurement measured: orientation (dorsal, right, left, ventral); view, top or side; cross_measure, what
the measures across the body are: widths from the top, dorsoventral heights from the side (the width_* columns hold whichever it
is); midline_through, the landmarks its midline was drawn through; length_from and length_to, the landmarks its length runs
between (rostrum, blowholes, insertion, fluke_notch), and every percent along it (pct_of_length, insertion_pct...) is of that
length. body_condition is true only for a view from the top from rostrum to fluke_notch: only those have volume, surface area and
body area index, and only they are averaged as body length and body condition. The rest are averaged apart, one row per view and
length in averages.csv, for converting between landmarks elsewhere.

Body condition follows CollatriX (Bierlich et al. 2021): volume from circular (or elliptical) frustums between widths;
surface area from a parabola fitted to the widths (or trapezoids); body area index = surface area / (length of that stretch)^2 x 100.
Quality grades are those of Christiansen et al. (2018), Supplement Table S1: 1 good, 2 medium, 3 poor; the grade is the worst of them.
"""


def _safe(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", str(s)).strip("_")[:80] or "x"


def _w(path: Path, header: list, rows) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)


def _f(v, n):
    return "" if v is None else round(v, n)


# What can be chosen to export (Export › Data), in order: id, name, the files it writes.
PARTS = [("steps", "Follow steps", "follows/steps.csv, follows/step_points.csv"),
         ("behaviors", "Behaviors", "follows/behaviors.csv"),
         ("metrics", "Metrics", "follows/follows.csv, measurements/averages.csv, measurements/calibration.csv"),
         ("measurements", "Measurements", "measurements/measurements.csv, widths.csv, points.csv"),
         ("images", "Measurement images", "measurements/images/, measurements/images.csv"),
         ("markup", "Markup", "markup.csv"),
         ("vessel", "Vessel", "vessel.csv"),
         ("all", "All annotations", "all_annotations.csv"),
         ("frames", "Frame table", "frames.csv")]
PART_IDS = [x[0] for x in PARTS]

FRAME_COLUMNS = ["utc", "local_time", "utc_sigma_s", "log_utc_sigma_s", "flight", "clip", "video_file", "frame", "media_s", "drone_lat", "drone_lon",
                 "camera_height_m", "height_source", "camera_heading_true_deg", "camera_pitch_deg", "camera_roll_deg", "cm_per_px_center"]


def frame_table(F, step: float = 1.0) -> str:
    """One row per whole UTC second (or every `step` seconds) of each clip: when, and where the camera was, as CSV."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(FRAME_COLUMNS)
    for c in F.rec["clips"]:
        s = F.sync["clips"][c["id"]]
        if s["utc0"] is None:
            continue
        fps = c["media"]["fps"][0] / c["media"]["fps"][1]
        k = math.ceil(s["utc0"] / step)
        while k * step < s["utc0"] + c["media"]["duration"]:
            m = k * step - s["utc0"]
            x = F.pose(c, m)
            at = datetime.fromtimestamp(round(k * step, 3), timezone.utc)
            row = [at.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z", (at + timedelta(hours=F.local_h)).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                   round(s["sigma_s"], 2), round(F.sync["log"]["sigma_s"], 2) if F.log else "", F.rec["name"], c["name"], c["path"], int(m * fps + 1e-3), round(m, 3)]
            if x["position"]:
                row += [f"{x['lat']:.7f}", f"{x['lon']:.7f}", round(x["height"], 2), F.height_source, round(x["heading"], 1),
                        round(x["pitch"], 1), round(x["roll"], 1), "" if x["cm_per_px"] is None else round(x["cm_per_px"], 3)]
            else:
                row += [""] * 8
            w.writerow(row)
            k += 1
    return out.getvalue()


def export(P, F, store, frames, folder: Path | None = None, progress=None, parent: Path | None = None, include=None) -> Path:
    """Write flight F's analysis: the parts in `include` (ids from PARTS; all of them when None). frames(clip, frame) gives
    the frame as an RGB array, full size. settings.json and README.txt always."""
    want = set(PART_IDS if include is None else include)
    if not want & set(PART_IDS):
        raise ValueError("Choose something to export.")
    t = P.data["template"]
    animals = {a["id"]: a["label"] for a in store.data["animals"]}
    catalog = {a["id"]: a.get("catalog", "") for a in store.data["animals"]}
    made = datetime.now(timezone.utc)
    out = folder
    if out is None:          # a new folder, never one already there (two exports in the same second)
        base = (parent or P.folder / "exports") / f"{_safe(F.rec['name'])}_{made.strftime('%Y%m%d-%H%M%S')}"
        out, n = base, 2
        while out.exists():
            out, n = base.with_name(f"{base.name}_{n}"), n + 1
    out.mkdir(parents=True, exist_ok=True)
    # ---------------- follows
    rows = metrics.step_rows(F, store, t, animals)
    behs = metrics.behavior_rows(F, store, t, animals)
    sums = metrics.summaries(F, store, t, rows, behs, animals)
    if "metrics" in want:
        _w(out / "follows" / "follows.csv", metrics.FOLLOW_COLUMNS, metrics.follow_csv(sums))
    if "steps" in want:
        _w(out / "follows" / "steps.csv", metrics.STEP_COLUMNS, metrics.step_csv(rows))
        _w(out / "follows" / "step_points.csv", metrics.STEP_POINT_COLUMNS, metrics.step_point_csv(F, store, rows))
    if "behaviors" in want:
        _w(out / "follows" / "behaviors.csv", metrics.BEHAVIOR_COLUMNS, metrics.behavior_csv(F, behs))
    if F.vessel and "vessel" in want:
        _w(out / "vessel.csv", vessel.CSV_COLUMNS, vessel.csv_rows(F))
    if "markup" in want:
        from . import markup
        _w(out / "markup.csv", markup.COLUMNS, markup.rows(F, markup.compute_all(F, store), t, {a["id"]: a for a in store.data["animals"]},
                                                        lambda u: metrics.when(u, F.local_h)))
    if "frames" in want:
        (out / "frames.csv").write_text(frame_table(F), encoding="utf-8")
    # ---------------- measurements
    items = measure.compute_all(F, store, t)
    summ = measure.summary(items, t, animals)
    pcts = [round(f * 100, 3) for f in stations(t["measure"]["width_step_pct"])]
    head = MEASURE_COLUMNS + [f"width_{p:g}pct_m" for p in pcts]
    mrows, wrows, prows, irows = [], [], [], []
    pictures = "images" in want
    for i, m in enumerate(items):
        if progress:
            progress(i, len(items))
        name = image_name(m, animals)
        clean, annotated = (name + ".jpg", name + "_annotated.jpg") if pictures else ("", "")
        if pictures:
            try:
                rgb = frames(F.clip(m["clip"]), m["frame"])
                img = Image.fromarray(rgb)
                meta = image_meta(F, m, animals)
                (out / "measurements" / "images").mkdir(parents=True, exist_ok=True)
                save_jpeg(img, out / "measurements" / "images" / clean, meta)
                (out / "measurements" / "images" / (name + ".json")).write_text(json.dumps(meta, indent=2), encoding="utf-8")
                draw_measurement(img.copy(), m, t, animals).save(out / "measurements" / "images" / annotated, "JPEG", quality=90)
            except Exception as e:      # a missing video: the numbers are still worth having
                clean = annotated = f"(not made: {e})"
        mrows.append(measure_row(F, m, t, animals, catalog, clean, annotated, summ["exclude_grade"], pcts))
        for w in m.get("widths_m") or []:
            wrows.append(width_row(m, w, animals))
        for q in m["points"]:
            prows.append([m["id"], animals.get(m.get("animal"), "") if m.get("animal") else m.get("object", ""), m["type"], point_name(q, m["type"]),
                          q["x_px"], q["y_px"], _f(q["lat"], 8), _f(q["lon"], 8), _f(q["east_m"], 3), _f(q["north_m"], 3)])
        c = m["camera"]
        irows.append([clean, annotated, m["id"], when(m["utc"]), _f(c.get("altitude_m"), 3), c["focal_length_mm"], c["pixel_size_mm"],
                      c["image_width_px"], c["image_height_px"], _f(c.get("lat"), 8), _f(c.get("lon"), 8), _f(c.get("heading_deg"), 2),
                      _f(c.get("pitch_deg"), 2), _f(c.get("roll_deg"), 2), c["height_source"]])
    if "measurements" in want:
        _w(out / "measurements" / "measurements.csv", head, mrows)
        _w(out / "measurements" / "widths.csv", WIDTH_COLUMNS, wrows)
        _w(out / "measurements" / "points.csv", POINT_COLUMNS, prows)
    if pictures:
        _w(out / "measurements" / "images.csv", IMAGE_COLUMNS, irows)
    if "metrics" in want:
        _w(out / "measurements" / "averages.csv", AVERAGE_COLUMNS + [f"width_{p:g}pct_mean_m" for p in pcts], average_rows(summ, pcts))
        _w(out / "measurements" / "calibration.csv", ["object", "known_m", "n", "length_mean_m", "length_sd_m", "error_mean_pct", "error_sd_pct"],
           [[c["name"], _f(c["known_m"], 4), c["length_m"]["n"], c["length_m"]["mean"], c["length_m"]["sd"], c["error_pct"]["mean"],
             c["error_pct"]["sd"]] for c in summ["calibration"]])
    if "all" in want:
        _w(out / "all_annotations.csv", metrics.LOG_COLUMNS, metrics.log_rows(F, rows, behs, items, animals, t))
    st = store.status()
    (out / "settings.json").write_text(json.dumps({"app": branding.NAME, "version": __version__, "made_utc": made.isoformat(),
                                                   "status": {k: st[k] for k in ("state", "name", "by", "at")},
                                                   "flight": F.rec["name"], "metadata": P.meta_values(F.rec["id"]) if hasattr(P, "meta_values") else {}, "platform": F.profile.get("name"), "tz_h": F.rec["tz_h"], "local_tz_h": F.local_h,
                                                   "measure": t["measure"], "follow": t["follow"], "markup": t["markup"],
                                                   "speed_window_s": metrics.SPEED_WINDOW_S}, indent=2), encoding="utf-8")
    (out / "README.txt").write_text(README.format(name=branding.NAME, flight=F.rec["name"], made=made.strftime("%Y-%m-%d %H:%M UTC"),
                                                  app=branding.NAME, version=__version__, worst=summ["exclude_grade"] or "–",
                                                  chosen=", ".join(n for i, n, _ in PARTS if i in want),
                                                  status=st["name"] + (f" (marked by {st['by']}, {st['at']})" if st["by"] else "")), encoding="utf-8")
    return out


def when(u):
    return metrics.when(u)


def image_name(m, animals) -> str:
    u = datetime.fromtimestamp(m["utc"], timezone.utc).strftime("%Y%m%dT%H%M%S.%f")[:-3] + "Z" if m.get("utc") else "no-time"
    who = animals.get(m.get("animal"), "") if m.get("animal") else (m.get("object") or m["type"])
    what = m["type"] if m["kind"] == "animal" else "calibration"
    return _safe(f"{u}_{who}_{what}_{m['id']}")


def point_name(q, typ="body_condition") -> str:
    """midline 1… (point 1, 2 for a calibration object's ends), curve 1…, a landmark's name, width 3 center / left / right, background 1…"""
    r, i = q["role"], q["index"]
    if r == "landmark":
        return str(i)
    names = {"pt": "midline {}" if typ == "body_condition" else "point {}", "curve": "curve {}", "w_center": "width {} center", "w_left": "width {} left", "w_right": "width {} right",
             "background": "background {}"}
    return names.get(r, r + " {}").format(i + 1)


MEASURE_COLUMNS = ["measurement_id", "kind", "type", "name", "animal", "catalog_id", "utc", "local_time", "clip", "video_file", "frame",
                   "media_s", "image", "annotated_image", "camera_altitude_m", "focal_length_mm", "pixel_size_mm", "image_width_px",
                   "image_height_px", "camera_lat", "camera_lon", "camera_heading_deg", "camera_pitch_deg", "camera_roll_deg",
                   "off_nadir_deg", "cm_per_px", "height_source", "orientation", "view", "cross_measure", "midline_through", "length_from",
                   "length_to", "body_condition", "points", "length_m", "straight_m", "known_m", "error_pct",
                   "bearing_true_deg", "rostrum_to_blowholes_m", "eye_width_m", "rostrum_to_eyes_m", "fluke_span_m", "insertion_pct",
                   "insertion_m", "blowholes_pct", "landmarks_skipped", "width_step_pct", "widths_measured", "widths_skipped", "widths_mirrored", "background_points",
                   "volume_m3", "volume_method", "volume_range_pct", "volume_note", "sa_m2", "bai", "bai_method", "bai_range_pct", "bai_note",
                   "volume_circle_m3", "volume_ellipse_m3", "sa_parabola_m2", "bai_parabola", "sa_trapezoid_m2", "bai_trapezoid",
                   *[f"grade_{g['letter']}_{g['id']}" for g in GRADES], "grade", "grades_complete", "grade_for_length", "grade_for_body",
                   "grade_for_landmarks", "length_in_averages", "body_in_averages", "landmarks_in_averages", "annotator", "source", "note"]
WIDTH_COLUMNS = ["measurement_id", "animal", "utc", "orientation", "view", "cross_measure", "length_from", "length_to", "pct_of_length", "width_m", "left_m", "right_m", "width_pct_of_length", "width_px",
                 "left_px", "right_px", "skipped", "mirrored_onto"]
POINT_COLUMNS = ["measurement_id", "animal_or_object", "type", "point", "x_px", "y_px", "lat", "lon", "east_m", "north_m"]
IMAGE_COLUMNS = ["image", "annotated_image", "measurement_id", "utc", "altitude_m", "focal_length_mm", "pixel_size_mm", "image_width_px",
                 "image_height_px", "camera_lat", "camera_lon", "camera_heading_deg", "camera_pitch_deg", "camera_roll_deg", "height_source"]
AVERAGE_COLUMNS = ["animal", "type", "name", "view", "cross_measure", "length_from", "length_to", "body_condition", "measurements", "used_for_length", "used_for_body", "used_for_landmarks", "ungraded", "length_mean_m", "length_sd_m", "length_cv",
                   "volume_mean_m3", "volume_sd_m3", "sa_mean_m2", "bai_mean", "bai_sd", "rostrum_to_blowholes_mean_m", "eye_width_mean_m",
                   "rostrum_to_eyes_mean_m", "fluke_span_mean_m", "insertion_mean_pct"]


def measure_row(F, m, t, animals, catalog, clean, annotated, worst, pcts) -> list:
    c, L, cond = m["camera"], m.get("landmarks_m") or {}, m.get("condition") or {}
    W = m.get("widths_m") or []
    byp = {round(w["pct"], 3): w for w in W}
    g = m.get("grades") or {}
    clip = F.clip(m["clip"])
    gf = m.get("grade_for") or {}
    use = [m["kind"] == "animal" and measure.usable(m, k, worst) for k in ("length", "body", "landmarks")]
    bc = m["type"] == "body_condition"
    return [m["id"], m["kind"], m["type"], m.get("object") or m.get("name") or "", animals.get(m.get("animal"), "") if m.get("animal") else "",
            catalog.get(m.get("animal"), "") if m.get("animal") else "", when(m["utc"]),
            metrics.when(m["utc"], F.local_h).replace("T", " ") if m["utc"] else "", clip["name"], clip["path"], m["frame"],
            round(m["media_s"], 4), clean, annotated, _f(c.get("altitude_m"), 3), c["focal_length_mm"], c["pixel_size_mm"],
            c["image_width_px"], c["image_height_px"], _f(c.get("lat"), 8), _f(c.get("lon"), 8), _f(c.get("heading_deg"), 2),
            _f(c.get("pitch_deg"), 2), _f(c.get("roll_deg"), 2), _f(c.get("off_nadir_deg"), 2), _f(c.get("cm_per_px"), 4), c["height_source"],
            *(_shape(m) if bc else [m.get("orientation", "") or "", "", "", "", "", "", ""]),
            len(m["pts"]), _f(m.get("length_m"), 4), _f(m.get("straight_m"), 4), _f(m.get("known_m"), 4),
            _f(m.get("error_pct"), 3), _f(m.get("bearing"), 2), _f(L.get("rostrum_to_blowholes_m"), 4), _f(L.get("eye_width_m"), 4),
            _f(L.get("rostrum_to_eyes_m"), 4), _f(L.get("fluke_span_m"), 4), _f(L.get("insertion_pct"), 3), _f(L.get("insertion_m"), 4),
            _f(L.get("blowholes_pct"), 3), "; ".join(m.get("skipped") or []),
            (m.get("widths") or {}).get("step_pct", "") if m["type"] == "body_condition" else "",
            sum(1 for w in W if w["width_m"] is not None), sum(1 for w in W if w["skipped"]), sum(1 for w in W if w.get("mirrored")),
            len(m.get("background") or []),
            _f(cond.get("volume_m3"), 5), cond.get("volume_method", ""), "-".join(f"{x:g}" for x in cond.get("volume_range", [])),
            cond.get("volume_note", ""), _f(cond.get("sa_m2"), 5), _f(cond.get("bai"), 4), cond.get("bai_method", ""),
            "-".join(f"{x:g}" for x in cond.get("bai_range", [])), cond.get("bai_note", ""), _f(cond.get("volume_circle_m3"), 5),
            _f(cond.get("volume_ellipse_m3"), 5), _f(cond.get("sa_parabola_m2"), 5), _f(cond.get("bai_parabola"), 4),
            _f(cond.get("sa_trapezoid_m2"), 5), _f(cond.get("bai_trapezoid"), 4), *[g.get(d["id"], "") for d in GRADES],
            "" if m.get("grade") is None else m["grade"], bool(m.get("grades_complete")), *[gf.get(k, "") or "" for k in ("length", "body", "landmarks")],
            *use, m["annotator"], m.get("source", "manual"),
            m.get("note", ""), *[_f((byp.get(p) or {}).get("width_m"), 4) for p in pcts]]


def width_row(m, w, animals) -> list:
    """One width (or height, from the side) of a body condition measurement, for widths.csv."""
    return [m["id"], animals.get(m.get("animal"), ""), when(m["utc"]), m.get("orientation", ""), m.get("view", ""), m.get("cross", ""),
            m.get("length_from") or "", m.get("length_to") or "", w["pct"], _f(w["width_m"], 4), _f(w["left_m"], 4),
            _f(w["right_m"], 4), _f(w["pct_of_length"], 3), _f(w["width_px"], 2), _f(w["left_px"], 2), _f(w["right_px"], 2),
            w["skipped"], w.get("mirrored") or ""]


def _shape(m) -> list:
    """What a body condition measurement measured: its orientation, view (top or side), what the measures across it are
    (widths or heights), the landmarks its midline runs through, what its length runs between, and whether it counts as body
    length and body condition (from above, rostrum tip to fluke notch)."""
    return [m.get("orientation", "") or "", m.get("view", ""), m.get("cross", ""), "; ".join(m.get("midline_through") or []),
            m.get("length_from") or "", m.get("length_to") or "", bool(m.get("body_condition"))]


def average_rows(summ, pcts):
    for g in summ["animals"]:
        bc = g["type"] == "body_condition"
        s = lambda k, x="mean": (g.get(k) or {}).get(x, "") if bc else ""
        by = {round(w["pct"], 3): w for w in g.get("widths", [])}
        yield [g["animal"], g["type"], g["name"], g.get("view", ""), g.get("cross", ""), g.get("length_from") or "", g.get("length_to") or "",
               g.get("body_condition", ""), g["n"], g["n_used"], g.get("n_used_body", ""), g.get("n_used_landmarks", ""), g["ungraded"], g["length_m"]["mean"], g["length_m"]["sd"],
               g["length_m"]["cv"], s("volume_m3"), s("volume_m3", "sd"), s("sa_m2"), s("bai"), s("bai", "sd"), s("rostrum_to_blowholes_m"),
               s("eye_width_m"), s("rostrum_to_eyes_m"), s("fluke_span_m"), s("insertion_pct"),
               *[(by.get(p) or {}).get("width_m", {}).get("mean", "") if bc else "" for p in pcts]]


# ---------------------------------------------------------------- pictures
def image_meta(F, m, animals) -> dict:
    c = m["camera"]
    return {"app": branding.NAME, "version": __version__, "flight": F.rec["name"], "measurement_id": m["id"], "utc": when(m["utc"]),
            "clip": F.clip(m["clip"])["name"], "frame": m["frame"], "media_s": m["media_s"],
            "animal": animals.get(m.get("animal"), "") if m.get("animal") else "", "type": m["type"], **c,
            "altitude_note": "Camera height above the sea surface, as this program worked it out (see height_source)."}


def _rat(x, d=1_000_000):
    f = Fraction(x).limit_denominator(d)
    return (f.numerator, f.denominator)


def _dms(v):
    v = abs(v)
    d = int(v)
    mnt = int((v - d) * 60)
    s = (v - d - mnt / 60) * 3600
    return (_rat(d, 1), _rat(mnt, 1), _rat(round(s, 4), 10000))


def exif_bytes(meta: dict) -> bytes:
    """EXIF with the camera's position, height (as GPS altitude above the sea), pointing and lens."""
    from PIL import TiffImagePlugin
    R = TiffImagePlugin.IFDRational
    ex = Image.Exif()
    ex[0x010E] = json.dumps({k: meta.get(k) for k in ("measurement_id", "flight", "altitude_m", "focal_length_mm", "pixel_size_mm",
                                                        "heading_deg", "pitch_deg", "roll_deg")})
    ex[0x010F] = "DJI" if "DJI" in str(meta.get("platform")) else ""
    ex[0x0110] = str(meta.get("platform") or "")
    ex[0x0131] = f"{meta['app']} {meta['version']}"
    u = meta.get("utc") or ""
    stamp = u[:19].replace("-", ":").replace("T", " ") if u else ""
    if stamp:
        ex[0x0132] = stamp
    exif = ex.get_ifd(0x8769)
    if stamp:
        exif[0x9003] = stamp
        exif[0x9011] = "+00:00"
        exif[0x9291] = u[20:23] if len(u) > 22 else "000"
    exif[0x920A] = R(*_rat(meta["focal_length_mm"]))
    exif[0xA002], exif[0xA003] = meta["image_width_px"], meta["image_height_px"]
    if meta.get("lat") is not None:
        gps = ex.get_ifd(0x8825)
        gps[0] = b"\x02\x03\x00\x00"
        gps[1], gps[2] = ("N" if meta["lat"] >= 0 else "S"), tuple(R(*x) for x in _dms(meta["lat"]))
        gps[3], gps[4] = ("E" if meta["lon"] >= 0 else "W"), tuple(R(*x) for x in _dms(meta["lon"]))
        gps[5], gps[6] = 0, R(*_rat(round(meta["altitude_m"], 3), 1000))
        gps[16], gps[17] = "T", R(*_rat(round(meta["heading_deg"], 2), 100))
    return ex.tobytes()


def xmp_packet(meta: dict) -> bytes:
    """XMP in the names DJI uses (drone-dji), which other programs read, plus this program's own."""
    def v(k, n=4):
        x = meta.get(k)
        return "" if x is None else f"{x:.{n}f}" if isinstance(x, float) else str(x)
    dji = {"RelativeAltitude": v("altitude_m", 3), "AbsoluteAltitude": v("altitude_m", 3), "GpsLatitude": v("lat", 8),
           "GpsLongitude": v("lon", 8), "GimbalYawDegree": v("heading_deg", 2), "GimbalPitchDegree": v("pitch_deg", 2),
           "GimbalRollDegree": v("roll_deg", 2), "FlightYawDegree": v("heading_deg", 2)}
    own = {"MeasurementId": meta.get("measurement_id"), "Flight": meta["flight"], "Clip": meta["clip"], "Frame": meta["frame"],
           "UTC": meta["utc"], "CameraHeightAboveSea": v("altitude_m", 3), "HeightSource": meta.get("height_source"),
           "FocalLengthMM": v("focal_length_mm", 3), "FocalLengthPx": v("focal_length_px", 2), "SensorWidthMM": v("sensor_width_mm", 4),
           "PixelSizeMM": v("pixel_size_mm", 7), "Animal": meta.get("animal"), "Type": meta.get("type")}
    esc = lambda s: str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    a = " ".join(f'drone-dji:{k}="{esc(x)}"' for k, x in dji.items() if x != "")
    b = " ".join(f'lk:{k}="{esc(x)}"' for k, x in own.items() if x not in ("", None))
    x = (f'<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?><x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
         f'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"><rdf:Description rdf:about="" '
         f'xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/" xmlns:lk="https://{branding.SLUG}.app/ns/1.0/" {a} {b}/>'
         f'</rdf:RDF></x:xmpmeta><?xpacket end="w"?>')
    return x.encode("utf-8")


def save_jpeg(img: Image.Image, path: Path, meta: dict, quality: int = 97) -> None:
    """A JPEG with EXIF, and an XMP segment put in by hand (so it works with any version of Pillow)."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality, subsampling=0, exif=exif_bytes(meta))
    data = buf.getvalue()
    xmp = b"http://ns.adobe.com/xap/1.0/\x00" + xmp_packet(meta)
    seg = b"\xff\xe1" + (len(xmp) + 2).to_bytes(2, "big") + xmp
    # after SOI and any APP0/APP1 already there
    i = 2
    while data[i] == 0xFF and data[i + 1] in (0xE0, 0xE1):
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    path.write_bytes(data[:i] + seg + data[i:])


def _font(px):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:          # Pillow before 10.1
        return ImageFont.load_default()


def draw_measurement(img: Image.Image, m: dict, t: dict, animals: dict) -> Image.Image:
    """The frame with the measurement drawn on it, as it looks in the program: points as rings with a dot,
    the midline, landmarks, widths with their values, and a caption."""
    g = ImageDraw.Draw(img)
    W = img.width
    lw, r, fs = max(2, W // 900), max(7, W // 260), max(14, W // 110)
    font, small = _font(fs), _font(max(11, int(fs * 0.75)))
    col = "#4de1ff" if m["type"] == "body_condition" else "#ffffff"

    def text(xy, s, fill="#ffffff", f=font):
        g.text(xy, s, fill=fill, font=f, stroke_width=max(2, lw), stroke_fill="#000000")

    def ring(p, c, label=None):
        x, y = p
        g.ellipse([x - r, y - r, x + r, y + r], outline="#000000", width=lw + 2)
        g.ellipse([x - r, y - r, x + r, y + r], outline=c, width=lw)
        g.ellipse([x - lw, y - lw, x + lw, y + lw], fill=c)
        if label:
            text((x + r + 4, y - r - fs), label, c, small)
    line = measure.midline(m) if m["type"] == "body_condition" else m["pts"]
    pts = [tuple(p) for p in line]
    if len(pts) >= 2:                      # a body condition measurement may not have its midline yet
        g.line(pts, fill="#000000", width=lw + 3)
        g.line(pts, fill=col, width=lw)
    for i, p in enumerate(m["pts"]):
        ring(p, col)
    if m["type"] == "body_condition":
        names = {lm["id"]: lm["name"].split(" (")[0] for lm in LANDMARKS}
        for k, p in (m.get("landmarks") or {}).items():
            ring(p, "#ffb347", names.get(k, k))
        seg = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(line, line[1:]))
        gap = seg * (m.get("widths") or {}).get("step_pct", 5) / 100          # pixels between neighboring widths
        every = max(1, math.ceil(fs * 4 / max(gap, 1)))                       # label only as many as there's room for
        for k, (st, w) in enumerate(zip((m.get("widths") or {}).get("stations") or [] if len(line) >= 2 else [], m.get("widths_m") or [])):
            if st["skipped"] or st["l"] is None or st["r"] is None:
                continue
            c, L, R = measure.width_ends(line, st)
            g.line([L, R], fill="#000000", width=lw + 2)
            g.line([L, R], fill="#ffffff", width=max(1, lw - 1))
            for q in (L, R):
                ring(q, "#ffffff")
            if w["left_m"] is not None and (k + 1) % every == 0:
                text(((c[0] + L[0]) / 2, (c[1] + L[1]) / 2), f"{w['left_m']:.2f}", "#ffffff", small)
                text(((c[0] + R[0]) / 2, (c[1] + R[1]) / 2), f"{w['right_m']:.2f}", "#ffffff", small)
                text((L[0] + r, L[1] - fs), f"{w['pct']:g}%: {w['width_m']:.2f} m", "#ffe066", small)
    who = animals.get(m.get("animal"), "") if m.get("animal") else m.get("object", "")
    what = m.get("object") or m.get("name") or m["type"].replace("_", " ")
    cap = [f"{who} {what}".strip(), when(m["utc"])]
    if m.get("length_m") is not None:
        cap.append(f"length {m['length_m']:.3f} m" + (f" (known {m['known_m']:.3f} m, {m['error_pct']:+.1f}%)" if m.get("error_pct") is not None else ""))
    cond = m.get("condition") or {}
    if cond.get("bai") is not None:
        cap.append(f"BAI {cond['bai']:.2f}, SA {cond['sa_m2']:.2f} m², volume "
                   + (f"{cond['volume_m3']:.2f} m³" if cond.get("volume_m3") is not None else "–"))
    if m.get("grade") is not None:
        cap.append("grades " + " ".join(f"{d['letter']}{(m.get('grades') or {}).get(d['id'], '–')}" for d in GRADES) + f" (worst {m['grade']})")
    c = m["camera"]
    if c.get("altitude_m") is not None:
        cap.append(f"camera {c['altitude_m']:.2f} m up, pitch {c['pitch_deg']:.1f}°, {c['focal_length_mm']} mm")
    y = fs
    for s in cap:
        text((fs, y), s)
        y += int(fs * 1.35)
    return img


def frames_of(P, cache):
    """A function giving a clip's frame n as an RGB array, through the server's open videos."""
    def get(clip, n):
        fs = cache.get(P.path(clip["path"]))
        return fs.rgb(n)
    return get
