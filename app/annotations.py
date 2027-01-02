"""Annotations: what a person marked on the video.

Only what was marked is stored: the clip, the frame, pixels of the original frame, and names.
Times, positions, bearings, lengths and body condition are worked out each time from the flight,
so a corrected clock or height corrects every annotation.

There are two kinds of work, each in its own tab:

Follows: a stretch of time when the drone has one animal in view, gone through on a regular grid of
UTC moments (every 1 s by default), one step each. A follow is the observation period: the
denominator for behavior rates. At each step, in any order and all optional:
  state       above water, below water or out of view (carried on from the step before)
  points      body parts that can be seen: rostrum tip, blowholes, fluke notch, and "other" points
              with a name of their own (a scar, say) so they can be followed from step to step
  heading     one line down the midline, drawn from the head end: the longest straight stretch visible
  behaviors   at their own frame (a blow, a fluke dive…); each belongs to the step whose moment it is nearest
  note
Anything not marked was not seen at that step.

Measurements: on any frame, of an animal or of a calibration object.
  body_condition   landmarks (rostrum tip, blowholes, eyes, insertion, fluke notch and tips), then the midline: a smooth
                   curve through the landmarks ticked for it (from above: rostrum tip, blowholes, insertion, fluke notch; from
                   the side: rostrum tip, insertion) and any points added to fit, widths every few percent of its length
                   (heights, from the side), and quality grades (Christiansen et al. 2018). Its length runs from the first
                   ticked landmark to the last, and says so; only a view from above from rostrum tip to fluke notch counts
                   as body length and body condition
  calibration      a known object (a rod, a vessel's beam…): its two ends

Every record says who made it and where it came from ("source"): "manual" now; later, predictions
from dead reckoning or a detector ("predicted:<method>"), and whether a person accepted or corrected them.

A flight's status is kept with its annotations ("status"): not started or in progress (from what it holds), or marked
complete or nothing to annotate by the annotator. A flight marked so can't be changed until it is reopened; reopening keeps
a copy of the version that was marked (annotations/<flight>.marked-<time>.json).
"""
from __future__ import annotations

import copy
import json
import re
import secrets
import threading
import time
from pathlib import Path

from .config import read_json, write_json

FORMAT = 2
STATES = ("above", "below", "out")
SOURCES = re.compile(r"^(manual|predicted:[\w.-]+|accepted:[\w.-]+|corrected:[\w.-]+)$")
# keys the program uses while following: moving through the video, states, body parts, heading, note, layers
FOLLOW_KEYS = {" ", ",", ".", "escape", "delete", "backspace", "arrowleft", "arrowright", "arrowup", "arrowdown", "enter",
               "a", "z", "v", "1", "2", "3", "4", "5", "h", "n", "l", "g", "t", "[", "]", "{", "}"}
PARTS = [  # the body parts a follow can mark; "other" points carry a name
    {"id": "rostrum", "name": "Rostrum tip", "key": "1", "color": "#ff4d4d"},
    {"id": "blowholes", "name": "Blowholes", "key": "2", "color": "#4dd26b"},
    {"id": "fluke_notch", "name": "Fluke notch", "key": "3", "color": "#4d8dff"},
    # roughly where the animal is, when it's far off or no part can be made out: a position, never used for speed
    {"id": "approximate", "name": "Approximate", "key": "4", "color": "#c9c9c9"},
    {"id": "other", "name": "Other point", "key": "5", "color": "#ff9f40"},
]
LANDMARKS = [  # a body condition measurement's landmarks, in the order they're asked for, with their keys
    {"id": "rostrum", "name": "Rostrum tip", "key": "1"},
    {"id": "blowholes", "name": "Blowholes (forward apex)", "key": "2"},
    {"id": "eye_l", "name": "Eye callosity, left", "key": "3"},
    {"id": "eye_r", "name": "Eye callosity, right", "key": "4"},
    {"id": "insertion", "name": "Insertion", "key": "5"},
    {"id": "fluke_notch", "name": "Fluke notch", "key": "6"},
    {"id": "fluke_l", "name": "Fluke tip, left", "key": "7"},
    {"id": "fluke_r", "name": "Fluke tip, right", "key": "8"},
]
# the landmarks a midline can run through, in body order: it runs through those ticked for a measurement, from the first to the last
MIDLINE_THROUGH = ["rostrum", "blowholes", "insertion", "fluke_notch"]
ORIENTATIONS = [  # which way the animal lies in the picture; from above, the measures across it are widths, from the side heights
    {"id": "dorsal", "name": "Back (dorsal)", "view": "top"},
    {"id": "right", "name": "Right side", "view": "side"},
    {"id": "left", "name": "Left side", "view": "side"},
    {"id": "ventral", "name": "Belly up (ventral)", "view": "top"},
]
# the landmarks ticked for the midline unless changed: from the side the fluke notch can't be seen, and the blowholes are on the
# back, not the body's axis
MIDLINE_DEFAULT = {"top": ["rostrum", "blowholes", "insertion", "fluke_notch"], "side": ["rostrum", "insertion"]}
FULL_LENGTH = ("rostrum", "fluke_notch")        # body length: rostrum tip to fluke notch


def view_of(orientation) -> str:
    """top (widths) or side (heights)."""
    return next((o["view"] for o in ORIENTATIONS if o["id"] == (orientation or "dorsal")), "top")


def midline_for(m: dict) -> list:
    """The landmarks a body condition measurement's midline runs through, in body order: its own choice, else the default for its view."""
    return m.get("midline") or MIDLINE_DEFAULT[view_of(m.get("orientation"))]
