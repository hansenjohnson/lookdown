"""A survey's flight list (a spreadsheet kept in the field: one row per flight, with its date, flight number, drone, pilot,
observer, purpose, log file…), read for Setup › Flight's metadata.

.xlsx and .csv are read. An .xlsx is read directly (it is a zip of XML), with no other package: the first sheet with
rows, its first row the headers. Dates and times come back as text (2026-08-14, 14:14).

Each flight is matched to a row by its flight log's file name (the "Flight Record File" column), or else by its date and
flight number (such as 1P, found in the flight's name). Columns are recognized by their headers (FIELDS); the others are
kept as they are and shown as "other columns".
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .project import ProjectError

# the metadata a flight has, with the headers each is recognized by (lower case, without punctuation)
FIELDS = [
    ("date", "Date", ["date", "flight date", "survey date"]),
    ("flight_no", "Flight number", ["flight no", "flight number", "flight", "flight id", "flight num", "flt"]),
    ("drone", "Drone", ["uas", "drone", "aircraft", "uav", "drone name", "airframe"]),
    ("pilot", "Pilot", ["pic", "pilot", "pilot in command", "rpic"]),
    ("observer", "Visual observer", ["vo", "observer", "visual observer"]),
    ("purpose", "Purpose", ["sample type", "purpose", "flight purpose", "flight type", "type"]),
    ("cruise", "Cruise ID", ["cruise", "cruise id", "trip", "survey", "project"]),
    ("area", "Operation area", ["area", "operation area", "operating area", "location", "site", "region"]),
    ("takeoff", "Takeoff time", ["takeoff time", "takeoff", "launch time"]),
    ("landing", "Landing time", ["landing time", "landing", "recovery time"]),
    ("log_file", "Flight log file", ["flight record file", "flight record", "flight log", "log file", "airdata file", "log"]),
    ("notes", "Field notes", ["field notes", "notes", "comments", "remarks"]),
]
FIELD_NAMES = {k: n for k, n, _ in FIELDS}


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9#]+", " ", str(s or "").lower()).strip()


# ------------------------------------------------------------ reading
def _xlsx(path: Path) -> list[list]:
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared = []
        if "xl/sharedStrings.xml" in names:
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
        # which cell styles are dates or times
        datey = set()
        if "xl/styles.xml" in names:
            st = ET.fromstring(z.read("xl/styles.xml"))
            custom = {int(n.get("numFmtId")): n.get("formatCode", "") for n in st.findall("m:numFmts/m:numFmt", ns)}
            for i, xf in enumerate(st.findall("m:cellXfs/m:xf", ns)):
                fid = int(xf.get("numFmtId", 0))
                code = custom.get(fid, "")
                if 14 <= fid <= 22 or 45 <= fid <= 47 or re.search(r"[dmyhs]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", code.lower())):
                    datey.add(i)
        # the sheets, in workbook order
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        sheets = []
        for sh in wb.findall("m:sheets/m:sheet", ns):
            t = rels.get(sh.get(rel_ns), "")
            t = t.lstrip("/") if t.startswith("/") else "xl/" + t
            if t in names:
                sheets.append(t)
        for name in sheets:
            rows = []
            for row in ET.fromstring(z.read(name)).iter("{%s}row" % ns["m"]):
                out = {}
                for c in row.findall("m:c", ns):
                    ref, typ, s = c.get("r", ""), c.get("t"), int(c.get("s", 0))
                    col = 0
                    for ch in re.match(r"[A-Z]+", ref).group(0):
                        col = col * 26 + ord(ch) - 64
                    v = c.find("m:v", ns)
                    if typ == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter("{%s}t" % ns["m"]))
                    elif v is None:
                        val = None
                    elif typ == "s":
                        val = shared[int(v.text)]
                    elif typ in ("str", "e"):
                        val = v.text
                    elif typ == "b":
                        val = v.text == "1"
                    else:
                        x = float(v.text)
                        val = _serial(x) if s in datey else (int(x) if x == int(x) else x)
                    out[col - 1] = val
                if out:
                    rows.append([out.get(i) for i in range(max(out) + 1)])
            if len(rows) > 1:
                return rows
    return []


def _serial(x: float) -> str:
    """An Excel date or time (days since 1899-12-30) as text."""
    if 0 <= x < 1:                      # a time of day
        s = round(x * 86400)
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}" + (f":{s % 60:02d}" if s % 60 else "")
    d = dt.datetime(1899, 12, 30) + dt.timedelta(days=x)
    return d.strftime("%Y-%m-%d") if d.time() == dt.time() else d.strftime("%Y-%m-%d %H:%M")


def read(path: Path) -> dict:
    """{headers, rows: [{header: value}], fields: {field: header}} from an .xlsx or .csv flight list."""
    path = Path(path)
    if not path.is_file():
        raise ProjectError(f"The flight list {path} isn't there.")
    try:
        if path.suffix.lower() in (".xlsx", ".xlsm"):
            table = _xlsx(path)
        elif path.suffix.lower() in (".csv", ".txt"):
            text = path.read_bytes().decode("utf-8-sig", errors="replace")
            table = list(csv.reader(io.StringIO(text)))
        else:
            raise ProjectError("A flight list is an Excel workbook (.xlsx) or a CSV file.")
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as e:
        raise ProjectError(f"The flight list couldn't be read ({e}).")
    table = [r for r in table if any(v not in (None, "") for v in r)]
    if len(table) < 2:
        raise ProjectError("The flight list has no rows under its headers.")
    head = [str(h).strip() if h not in (None, "") else f"Column {i + 1}" for i, h in enumerate(table[0])]
    rows = []
    for r in table[1:]:
        rows.append({head[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r[:len(head)])})
    fields, used = {}, set()
    for key, _, names in FIELDS:            # each field: the first header that is one of its names
        for h in head:
            if _norm(h) in names and h not in used:
                fields[key] = h
                used.add(h)
                break
    return {"headers": head, "rows": rows, "fields": fields}


# ------------------------------------------------------------ matching a flight to its row
def _flight_no(name: str) -> str | None:
    m = re.search(r"(?:^|[\s_-])(\d+[A-Za-z]{1,3})$", name.strip())
    return m.group(1).upper() if m else None


def match(table: dict, rec: dict, start_utc: float | None, tz_h: float) -> tuple[int | None, str]:
    """The row of a flight, and how it was found: by its log file's name, or by its date and flight number."""
    F, rows = table["fields"], table["rows"]
    log = Path((rec.get("log") or {}).get("path") or "").name.lower()
    if log and "log_file" in F:
        for i, r in enumerate(rows):
            if Path(r.get(F["log_file"], "")).name.lower() == log:
                return i, "its log file’s name"
    no = _flight_no(rec.get("name", ""))
    day = None
    if start_utc is not None:
        day = (dt.datetime.fromtimestamp(start_utc, dt.timezone.utc) + dt.timedelta(hours=tz_h)).strftime("%Y-%m-%d")
    if no and day and "date" in F and "flight_no" in F:
        for i, r in enumerate(rows):
            if str(r.get(F["date"], ""))[:10] == day and str(r.get(F["flight_no"], "")).strip().upper() == no:
                return i, "its date and flight number"
    return None, ""


def metadata(table: dict | None, row: int | None, own: dict) -> dict:
    """A flight's metadata: each field from its row of the flight list, unless typed in for the flight (own)."""
    out = []
    r = table["rows"][row] if table and row is not None and 0 <= row < len(table["rows"]) else None
    F = table["fields"] if table else {}
    for key, name, _ in FIELDS:
        listed = r.get(F[key], "") if r is not None and key in F else ""
        mine = own.get(key)
        out.append({"key": key, "name": name, "value": mine if mine not in (None, "") else listed,
                    "source": "typed" if mine not in (None, "") else "list" if listed else "", "listed": listed})
    extra = [{"name": h, "value": v} for h, v in (r or {}).items() if h not in set(F.values()) and v not in ("", None, "NA")]
    return {"fields": out, "extra": extra}