# which quality grades count for which measures: a poor grade only leaves out what it bears on
GRADE_USE = {
    "length": ["focus", "straightness", "arch", "pitch", "length"],
    "body": ["focus", "straightness", "roll", "arch", "pitch", "length", "width"],
    "landmarks": ["focus", "roll", "arch", "pitch"],
}
GRADE_GROUPS = {"length": "Length", "body": "Widths, volume, SA, BAI", "landmarks": "Landmark distances"}
# quality grades for body condition photographs: Christiansen et al. (2018), MEPS 592, Supplement Table S1
GRADES = [
    {"id": "focus", "letter": "A", "name": "Camera focus",
     "levels": ["Sharp, with the contour of the body clearly visible.", "Blurry, but the contour can still be made out.",
                "Too blurry to make out the contour."]},
    {"id": "straightness", "letter": "B", "name": "Body straightness",
     "levels": ["The midline crosses the peduncle closer to its center than its edges.",
                "The midline crosses the peduncle closer to its edges, but not outside it.", "The midline crosses outside the peduncle."]},
    {"id": "roll", "letter": "C", "name": "Body roll",
     "levels": ["The blowhole is in line with the midline.", "The blowhole is slightly off the midline (under 1/3 of the eye width).",
                "The blowhole is well off the midline (over 1/3 of the eye width)."]},
    {"id": "arch", "letter": "D", "name": "Body arch",
     "levels": ["No visible arching: lying flat in the water.", "The head or peduncle/tail is slightly lifted or dropped.",
                "The head or peduncle/tail is well lifted or dropped, or both slightly."]},
    {"id": "pitch", "letter": "E", "name": "Body pitch",
     "levels": ["The body axis is not angled vertically.", "The body axis is angled slightly up or down.",
                "The body axis is angled well up or down."]},
    {"id": "length", "letter": "F", "name": "Body length measurability",
     "levels": ["Rostrum tip and fluke notch both clearly visible.", "One is unclear or partly hidden, but can be approximated.",
                "Not visible: spray, water distortion, another animal or object, or too deep."]},
    {"id": "width", "letter": "G", "name": "Body width measurability",
     "levels": ["The body contour is clearly visible.", "Mostly visible; missing parts can be reliably extrapolated.",
                "Unclear or hidden so that the contour can't be extrapolated."]},
]
ANIMAL_MEASURES = [
    {"id": "body_condition", "name": "Body condition", "key": "w", "color": "#4de1ff"},
]
WIDTH_TEMPLATE = [[5, 10.4], [10, 13.4], [15, 15.4], [20, 17.3], [25, 20.9], [30, 22.1], [35, 22.4], [40, 22.0], [45, 21.6], [50, 21.3],
                  [55, 20.8], [60, 19.2], [65, 16.6], [70, 13.6], [75, 10.4], [80, 7.0], [85, 3.9], [90, 3.9], [95, 13.6]]

DEFAULT_TEMPLATE = {
    "follow": {
        "parts": PARTS,
        "heading": {"name": "Heading", "key": "h", "color": "#ffd54d"},
        "behaviors": [
            {"id": "blow", "name": "Blow", "key": "b", "color": "#9fd8ff"},
            {"id": "flukes_out", "name": "Fluke dive", "key": "f", "color": "#ff4da6"},
            {"id": "fluke_slap", "name": "Fluke slap", "key": "s", "color": "#ff7a7a"},
            {"id": "mouth_open", "name": "Mouth open", "key": "m", "color": "#ffb347"},
            {"id": "flipper_slap", "name": "Flipper slap", "key": "p", "color": "#e07bff"},
            {"id": "head_push", "name": "Head push", "key": "x", "color": "#c9a0ff"},
            {"id": "right_side", "name": "Right side", "key": "r", "color": "#7dd87d"},
            {"id": "left_side", "name": "Left side", "key": "e", "color": "#4fb3a9"},
            {"id": "belly", "name": "Belly", "key": "y", "color": "#f2e07a"},
            {"id": "other", "name": "Other behavior", "key": "o", "color": "#d0d0d0"},
        ],
        # the step's position is the first of these that was marked; speeds only use steps that marked the same part
        "position_order": ["blowholes", "rostrum", "approximate"],      # never the fluke notch: too far from where the animal is
    },
    "measure": {
        "calibration": [
            {"id": "rod", "name": "Calibration rod", "known_m": 1.24, "above_water_m": 0.0},
            {"id": "vessel_beam", "name": "Vessel beam", "known_m": None, "above_water_m": 0.0},
            {"id": "deck_object", "name": "Object on deck", "known_m": None, "above_water_m": 0.0},
            {"id": "other_object", "name": "Other object", "known_m": None, "above_water_m": 0.0},
        ],
        "width_step_pct": 5,
        # where each width starts, as a share of body length (%BL) at a share of its length: southern right whale mothers late in
        # pregnancy, read off Christiansen et al. (2022), Fig. 5B; 90% is set to 85%'s and 95% to 70%'s, for the flukes
        "width_template": {"name": "Southern right whale, late pregnant (Christiansen et al. 2022)", "pct_bl": WIDTH_TEMPLATE},
        "volume_method": "circle",            # circular or elliptical frustums (CollatriX)
        "volume_range": [5, 95],              # percent of length
        "hw_ratios": {},                      # height:width at each percent, for the elliptical method
        "bai_method": "parabola",             # body area index and surface area: a fitted parabola, or trapezoids
        "bai_range": [20, 70],
        "volume_min_widths": 3,               # body volume needs at least this many widths measured …
        "volume_min_range": [20, 70],         # … in this stretch of the body
        "exclude_grade": 3,                   # averages leave out a measure when a grade that bears on it is this poor (None: keep all)
        "grade_use": GRADE_USE,
    },
    # Annotate › Markup's categories are the program's own (MARKUP_CATEGORIES): a project can't change them
    "markup": {"categories": []},
}
# Annotate › Markup: what a markup is for. Fixed, so summaries and exports compare across projects. "track": it is open
# until someone marks it resolved (a flag, an issue). "other": named by whoever makes it (the name is kept on the markup).
MARKUP_CATEGORIES = [
    {"id": "none", "name": "None", "key": "n", "color": "#d7dde3", "track": False},
    {"id": "measurement", "name": "Measurement", "key": "m", "color": "#4fd1a5", "track": False},
    {"id": "region", "name": "Region of interest", "key": "r", "color": "#6fb4ff", "track": False},
    {"id": "showcase", "name": "Showcase", "key": "s", "color": "#ffc04d", "track": False},
    {"id": "flag", "name": "Flag", "key": "f", "color": "#a99bff", "track": True},
    {"id": "issue", "name": "Issue", "key": "i", "color": "#ff6b6b", "track": True},
    {"id": "other", "name": "Other", "key": "o", "color": "#ff7ab6", "track": False},
]
DEFAULT_TEMPLATE["markup"]["categories"] = MARKUP_CATEGORIES
# the tools, and how many points each has: a frame is the frame itself; a clip runs from its moment to its end
MARKUP_SHAPES = {"point": (1, 1), "path": (2, 200), "polygon": (3, 200), "frame": (0, 0), "clip": (0, 0)}


class AnnotationError(Exception):
    pass


def _bad(msg):
    raise AnnotationError(msg)


# ---------------------------------------------------------------- the template
def _name(r, n=60):
    v = str(r.get("name", "")).strip()[:n]
    if not v:
        _bad("Every definition needs a name.")
    return v


def _color(v, name):
    v = str(v or "#ffffff")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", v):
        _bad(f"The color of “{name}” isn't a #rrggbb color.")
    return v


def _rid(r, name, ids):
    rid = str(r.get("id") or "").strip() or re.sub(r"\W+", "_", name.lower()).strip("_") or "x"
    base, n = rid, 2
    while rid in ids:
        rid, n = f"{base}_{n}", n + 1
    ids.add(rid)
    return rid


def _pct(v, what, lo=0.0, hi=100.0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        _bad(f"{what} must be a number.")
    if not lo <= x <= hi:
        _bad(f"{what} must be from {lo:g} to {hi:g}.")
    return x


def check_template(t: dict, in_use: dict[str, int]) -> dict:
    """A cleaned copy of a template, or AnnotationError saying what's wrong. in_use: behavior or calibration id -> count."""
    t = merged(t)
    f, m = t["follow"], t["measure"]
    out = {"follow": {}, "measure": {}}
    parts = {p["id"]: p for p in PARTS}
    out["follow"]["parts"] = [{**parts[p["id"]], "color": _color(p.get("color"), parts[p["id"]]["name"])}
                              for p in f.get("parts", PARTS) if p.get("id") in parts]
    if len(out["follow"]["parts"]) != len(PARTS):
        _bad("The body parts can't be added to or removed.")
    hd = f.get("heading") or {}
    out["follow"]["heading"] = {"name": str(hd.get("name") or "Heading")[:60], "key": "h", "color": _color(hd.get("color"), "Heading")}
    ids, keys = set(), {}
    out["follow"]["behaviors"] = []
    for r in f.get("behaviors") or []:
        name = _name(r)
        rid = _rid(r, name, ids)
        key = str(r.get("key") or "").strip().lower()[:1]
        if key:
            if key in FOLLOW_KEYS:
                _bad(f"The key “{key.upper()}” is already used while following (states, body parts, heading, note or moving).")
            if key in keys:
                _bad(f"“{name}” and “{keys[key]}” have the same key, “{key.upper()}”.")
            keys[key] = name
        out["follow"]["behaviors"].append({"id": rid, "name": name, "key": key, "color": _color(r.get("color"), name)})
    order = [p for p in (f.get("position_order") or []) if p in ("blowholes", "rostrum")]
    out["follow"]["position_order"] = (order or ["blowholes", "rostrum"]) + ["approximate"]      # approximate always last; never the fluke notch
    if f.get("defaults_seen"):
        out["follow"]["defaults_seen"] = [str(x) for x in f["defaults_seen"]][:200]
    cal, ids = [], set()
    for r in m.get("calibration") or []:
        name = _name(r)
        k = r.get("known_m")
        if k in (None, ""):
            k = None
        else:
            k = _pct(k, f"The known length of “{name}”", 0.001, 500)
        up = r.get("above_water_m")        # an object on deck is measured at its own height, not on the water
        up = 0.0 if up in (None, "") else _pct(up, f"The height above the water of “{name}”", 0, 50)
        cal.append({"id": _rid(r, name, ids), "name": name, "known_m": k, "above_water_m": up})
    out["measure"]["calibration"] = cal
    step = _pct(m.get("width_step_pct", 5), "The width spacing", 1, 25)
    if abs(100 / step - round(100 / step)) > 1e-6:
        _bad("The width spacing must divide 100 evenly (1, 2, 2.5, 4, 5, 10, 12.5, 20 or 25%).")
    out["measure"]["width_step_pct"] = step
    wt = m.get("width_template") or {}
    rows = wt.get("pct_bl") if isinstance(wt, dict) else None
    if not isinstance(rows, list) or not 2 <= len(rows) <= 60:
        _bad("The width template is a list of widths (% of body length) at places along the body.")
    clean = {}
    for r in rows:
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            _bad("Each row of the width template is a place (%) and a width (% of body length).")
        clean[round(_pct(r[0], "A place in the width template", 0.5, 99.5), 3)] = round(_pct(r[1], "A width in the width template", 0.1, 60), 3)
    out["measure"]["width_template"] = {"name": str(wt.get("name") or "Width template")[:120], "pct_bl": [[k, v] for k, v in sorted(clean.items())]}
    if m.get("volume_method") not in ("circle", "ellipse"):
        _bad("The body volume method is circle or ellipse.")
    if m.get("bai_method") not in ("parabola", "trapezoid"):
        _bad("The body area index method is parabola or trapezoid.")
    out["measure"]["volume_method"], out["measure"]["bai_method"] = m["volume_method"], m["bai_method"]
    for k, what in (("volume_range", "body volume"), ("bai_range", "body area index")):
        r = m.get(k)
        if not isinstance(r, (list, tuple)) or len(r) != 2:
            _bad(f"The {what} range is a lower and an upper percent of length.")
        lo, hi = _pct(r[0], f"The {what} range"), _pct(r[1], f"The {what} range")
        if hi - lo < 2 * step - 1e-9:
            _bad(f"The {what} range must cover at least two width spacings.")
        out["measure"][k] = [lo, hi]
    ratios = {}
    for k, v in (m.get("hw_ratios") or {}).items():
        if v in (None, ""):
            continue
        ratios[str(round(_pct(k, "A height:width ratio's place"), 3))] = _pct(v, "A height:width ratio", 0.01, 5)
    out["measure"]["hw_ratios"] = dict(sorted(ratios.items(), key=lambda kv: float(kv[0])))
    if out["measure"]["volume_method"] == "ellipse" and len(ratios) < 2:
        _bad("The elliptical body volume needs height:width ratios along the body. Enter them, or use the circular method.")
    g = m.get("exclude_grade")
    out["measure"]["exclude_grade"] = None if g in (None, "", 0, "0") else int(_pct(g, "The grade to leave out", 2, 3))
    out["measure"]["volume_min_widths"] = int(_pct(m.get("volume_min_widths", 3), "The widths body volume needs", 0, 99))
    r = m.get("volume_min_range") or [20, 70]
    if not isinstance(r, (list, tuple)) or len(r) != 2 or _pct(r[0], "Where those widths are") >= _pct(r[1], "Where those widths are"):
        _bad("Where body volume needs its widths is a lower and a higher percent of length.")
    out["measure"]["volume_min_range"] = [float(r[0]), float(r[1])]
    gu = m.get("grade_use") or GRADE_USE
    ok = {d["id"] for d in GRADES}
    if not isinstance(gu, dict) or set(gu) != set(GRADE_USE) or any(not isinstance(v, list) or set(v) - ok for v in gu.values()):
        _bad("Which grades count for which measures isn't valid.")
    out["measure"]["grade_use"] = {k: [d["id"] for d in GRADES if d["id"] in gu[k]] for k in GRADE_USE}
    out["markup"] = {"categories": json.loads(json.dumps(MARKUP_CATEGORIES))}
    gone = [f"{k.removeprefix('markup:')} ({n})" for k, n in in_use.items() if n and k not in
            {b["id"] for b in out["follow"]["behaviors"]} | {c["id"] for c in cal} | {"body_condition"}]
    if gone:
        _bad("These are still used by annotations, so they can't be removed: " + ", ".join(gone) + ".")
    return out


def merged(t: dict | None) -> dict:
    """A template with every setting there: the defaults under whatever the project has."""
    t = t or {}
    d = json.loads(json.dumps(DEFAULT_TEMPLATE))
    out = {"follow": {**d["follow"], **(t.get("follow") or {})}, "measure": {**d["measure"], **(t.get("measure") or {})},
           "markup": d["markup"]}
    # the body parts are the program's own: a project keeps only its colors (and gets any parts added since)
    mine = {p.get("id"): p for p in out["follow"].get("parts") or []}
    out["follow"]["parts"] = [{**p, "color": mine.get(p["id"], {}).get("color", p["color"])} for p in PARTS]
    order = [p for p in out["follow"].get("position_order") or [] if p in ("blowholes", "rostrum")]       # the fluke notch no longer gives one
    out["follow"]["position_order"] = (order or ["blowholes", "rostrum"]) + ["approximate"]
    out["measure"]["grade_use"] = {**d["measure"]["grade_use"], **(out["measure"].get("grade_use") or {})}
    # behaviors added to the defaults since the project was made join it once (before Other), without a key that's taken;
    # one taken out afterwards stays out. "Flukes out" is now called "Fluke dive".
    beh = out["follow"]["behaviors"] = [dict(b) for b in out["follow"].get("behaviors") or []]
    seen = set(out["follow"].get("defaults_seen") or [b.get("id") for b in beh])
    for b in beh:
        if b.get("id") == "flukes_out" and b.get("name") == "Flukes out":
            b["name"] = "Fluke dive"
    have, keys = {b.get("id") for b in beh}, {b.get("key") for b in beh if b.get("key")}
    for b in d["follow"]["behaviors"]:
        if b["id"] not in seen and b["id"] not in have:
            new = {**b, "key": b["key"] if b.get("key") not in keys else None}
            at = next((i for i, x in enumerate(beh) if x.get("id") == "other"), len(beh))
            beh.insert(at, new)
            keys.add(new["key"])
    out["follow"]["defaults_seen"] = sorted(seen | {b["id"] for b in d["follow"]["behaviors"]})
    return out


def behavior_def(template: dict, bid: str) -> dict | None:
    return next((b for b in template["follow"]["behaviors"] if b["id"] == bid), None)


def calibration_def(template: dict, cid: str) -> dict | None:
    return next((c for c in template["measure"]["calibration"] if c["id"] == cid), None)


# ---------------------------------------------------------------- one flight's annotations
def _id(p):
    return p + secrets.token_hex(4)


def _source(v) -> str:
    v = str(v or "manual")
    if not SOURCES.match(v):
        _bad("Unknown source for an annotation.")
    return v


def _step(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        _bad("The step must be a number of seconds.")
    if not 0.1 <= x <= 60:
        _bad("The step must be from 0.1 to 60 seconds.")
    return round(x, 3)


def _label(v, what="A name", n=40) -> str:
    v = str(v or "").strip()[:n]
    if not v:
        _bad(f"{what} is needed.")
    return v


FLIGHT_STATES = {"not_started": "Not started", "in_progress": "In progress", "complete": "Complete", "nothing": "Nothing to annotate"}
CLOSED = ("complete", "nothing")


def status_of(data: dict) -> dict:
    """A flight's status from its annotations: {state, name, by, at, counts}. Marked complete or nothing to annotate, or
    else in progress if anything has been annotated, or not started."""
    st = data.get("status") or {}
    counts = {k: len(data.get(k) or []) for k in ("animals", "follows", "steps", "behaviors", "measurements", "markups")}
    state = st.get("state") if st.get("state") in CLOSED else ("in_progress" if any(counts.values()) else "not_started")
    return {"state": state, "name": FLIGHT_STATES[state], "by": st.get("by", "") if state in CLOSED else "", "at": st.get("at") if state in CLOSED else None,
            "counts": counts, "history": st.get("history", [])}


class Store:
    def __init__(self, folder: Path, fid: str, key: str | None = None, path: Path | None = None):
        # key: the file's name when it isn't the flight's (a team's second round: <fid>.r2); path: a file read elsewhere
        self.path = path or folder / "annotations" / f"{key or fid}.json"
        self.lock = threading.RLock()            # edits hold it, one at a time; frozen() takes a copy under it
        empty = {"format": FORMAT, "flight": fid, "animals": [], "follows": [], "steps": [], "behaviors": [], "measurements": [], "markups": []}
        self.data = read_json(self.path, None, f"The annotations of flight {fid}")
        if not isinstance(self.data, dict):
            self.data = empty
        if self.data.get("format") != FORMAT:
            raise AnnotationError(f"{self.path.name} is in format {self.data.get('format')}, and this version reads {FORMAT}.")
        for k, v in empty.items():
            self.data.setdefault(k, v if not isinstance(v, list) else [])

    def save(self):
        if self.path is None:
            raise AnnotationError("A copy taken for reading can't be saved.")
        write_json(self.path, self.data)

    # -------------------------------------------------------- status
    def status(self) -> dict:
        return status_of(self.data)

    def closed(self) -> bool:
        return self.status()["state"] in CLOSED

    def set_status(self, state: str, who: str):
        """Mark the flight complete or nothing to annotate, or reopen it ("open"). Reopening keeps the marked version."""
        if state not in (*CLOSED, "open"):
            _bad("A flight is marked complete, nothing to annotate, or reopened.")
        was = self.status()
        if state == "nothing" and any(was["counts"][k] for k in ("follows", "measurements")):
            _bad("This flight has follows or measurements, so it isn't one with nothing to annotate. Mark it complete instead.")
        if state == "open" and was["state"] in CLOSED and self.path is not None:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            write_json(self.path.with_name(f"{self.path.stem}.marked-{stamp}.json"), self.data, keep=False)
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        hist = (self.data.get("status") or {}).get("history", [])[-49:] + [{"state": state, "by": who, "at": at}]
        self.data["status"] = {"state": None if state == "open" else state, "by": who, "at": at, "history": hist}
        self.save()

    def frozen(self) -> "Store":
        """A copy of the annotations as they are now, for work done in the background (exports, tables, metrics) while
        editing goes on: it never sees an edit half made. Taken under the lock that edits hold."""
        with self.lock:
            c = Store.__new__(Store)
            c.__dict__.update(self.__dict__)
            c.data, c.path, c.lock = copy.deepcopy(self.data), None, threading.RLock()
        return c

    def counts(self) -> dict:
        """How many records use each behavior, measurement kind and calibration object."""
        n = {}
        for x in self.data["behaviors"]:
            n[x["type"]] = n.get(x["type"], 0) + 1
        for x in self.data["measurements"]:
            n[x["type"]] = n.get(x["type"], 0) + 1
        return n

    # -------------------------------------------------------- animals
    def animal(self, aid):
        a = next((x for x in self.data["animals"] if x["id"] == aid), None)
        if a is None:
            _bad("That animal isn't in this flight.")
        return a

    def add_animal(self, label: str, catalog: str = "") -> dict:
        label = str(label).strip()[:20]
        if not label:
            used = {a["label"] for a in self.data["animals"]}
            label = next(c for c in (chr(65 + i % 26) + ("" if i < 26 else str(i // 26)) for i in range(1000)) if c not in used)
        if any(a["label"] == label for a in self.data["animals"]):
            _bad(f"This flight already has an animal called {label}.")
        a = {"id": _id("a"), "label": label, "catalog": str(catalog).strip()[:40], "notes": ""}
        self.data["animals"].append(a)
        self.save()
        return a

    def update_animal(self, aid: str, changes: dict) -> dict:
        a = self.animal(aid)
        for k in ("label", "catalog", "notes"):
            if k in changes:
                v = str(changes[k]).strip()[:20 if k == "label" else 40 if k == "catalog" else 2000]
                if k == "label":
                    if not v:
                        _bad("An animal needs a label.")
                    if any(x["label"] == v and x["id"] != aid for x in self.data["animals"]):
                        _bad(f"This flight already has an animal called {v}.")
                a[k] = v
        self.save()
        return a

    def remove_animal(self, aid: str):
        self.animal(aid)
        n = sum(1 for b in self.follows if b["animal"] == aid) + sum(1 for m in self.measurements if m.get("animal") == aid)
        if n:
            _bad(f"This animal has {n} follow{'s' if n > 1 else ''} or measurement{'s' if n > 1 else ''}. Delete them first.")
        for x in self.data["markups"]:           # a markup about it only loses the link
            if x.get("animal") == aid:
                x["animal"] = None
        self.data["animals"] = [a for a in self.data["animals"] if a["id"] != aid]
        self.save()

    # -------------------------------------------------------- pieces
    def _moment(self, m: dict, clips: dict) -> dict:
        c = clips.get(m.get("clip"))
        if not c:
            _bad("That clip isn't in this flight.")
        try:
            frame, media_s = int(m["frame"]), float(m["media_s"])
        except (KeyError, TypeError, ValueError):
            _bad("An annotation needs a frame and a time.")
        if not 0 <= media_s <= c["media"]["duration"] + 1 or frame < 0:
            _bad("That time isn't in the clip.")
        return {"clip": c["id"], "frame": frame, "media_s": round(media_s, 6)}

    @staticmethod
    def _pt(p, c) -> list:
        try:
            x, y = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            _bad("A point isn't a pair of numbers.")
        if not (-1 <= x <= c["media"]["width"] + 1 and -1 <= y <= c["media"]["height"] + 1):
            _bad("A point is outside the picture.")
        return [round(x, 2), round(y, 2)]

    def _pts(self, pts, lo, hi, c) -> list:
        if not isinstance(pts, list) or not lo <= len(pts) <= hi:
            _bad("That has the wrong number of points.")
        return [self._pt(p, c) for p in pts]

    def _named(self, d, c, allowed=None, n=12) -> dict:
        if d in (None, ""):
            return {}
        if not isinstance(d, dict) or len(d) > n:
            _bad("Named points are a few names, each with a point.")
        out = {}
        for k, p in d.items():
            k = str(k).strip()[:40]
            if not k or (allowed is not None and k not in allowed):
                _bad(f"“{k}” isn't a point that can be marked here.")
            if p:
                out[k] = self._pt(p, c)
        return out

    # -------------------------------------------------------- follows and their steps
    @property
    def follows(self) -> list:
        return self.data["follows"]

    @property
    def steps(self) -> list:
        return self.data["steps"]

    @property
    def behaviors(self) -> list:
        return self.data["behaviors"]

    @property
    def measurements(self) -> list:
        return self.data["measurements"]

    def follow(self, fid: str) -> dict:
        b = next((x for x in self.follows if x["id"] == fid), None)
        if b is None:
            _bad("That follow isn't there any more.")
        return b

    def add_follow(self, raw: dict, clips: dict, annotator: str) -> dict:
        self.animal(raw.get("animal"))
        b = {"id": raw.get("id") or _id("w"), "animal": raw["animal"], "start": self._moment(raw["start"], clips),
             "end": self._moment(raw["end"], clips) if raw.get("end") else None, "interval_s": _step(raw.get("interval_s", 1.0)),
             "annotator": str(raw.get("annotator") or annotator)[:60], "created": raw.get("created") or time.time(),
             "note": str(raw.get("note", ""))[:2000]}
        if any(x["id"] == b["id"] for x in self.follows):
            _bad("A follow with that id is already there.")
        self._order(b)
        self.follows.append(b)
        self.save()
        return b

    def update_follow(self, fid: str, changes: dict, clips: dict) -> dict:
        b = self.follow(fid)
        new = dict(b)
        for k, v in changes.items():
            if k in ("start", "end"):
                new[k] = self._moment(v, clips) if v else None
                if k == "start" and not v:
                    _bad("A follow needs a start.")
            elif k == "interval_s":
                if any(x["follow"] == fid for x in self.steps):
                    _bad("The step can't change once the follow has steps: they would move.")
                new["interval_s"] = _step(v)
            elif k == "note":
                new["note"] = str(v)[:2000]
            elif k == "animal":                 # the follow was of another animal: its steps and behaviors go with it
                self.animal(v)
                new["animal"] = v
            else:
                _bad(f"{k} can't be changed.")
        self._order(new)
        b.clear()
        b.update(new)
        self.save()
        return b

    @staticmethod
    def _order(b):
        e = b.get("end")
        if e and e["clip"] == b["start"]["clip"] and e["media_s"] <= b["start"]["media_s"]:
            _bad("A follow's end has to be after its start.")

    def remove_follow(self, fid: str) -> dict:
        b = self.follow(fid)
        self.data["follows"] = [x for x in self.follows if x["id"] != fid]
        self.data["steps"] = [x for x in self.steps if x["follow"] != fid]
        self.data["behaviors"] = [x for x in self.behaviors if x["follow"] != fid]
        self.save()
        return b

    def put_step(self, fid: str, k: int, raw: dict, clips: dict, annotator: str) -> dict:
        """Make or replace step k of a follow, whole. Pixels are of the frame it was marked on."""
        self.follow(fid)
        k = int(k)
        if not 0 <= k <= 100_000:
            _bad("That step isn't in the follow.")
        m = self._moment(raw, clips)
        c = clips[m["clip"]]
        state = raw.get("state")
        if state not in STATES:
            _bad("A step's state is above, below or out (of view).")
        heading = raw.get("heading")
        st = {"follow": fid, "k": k, **m, "state": state,
              "points": self._named(raw.get("points"), c, {p["id"] for p in PARTS if p["id"] != "other"}),
              "others": self._named(raw.get("others"), c),
              "heading": self._pts(heading, 2, 2, c) if heading else None,
              "note": str(raw.get("note", ""))[:2000], "source": _source(raw.get("source")),
              "annotator": str(raw.get("annotator") or annotator)[:60], "edited": time.time()}
        old = next((x for x in self.steps if x["follow"] == fid and x["k"] == k), None)
        if old:
            st["created"] = old.get("created", st["edited"])
            old.clear()
            old.update(st)
        else:
            st["created"] = st["edited"]
            self.steps.append(st)
        self.save()
        return old or st

    def remove_step(self, fid: str, k: int):
        self.data["steps"] = [x for x in self.steps if not (x["follow"] == fid and x["k"] == int(k))]
        self.save()

    # -------------------------------------------------------- behaviors
    def behavior(self, bid):
        x = next((b for b in self.behaviors if b["id"] == bid), None)
        if x is None:
            _bad("That behavior isn't there any more.")
        return x

    def add_behavior(self, raw: dict, template: dict, clips: dict, annotator: str) -> dict:
        self.follow(raw.get("follow"))
        d = behavior_def(template, raw.get("type"))
        if not d:
            _bad("That behavior isn't in the definitions.")
        x = {"id": raw.get("id") or _id("b"), "follow": raw["follow"], "type": d["id"], **self._moment(raw, clips),
             "name": _label(raw.get("name"), "A name for this behavior") if d["id"] == "other" else "",
             "note": str(raw.get("note", ""))[:2000], "source": _source(raw.get("source")),
             "annotator": str(raw.get("annotator") or annotator)[:60], "created": raw.get("created") or time.time()}
        if any(b["id"] == x["id"] for b in self.behaviors):
            _bad("A behavior with that id is already there.")
        self.behaviors.append(x)
        self.save()
        return x

    def update_behavior(self, bid: str, changes: dict, template: dict, clips: dict) -> dict:
        x = self.behavior(bid)
        new = dict(x)
        for k, v in changes.items():
            if k in ("clip", "frame", "media_s"):
                new.update(self._moment({**{y: new[y] for y in ("clip", "frame", "media_s")}, k: v}, clips))
            elif k == "note":
                new["note"] = str(v)[:2000]
            elif k == "name" and x["type"] == "other":
                new["name"] = _label(v, "A name for this behavior")
            elif k == "type":
                d = behavior_def(template, v)
                if not d:
                    _bad("That behavior isn't in the definitions.")
                new["type"] = d["id"]
            else:
                _bad(f"{k} can't be changed.")
        new["edited"] = time.time()
        x.clear()
        x.update(new)
        self.save()
        return x

    def remove_behavior(self, bid: str) -> dict:
        x = self.behavior(bid)
        self.data["behaviors"] = [b for b in self.behaviors if b["id"] != bid]
        self.save()
        return x

    # -------------------------------------------------------- measurements
    def measurement(self, mid):
        x = next((m for m in self.measurements if m["id"] == mid), None)
        if x is None:
            _bad("That measurement isn't there any more.")
        return x

    def _measure_fields(self, x: dict, raw: dict, template: dict, c: dict, partial: bool) -> None:
        typ = x["type"]
        if "pts" in raw or not partial:
            lo, hi = (0, 200) if typ == "body_condition" else (2, 2)     # body condition: landmarks first; calibration: two ends
            x["pts"] = self._pts(raw.get("pts", [] if typ == "body_condition" else None), lo, hi, c)
        if typ == "body_condition":
            if "landmarks" in raw or not partial:
                x["landmarks"] = self._named(raw.get("landmarks"), c, {lm["id"] for lm in LANDMARKS})
            if "skipped" in raw or not partial:
                x["skipped"] = sorted({str(s) for s in (raw.get("skipped") or []) if s in {lm["id"] for lm in LANDMARKS}})
            if "midline" in raw or not partial:        # the landmarks it runs through; None: the default for the view
                v = raw.get("midline")
                if v is not None:
                    if not isinstance(v, list) or any(i not in MIDLINE_THROUGH for i in v):
                        _bad("The midline runs through the rostrum tip, blowholes, insertion and fluke notch, or some of them.")
                    v = [i for i in MIDLINE_THROUGH if i in v]
                    if len(v) < 2:
                        _bad("The midline needs two landmarks at least: where it starts and where it ends.")
                x["midline"] = v
            if "background" in raw or not partial:     # points on water only, near the animal: what isn't whale, for training
                x["background"] = self._pts(raw.get("background") or [], 0, 20, c)
            if "widths" in raw or not partial:
                x["widths"] = _widths(raw.get("widths"))
            if "grades" in raw or not partial:
                g = raw.get("grades") or {}
                if not isinstance(g, dict):
                    _bad("Grades are 1, 2 or 3 for each attribute.")
                ok = {d["id"] for d in GRADES}
                x["grades"] = {}
                for k, v in g.items():
                    if k not in ok:
                        _bad(f"“{k}” isn't a graded attribute.")
                    if v in (None, ""):
                        continue
                    if v not in (1, 2, 3, "1", "2", "3"):
                        _bad("A grade is 1 (good), 2 (medium) or 3 (poor).")
                    x["grades"][k] = int(v)
        if x["kind"] == "animal" and ("orientation" in raw or not partial):
            o = raw.get("orientation") or "dorsal"
            if o not in {d["id"] for d in ORIENTATIONS}:
                _bad("The orientation is back, right side, left side or belly up.")
            x["orientation"] = o

    def add_measurement(self, raw: dict, template: dict, clips: dict, annotator: str) -> dict:
        kind = raw.get("kind")
        if kind == "animal":
            if raw.get("type") not in {d["id"] for d in ANIMAL_MEASURES}:
                _bad("That isn't a kind of animal measurement.")
            self.animal(raw.get("animal"))
        elif kind == "calibration":
            if not calibration_def(template, raw.get("type")):
                _bad("That calibration object isn't in the definitions.")
        else:
            _bad("A measurement is of an animal or of a calibration object.")
        x = {"id": raw.get("id") or _id("m"), "kind": kind, "type": raw["type"], "animal": raw.get("animal") if kind == "animal" else None,
             **self._moment(raw, clips), "name": "", "note": str(raw.get("note", ""))[:2000], "source": _source(raw.get("source")),
             "annotator": str(raw.get("annotator") or annotator)[:60], "created": raw.get("created") or time.time()}
        if any(m["id"] == x["id"] for m in self.measurements):
            _bad("A measurement with that id is already there.")
        self._measure_fields(x, raw, template, clips[x["clip"]], partial=False)
        self.measurements.append(x)
        self.save()
        return x

    def update_measurement(self, mid: str, changes: dict, template: dict, clips: dict) -> dict:
        x = self.measurement(mid)
        new = json.loads(json.dumps(x))
        c = clips[x["clip"]]
        rest = {}
        for k, v in changes.items():
            if k in ("pts", "landmarks", "skipped", "widths", "grades", "orientation", "background", "midline"):
                rest[k] = v
            elif k == "note":
                new["note"] = str(v)[:2000]
            elif k == "animal" and x["kind"] == "animal":
                self.animal(v)
                new["animal"] = v
            elif k == "source":
                new["source"] = _source(v)
            else:
                _bad(f"{k} can't be changed.")
        if rest:
            self._measure_fields(new, rest, template, c, partial=True)
        new["edited"] = time.time()
        x.clear()
        x.update(new)
        self.save()
        return x

    def remove_measurement(self, mid: str) -> dict:
        x = self.measurement(mid)
        self.data["measurements"] = [m for m in self.measurements if m["id"] != mid]
        self.save()
        return x

    # -------------------------------------------------------- markup: points, paths, polygons and remarks on a frame
    @property
    def markups(self) -> list:
        return self.data["markups"]

    def markup(self, mid):
        x = next((m for m in self.markups if m["id"] == mid), None)
        if x is None:
            _bad("That markup isn't there any more.")
        return x

    def _markup_pts(self, shape, pts, c) -> list:
        if shape not in MARKUP_SHAPES:
            _bad("A markup is a point, a path, a polygon, a frame or a clip.")
        lo, hi = MARKUP_SHAPES[shape]
        return self._pts(pts or [], lo, hi, c)

    def add_markup(self, raw: dict, template: dict, clips: dict, annotator: str) -> dict:
        """A markup, numbered in the flight (M1, M2…): a number is never given again, even when its markup is deleted
        (one put back by undo keeps its own)."""
        cat = _markup_category(template, raw.get("category") or "none")
        shape = raw.get("shape")
        n = raw.get("n") if isinstance(raw.get("n"), int) and raw["n"] > 0 else None
        nxt = max([self.data.get("markup_next") or 1] + [m["n"] + 1 for m in self.markups if m.get("n")])
        if n is None or any(m.get("n") == n for m in self.markups):
            n = nxt
        x = {"id": raw.get("id") or _id("k"), "n": n, "shape": shape, "category": cat["id"], "other": _markup_other(cat, raw.get("other")),
             **self._moment(raw, clips), "end": None, "pts": [], "text": _markup_text(raw.get("text")), "animal": None,
             "status": raw.get("status") if raw.get("status") in ("open", "resolved") and cat["track"] else ("open" if cat["track"] else None),
             "resolved_by": str(raw.get("resolved_by") or "")[:60], "resolved_at": raw.get("resolved_at"),
             "saves": [s for s in raw.get("saves") or [] if isinstance(s, dict)][:200],
             "annotator": str(raw.get("annotator") or annotator)[:60], "created": raw.get("created") or time.time()}
        if any(m["id"] == x["id"] for m in self.markups):
            _bad("A markup with that id is already there.")
        x["pts"] = self._markup_pts(shape, raw.get("pts"), clips[x["clip"]])
        if raw.get("animal"):
            x["animal"] = self.animal(raw["animal"])["id"]
        if shape == "clip":
            if not raw.get("end"):
                _bad("A clip needs an end.")
            x["end"] = self._markup_end(x, raw["end"], clips)
        self.data["markup_next"] = max(nxt, n + 1)
        self.markups.append(x)
        self.save()
        return x

    def _markup_end(self, x: dict, end, clips: dict) -> dict:
        e = self._moment(end, clips)
        if e["clip"] == x["clip"] and e["media_s"] <= x["media_s"]:
            _bad("A clip's end comes after its start.")
        return e

    def update_markup(self, mid: str, changes: dict, template: dict, clips: dict, who: str) -> dict:
        x = self.markup(mid)
        new = json.loads(json.dumps(x))
        if "category" in changes or "other" in changes:
            cat = _markup_category(template, changes.get("category", new["category"]))
            new["category"] = cat["id"]
            new["other"] = _markup_other(cat, changes.get("other", new.get("other")))
            if cat["track"] and not new.get("status"):
                new["status"] = "open"
            elif not cat["track"]:
                new["status"], new["resolved_by"], new["resolved_at"] = None, "", None
        for k, v in changes.items():
            if k in ("category", "other"):
                continue
            if k == "text":
                new["text"] = _markup_text(v)
            elif k == "pts":
                new["pts"] = self._markup_pts(new["shape"], v, clips[new["clip"]])
            elif k == "animal":
                new["animal"] = self.animal(v)["id"] if v else None
            elif k == "start":                   # a clip's start (or a frame's frame)
                if new["shape"] not in ("clip", "frame"):
                    _bad("Only a frame or a clip can be moved to another moment.")
                new.update(self._moment(v, clips))
            elif k == "end":
                if new["shape"] != "clip":
                    _bad("Only a clip has an end.")
                new["end"] = self._markup_end(new, v, clips)
            elif k == "status":
                if v not in ("open", "resolved"):
                    _bad("A markup is open or resolved.")
                if not _markup_category(template, new["category"])["track"]:
                    _bad("Only flags and issues are open or resolved.")
                new["status"] = v
                new["resolved_by"], new["resolved_at"] = (who, time.time()) if v == "resolved" else ("", None)
            else:
                _bad(f"{k} can't be changed.")
        if new["shape"] == "clip" and new["end"]["clip"] == new["clip"] and new["end"]["media_s"] <= new["media_s"]:
            _bad("A clip's end comes after its start.")
        new["edited"] = time.time()
        x.clear()
        x.update(new)
        self.save()
        return x

    def add_markup_save(self, mid: str, raw: dict, who: str) -> dict:
        """A record that the markup's frame or clip was saved as a file: when, who, where, and with what settings."""
        x = self.markup(mid)
        kind = raw.get("kind")
        if kind not in ("frame", "clip"):
            _bad("A save is of a frame or a clip.")
        path = str(raw.get("path") or "")[:1000]
        if not path:
            _bad("A save needs the file it went to.")
        settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
        x.setdefault("saves", []).append({"kind": kind, "path": path, "files": [str(f)[:1000] for f in raw.get("files") or []][:5],
                                          "settings": json.loads(json.dumps(settings)), "by": who, "at": time.time()})
        self.save()
        return x

    def set_label(self, key, off) -> dict:
        """A saved annotation's label moved on the frame: its offset from its usual place, in the original's pixels (None puts it
        back). Only drawing: it changes no result."""
        if not isinstance(key, str) or not re.fullmatch(r"[kms]:[\w-]{1,40}", key):
            _bad("That isn't a label of an annotation.")
        labels = self.data.setdefault("labels", {})
        if off is None:
            labels.pop(key, None)
        else:
            try:
                dx, dy = float(off[0]), float(off[1])
            except (TypeError, ValueError, IndexError):
                _bad("A label's place is a pair of numbers.")
            if max(abs(dx), abs(dy)) > 20000:
                _bad("That's too far from what it labels.")
            labels[key] = [round(dx, 1), round(dy, 1)]
        self.save()
        return labels

    def remove_markup(self, mid: str) -> dict:
        x = self.markup(mid)
        self.data["markups"] = [m for m in self.markups if m["id"] != mid]
        self.save()
        return x


def _markup_other(cat: dict, v) -> str:
    """The name typed for a markup of category Other (needed there; none for the others)."""
    if cat["id"] != "other":
        return ""
    v = " ".join(str(v or "").split())[:60]
    if not v:
        _bad("Type what Other is (such as Entanglement).")
    return v


def _markup_text(v) -> str:
    return str(v or "")[:2000]


def _markup_category(template: dict, cid) -> dict:
    c = next((x for x in MARKUP_CATEGORIES if x["id"] == cid), None)
    if not c:
        _bad("A markup's category is None, Measurement, Region of interest, Showcase, Flag, Issue or Other.")
    return c


def _widths(w) -> dict | None:
    """Widths across the midline: at each station (a share of its length), how far each edge is, in pixels, and whether
    it was skipped (can't be seen) or has one side copied from the other (mirrored: the side copied onto)."""
    if w in (None, ""):
        return None
    if not isinstance(w, dict) or not isinstance(w.get("stations"), list) or len(w["stations"]) > 99:
        _bad("Widths are a list of up to 99 stations.")
    out = []
    for st in w["stations"]:
        try:
            f = float(st["f"])
        except (KeyError, TypeError, ValueError):
            _bad("Each width needs its place along the length.")
        if not 0 < f < 1:
            _bad("A width's place along the length is between 0 and 1.")

        def side(k):
            v = st.get(k)
            if v in (None, ""):
                return None
            v = float(v)
            if not 0 <= v <= 20000:
                _bad("A width's edge is too far away.")
            return round(v, 2)
        mir = st.get("mirrored")
        if mir not in (None, "", "l", "r"):
            _bad("A mirrored width names the side copied onto: l or r.")
        out.append({"f": round(f, 5), "l": side("l"), "r": side("r"), "skipped": bool(st.get("skipped")), "mirrored": mir or None})
    return {"step_pct": float(w.get("step_pct") or 5), "stations": sorted(out, key=lambda x: x["f"])}


def stations(step_pct: float) -> list[float]:
    """The shares of a length where its widths go: every step_pct percent, leaving out both ends."""
    n = round(100 / step_pct)
    return [round(k / n, 5) for k in range(1, n)]
