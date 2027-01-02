"""A project: a folder with project.json, holding everything a person decided and nothing that can be worked out.

Projects are kept in the program's own folder (config.projects_dir), each named after the project, with
the small files made while working: annotations, the catalog of the data folder, results of matching
logs to the picture. Exports are written there too. Playback copies of videos are kept per computer.

Imagery and logs are only ever read. Their paths are stored relative to the data folder, and where the
data folder is (a drive's letter or name) is kept in each computer's settings, not in the project.
"""
from __future__ import annotations

import json
import math
import os
import re
import secrets
from pathlib import Path, PurePosixPath

import numpy as np

from . import __version__, importers, timesync
from .catalog import Catalog
from .config import add_recent, projects_dir, read_json, save_settings, settings, write_json
from .annotations import DEFAULT_TEMPLATE, Store, check_template, merged, status_of
from .flight import PLATFORMS, Flight, thermal_view

FORMAT = 1


KIND_NAMES = {"log": "flight log", "lidar": "lidar log", "vessel": "vessel track"}

class ProjectError(Exception):
    pass


def _id(prefix: str) -> str:
    return prefix + secrets.token_hex(4)


class Project:
    def __init__(self, folder: Path, data: dict):
        self.folder, self.data, self._flights, self._stores = folder, data, {}, {}
        self.rounds: dict[str, int] = {}       # in a team, the round of each flight being annotated (1 unless chosen)
        self.data["template"] = merged(self.data.get("template"))      # with any settings added since it was saved

    # ------------------------------------------------------------ files
    @classmethod
    def new(cls, name: str, data_root: Path) -> "Project":
        """A new project in the program's projects folder: only a name and the data folder are needed."""
        name = str(name).strip()
        safe = re.sub(r"[^\w .()-]+", "_", name).strip(" .")
        if not safe:
            raise ProjectError("Give the project a name.")
        if any(x["name"].casefold() == name.casefold() for x in list_projects()):
            raise ProjectError(f"There is already a project called {name}.")
        folder = projects_dir() / safe
        if folder.exists():
            raise ProjectError(f"There is already a folder called {safe} in the projects folder.")
        return cls.create(folder, name, data_root)

    @classmethod
    def create(cls, folder: Path, name: str, data_root: Path) -> "Project":
        if (folder / "project.json").exists():
            raise ProjectError("That folder already holds a project. Open it instead.")
        if not data_root.is_dir():
            raise ProjectError(f"The data folder {data_root} isn't there.")
        p = cls(folder, {"format": FORMAT, "app_version": __version__, "id": _id("p"), "name": name.strip() or folder.name,
                         "flights": [], "template": json.loads(json.dumps(DEFAULT_TEMPLATE))})
        p.save()
        p.set_root(data_root)
        return p

    @classmethod
    def load(cls, folder: Path) -> "Project":
        f = folder / "project.json"
        if not f.exists() and not (folder / ".project.json.bak").exists():
            raise ProjectError(f"There is no project in {folder}.")
        data = read_json(f, None, f"The project file in {folder}")
        if not isinstance(data, dict):
            raise ProjectError(f"The project in {folder} can't be read.")
        if data.get("format") != FORMAT or "id" not in data:
            raise ProjectError(f"This project was saved in format {data.get('format')}, and this version reads format {FORMAT}.")
        p = cls(folder, data)
        add_recent(folder)
        return p

    def save(self):
        self.data["app_version"] = __version__
        write_json(self.folder / "project.json", self.data)
        add_recent(self.folder)

    @staticmethod
    def _roots() -> dict:
        r = settings().get("data_roots")
        return r if isinstance(r, dict) else {}

    def set_root(self, root: Path):
        """Where the data folder is on this computer. Written to this computer's settings, never to the project."""
        root = root.resolve()
        try:
            rel = Path(os.path.relpath(root, self.folder.resolve())).as_posix()
        except ValueError:          # another drive on Windows
            rel = None
        save_settings({"data_roots": {**self._roots(), self.data["id"]: {"path": str(root), "relative": rel}}})

    @property
    def root(self) -> Path:
        r = self._roots().get(self.data["id"])
        if not r:
            return Path("/nonexistent-data-folder")
        here = [Path(r["path"])] + ([self.folder / r["relative"]] if r.get("relative") else [])
        return next((p for p in here if p.is_dir()), here[0])

    @property
    def has_root(self) -> bool:
        return bool(self._roots().get(self.data["id"]))

    def rename(self, name: str):
        name = str(name).strip()[:80]
        if not name:
            raise ProjectError("Give the project a name.")
        if any(x["name"].casefold() == name.casefold() and Path(x["folder"]) != self.folder for x in list_projects()):
            raise ProjectError(f"There is already a project called {name}.")
        self.data["name"] = name
        self.save()

    def path(self, rel: str) -> Path:
        p = PurePosixPath(rel)
        if p.is_absolute() or ".." in p.parts:
            raise ProjectError("A file path in this project points outside its data folder.")
        return self.root / p

    # ------------------------------------------------------------ annotations
    @property
    def team(self) -> dict | None:
        """{id, role: lead or analyst, name, analyst}, for a project shared with a team; None alone."""
        return self.data.get("team")

    @property
    def analyst(self) -> bool:
        return (self.team or {}).get("role") == "analyst"

    def ann_key(self, fid: str, rnd: int | None = None) -> str:
        """The name of a flight's annotations file: the flight's id, with the round after it from round 2 on."""
        r = rnd or self.rounds.get(fid, 1)
        return fid if r == 1 else f"{fid}.r{r}"

    def ann_file(self, fid: str, rnd: int | None = None) -> Path:
        return self.folder / "annotations" / f"{self.ann_key(fid, rnd)}.json"

    def store(self, fid: str) -> Store:
        self.record(fid)
        key = self.ann_key(fid)
        if key not in self._stores:
            self._stores[key] = Store(self.folder, fid, key)
        return self._stores[key]

    def status(self, fid: str) -> dict:
        """A flight's status (annotations.status_of), for the list of flights: from the annotations open, or read from the
        flight's file only when it has changed, so a long list stays quick."""
        return self.status_of(self.ann_key(fid))

    def status_of(self, key: str) -> dict:
        """The status of one annotations file (a flight's, or a round of it)."""
        if key in self._stores:
            return self._stores[key].status()
        f = self.folder / "annotations" / f"{key}.json"
        try:
            stamp = f.stat().st_mtime_ns
        except OSError:
            return status_of({})
        got = getattr(self, "_status_cache", {}).get(key)
        if not got or got[0] != stamp:
            got = (stamp, status_of(read_json(f, {}, None) or {}))
            self.__dict__.setdefault("_status_cache", {})[key] = got
        return got[1]

    def set_template(self, t: dict):
        used: dict[str, int] = {}
        for f in self.data["flights"]:
            for k, n in self.store(f["id"]).counts().items():
                used[k] = used.get(k, 0) + n
        self.data["template"] = check_template(t, used)
        self.save()

    # ------------------------------------------------------------ flights
    def record(self, fid: str) -> dict:
        for f in self.data["flights"]:
            if f["id"] == fid:
                return f
        raise ProjectError("That flight isn't in the project any more.")

    def flight(self, fid: str) -> Flight:
        """One flight worked out, kept until its record or the data folder changes (so editing one flight doesn't redo them all)."""
        rec = self.record(fid)
        # (its review and publishing don't change what's worked out)
        key = json.dumps([{k: v for k, v in rec.items() if k not in ("reviewed", "published", "meta", "list_row", "position_tz")}, str(self.root)], sort_keys=True, default=str)
        got = self._flights.get(fid)
        if not got or got[0] != key:
            got = self._flights[fid] = (key, Flight(json.loads(json.dumps(rec)), self.path))
            # where the flight was, kept in its record, so that the list of flights shows local times without working
            # every flight out (saved with the project's next change)
            if got[1].position_tz != rec.get("position_tz"):
                rec["position_tz"] = got[1].position_tz
        return got[1]

    def worked_out(self, fid: str) -> bool:
        return fid in self._flights

    @staticmethod
    def rough_start(rec: dict) -> float | None:
        """When a flight starts, in UTC, from its record alone: its first clip's clock mark, else the camera's clock."""
        if not rec["clips"]:
            return None
        c = rec["clips"][0]
        if c.get("anchor"):
            return c["anchor"]["utc"] - c["anchor"]["media_s"]
        made = c["media"].get("created")
        return None if made is None else made - (rec["tz_h"] * 3600 if rec.get("created_is_local") else 0)

    def find_clip(self, cid: str) -> tuple[Flight, dict]:
        """The flight and clip with this id: a clip, or the thermal video filmed with one (as a clip of its own)."""
        for f in self.data["flights"]:
            for c in f["clips"]:
                if c["id"] == cid:
                    return self.flight(f["id"]), c
                if (c.get("thermal") or {}).get("id") == cid:
                    return self.flight(f["id"]), thermal_view(c)
        raise ProjectError("That clip isn't in the project any more.")

    def _unique(self, name: str, fid: str | None = None) -> str:
        if any(f["name"].casefold() == name.casefold() and f["id"] != fid for f in self.data["flights"]):
            raise ProjectError(f"There is already a flight called {name}. Flight names have to be different.")
        return name

    def add_flights(self, chosen: list[dict]):
        names = [str(f["name"]).strip() or "Flight" for f in chosen]
        dup = next((n for n in names if [x.casefold() for x in names].count(n.casefold()) > 1), None)
        if dup:
            raise ProjectError(f"Two of the new flights are called {dup}. Flight names have to be different.")
        for n in names:
            self._unique(n)
        for f in chosen:
            if f.get("platform") not in PLATFORMS:
                raise ProjectError("Choose a platform for every flight.")
            files = [f.get("log"), f.get("lidar"), f.get("vessel")] + [x for c in f["clips"] for x in (c.get("path"), c.get("srt"), c.get("proxy"))] \
                + [x for c in f["clips"] if c.get("thermal") for x in (c["thermal"].get("path"), c["thermal"].get("srt"))]
            for x in files:
                if x:
                    self.path(x["path"] if isinstance(x, dict) else x)
            self.data["flights"].append({
                "id": _id("f"), "name": str(f["name"]).strip() or "Flight", "platform": f["platform"], "tz_h": float(f["tz_h"]),
                "created_is_local": bool(f.get("created_is_local")), "launch_height_m": None, "height_source": "auto",
                "heading_ref": None, "heading_offset_deg": 0.0, "log_nudge_s": 0.0, "camera": None, "notes": "",
                "log": f.get("log"), "lidar": f.get("lidar"), "vessel": f.get("vessel"), "vessel_offset_s": 0.0, "match_note": f.get("match_note"),
                "tz_from": f.get("tz_from") if f.get("tz_from") in TZ_FROM else None, "clips": [_new_clip(c) for c in f["clips"]]})
        self.data["flights"].sort(key=lambda f: min((c["media"].get("created") or 0 for c in f["clips"]), default=0))
        self.save()

    # what the Flight tab may change: name -> check
    FIELDS = {"name": lambda v: str(v).strip()[:80] or "Flight", "notes": lambda v: str(v)[:5000],
              "platform": lambda v: v if v in PLATFORMS else _bad("platform"),
              "tz_h": lambda v: _num(v, -14, 14), "tz_from": lambda v: v if v in TZ_FROM else None, "launch_height_m": lambda v: None if v in (None, "") else _num(v, 0, 50),
              "height_source": lambda v: v if v in ("auto", "lidar", "barometer") else _bad("height source"),
              "lidar_tilt": lambda v: v if v in ("aircraft", "box") else _bad("lidar tilt"),
              "heading_ref": lambda v: v if v in (None, "true", "magnetic") else _bad("heading reference"),
              "heading_offset_deg": lambda v: _num(v, -180, 180), "log_nudge_s": lambda v: _num(v, -3600, 3600),
              "vessel_offset_s": lambda v: _num(v, -3600, 3600),
              "camera": lambda v: _camera(v), "created_is_local": bool, "match_note": lambda v: None if not v else str(v)[:500],
              # metadata typed for the flight (over its row of the flight list), and which row is its own (None: found by itself; -1: none)
              "meta": lambda v: _meta(v), "list_row": lambda v: None if v in (None, "", "auto") else int(_num(v, -1, 100000))}

    # ------------------------------------------------------------ the survey's flight list (Setup › Flight's metadata)
    def flight_list_path(self) -> Path | None:
        got = self.data.get("flight_list")
        if not got:
            return None
        p = PurePosixPath(got)
        return self.root / p if not p.is_absolute() and ".." not in p.parts else Path(got)

    def flight_list(self) -> tuple[dict | None, str | None]:
        """The flight list, read (kept until the file changes), and what went wrong reading it."""
        from . import flightlist
        path = self.flight_list_path()
        if not path:
            return None, None
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            return None, f"The flight list {path} isn't there."
        got = getattr(self, "_fl_cache", None)
        if not got or got[0] != (str(path), stamp):
            try:
                got = ((str(path), stamp), flightlist.read(path), None)
            except ProjectError as e:
                got = ((str(path), stamp), None, str(e))
            self._fl_cache = got
        return got[1], got[2]

    def set_flight_list(self, path: str | None):
        """The flight list's file: kept relative to the data folder when it's in it (so it moves with the drive)."""
        from . import flightlist
        if not path:
            self.data.pop("flight_list", None)
        else:
            p = Path(path).expanduser()
            if not p.is_absolute():
                p = self.path(str(path))        # in the data folder
            flightlist.read(p)                  # it must be readable
            try:
                self.data["flight_list"] = p.resolve().relative_to(self.root.resolve()).as_posix()
            except ValueError:
                self.data["flight_list"] = str(p)
        self.save()

    def flight_meta(self, fid: str) -> dict:
        """Setup › Flight: the flight's metadata (typed, or from its row of the flight list) and the list's rows to choose from."""
        from . import flightlist
        rec = self.record(fid)
        table, err = self.flight_list()
        row, how = None, ""
        if table:
            if rec.get("list_row") is None:
                row, how = flightlist.match(table, rec, self.rough_start(rec), self.flight(fid).local_h)
            elif rec["list_row"] >= 0:
                row, how = rec["list_row"], "chosen"
        F = (table or {}).get("fields", {})
        label = lambda r: " · ".join(str(r.get(F[k], "")) for k in ("date", "flight_no", "drone", "log_file") if k in F and r.get(F[k]))
        return {**flightlist.metadata(table, row, rec.get("meta") or {}), "row": row, "how": how, "chosen": rec.get("list_row"),
                "list": str(self.flight_list_path()) if self.flight_list_path() else None, "error": err,
                "rows": [{"i": i, "label": label(r) or f"Row {i + 2}"} for i, r in enumerate((table or {}).get("rows", []))]}

    def meta_values(self, fid: str) -> dict:
        """A flight's metadata as field: value, for exports."""
        try:
            return {x["key"]: x["value"] for x in self.flight_meta(fid)["fields"] if x["value"]}
        except Exception:
            return {}

    def update_flight(self, fid: str, changes: dict):
        rec = self.record(fid)
        clean = {}
        for k, v in changes.items():
            if k in ("log", "lidar", "vessel"):
                clean[k] = self._log_file(k, v)
                if k == "vessel" and (clean[k] or {}).get("path") != (rec.get("vessel") or {}).get("path"):
                    clean["vessel_offset_s"] = 0.0          # a correction for another file's clock
                if k == "log" and (clean[k] or {}).get("path") != (rec.get("log") or {}).get("path"):
                    clean.update(motion=None, log_nudge_s=0.0, match_note=None)      # worked out against the old log
                continue
            if k not in self.FIELDS:
                raise ProjectError(f"{k} can't be changed.")
            clean[k] = self.FIELDS[k](v)
        if "name" in clean:
            self._unique(clean["name"], fid)
        moved = any(k in clean and clean[k] != rec.get(k) for k in ("tz_h", "created_is_local"))
        rec.update(clean)
        if moved:
            self._reread_clocks(fid)
        self.save()

    def _reread_clocks(self, fid: str):
        """After the camera's time zone changes, each GPS clock filmed in a clip is read again from the reading typed
        (which was read in the old zone). One that no longer fits the camera's clock is taken away, with a note."""
        rec = self.record(fid)
        if not any(c.get("anchor") for c in rec["clips"]):
            return
        f, lost = self.flight(fid), []
        for c in rec["clips"]:
            a = c.get("anchor")
            if not a:
                continue
            start, _ = f.camera_start(c)
            try:
                utc, tz = timesync.read_clock(a["reading"], start + a["media_s"], f.local_h)
                c["anchor"] = {**a, "utc": utc, "tz_h": tz}
            except (TypeError, ValueError):
                c["anchor"] = None
                lost.append(c["name"])
        if lost:
            note = f"The GPS clock filmed in {', '.join(lost)} no longer fits the camera's clock in this time zone: read it again in Setup › Sync."
            rec["match_note"] = f"{rec['match_note']} {note}" if rec.get("match_note") else note

    def _log_file(self, kind: str, path) -> dict | None:
        """A log chosen in Setup: a file in the data folder that a log importer of that kind reads."""
        if not path:
            return None
        p = self.path(str(path))
        if not p.is_file():
            raise ProjectError(f"{path} isn't in the data folder.")
        who = importers.identify(p)
        if not who or who[0] != kind:
            raise ProjectError(f"{p.name} isn't a {KIND_NAMES[kind]} that can be read.")
        return {"path": PurePosixPath(str(path)).as_posix(), "importer": who[1]}

    def set_ignored(self, folders: list[str]):
        """Folders of the data folder whose videos aren't offered as flights, such as another drone's."""
        self.data["ignored"] = sorted({PurePosixPath(str(x)).as_posix() for x in folders if str(x).strip()})
        self.save()

    # ------------------------------------------------------------ a flight's clips
    def remove_clip(self, fid: str, cid: str):
        """Take a clip out of a flight (one that doesn't belong, such as a video from another day). Its files aren't touched."""
        rec = self.record(fid)
        c = next((c for c in rec["clips"] if c["id"] == cid), None)
        if not c:
            raise ProjectError("That clip isn't in this flight.")
        if len(rec["clips"]) == 1:
            raise ProjectError("That is the flight's only clip. Remove the flight instead.")
        text = json.dumps(self.store(fid).data)
        if cid in text or ((c.get("thermal") or {}).get("id") or "\0") in text:
            raise ProjectError(f"{c['name']} has annotations. Delete them first, or keep the clip.")
        rec["clips"] = [x for x in rec["clips"] if x["id"] != cid]
        self.save()

    def reload_flight(self, fid: str) -> dict:
        """Look in the flight's folders again: read changed videos again, and add videos that are in no flight, such as a clip taken out by mistake."""
        rec = self.record(fid)
        if not self.root.is_dir():
            raise ProjectError(f"The data folder {self.root} isn't there. Is the drive connected?")
        folders = sorted({str(PurePosixPath(c["path"]).parent) for c in rec["clips"]})
        cat = self.catalog()
        for d in folders:
            cat.refresh("" if d == "." else d)
        files = cat.files
        have = {c["path"] for f in self.data["flights"] for c in f["clips"]}
        changed, missing, added = [], [], []
        for c in rec["clips"]:
            e = files.get(c["path"])
            if not e:
                missing.append(c["name"])
            elif "problem" not in e and e["info"] != c["media"]:
                c["media"] = e["info"]
                changed.append(c["name"])
        have |= {c["thermal"]["path"] for f in self.data["flights"] for c in f["clips"] if c.get("thermal")}
        side = {(str(PurePosixPath(rel).parent), PurePosixPath(rel).stem.lower(), e["kind"]): rel for rel, e in files.items()
                if e.get("kind") in ("srt", "lrf") and "problem" not in e}
        new = []
        for rel, e in sorted(files.items()):
            pp = PurePosixPath(rel)
            if e.get("kind") != "video" or "problem" in e or rel in have or str(pp.parent) not in folders:
                continue
            key = (str(pp.parent), pp.stem.lower())
            new.append({"name": pp.stem, "path": rel, "srt": side.get((*key, "srt")), "proxy": side.get((*key, "lrf")), "media": e["info"]})
        for c in pair_views(new):
            mine = next((x for x in rec["clips"] if c.get("sensor") == "thermal" and _base(x["name"]) == _base(c["name"]) and not x.get("thermal")), None)
            if mine:          # a thermal video for a clip already in the flight
                mine["thermal"] = {"id": _id("c"), **{k: c[k] for k in ("name", "path", "srt", "media")}}
            else:
                rec["clips"].append(_new_clip(c))
            added.append(c["name"])
        if added:
            rec["clips"].sort(key=lambda c: (c["media"].get("created") or 0, c["name"]))
        self.save()
        return {"added": added, "changed": changed, "missing": missing}

    def rematch(self, fid: str, zone: float | None = None) -> dict | None:
        """The log and time zone the clips suggest now (after clips were added or taken out), or with the camera's clock
        in `zone` (chosen by hand). Nothing is changed. `others`: the next best choices, each in the same form."""
        rec = self.record(fid)
        cat = self.catalog()
        if self.root.is_dir():
            cat.refresh(None)
        files = cat.files
        clips = []
        for c in rec["clips"]:
            x = {"name": c["name"], "path": c["path"], "media": c["media"], "srt": c.get("srt")}
            e = files.get(c.get("srt") or "")
            if e and e.get("kind") == "srt" and "problem" not in e:
                x["_srt_start"], x["_track"] = e["info"]["clock_start"], e["info"]["track"]
            clips.append(x)
        logs = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "log" and "problem" not in e]
        lidars = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "lidar" and "problem" not in e]
        vessels = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "vessel" and "problem" not in e]
        s = self._suggest(str(PurePosixPath(rec["clips"][0]["path"]).parent) if rec["clips"] else ".", clips, logs, lidars, vessels, zone)
        return {k: s[k] for k in ("log", "lidar", "vessel", "tz_h", "created_is_local", "tz_from", "match_note", "others")}

    def remove_flight(self, fid: str):
        self.record(fid)
        self.data["flights"] = [f for f in self.data["flights"] if f["id"] != fid]
        self.save()

    # ------------------------------------------------------------ finding flights
    def catalog(self) -> Catalog:
        return Catalog(self.root, self.folder / "cache" / "files.json")

    def scan(self, sub: str = "", progress=None, stop=None) -> dict:
        """Look through the data folder and suggest flights: clips grouped by folder, each matched to a log by time."""
        root = self.root
        if not root.is_dir():
            raise ProjectError(f"The data folder {root} isn't there. Is the drive connected?")
        if sub:
            self.path(sub)                       # inside the data folder
            if not (root / sub).is_dir():
                raise ProjectError(f"There is no folder {sub} in the data folder.")
        files = self.catalog().refresh(sub, progress, stop)
        have = {c["path"] for f in self.data["flights"] for c in f["clips"]}
        have |= {c["thermal"]["path"] for f in self.data["flights"] for c in f["clips"] if c.get("thermal")}
        inside = (lambda rel: True) if not sub else (lambda rel: rel.startswith(sub.strip("/") + "/"))
        problems = [{"file": rel, "why": e["problem"]} for rel, e in sorted(files.items()) if "problem" in e and inside(rel)]
        logs = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "log" and "problem" not in e]
        lidars = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "lidar" and "problem" not in e]
        vessels = [{"path": rel, **e["info"]} for rel, e in sorted(files.items()) if e.get("kind") == "vessel" and "problem" not in e]
        side = {(str(PurePosixPath(rel).parent), PurePosixPath(rel).stem.lower(), e["kind"]): (rel, e) for rel, e in files.items()
                if e.get("kind") in ("srt", "lrf") and "problem" not in e}
        groups: dict[str, list] = {}
        for rel, e in sorted(files.items()):
            if e.get("kind") != "video" or "problem" in e or rel in have or not inside(rel):
                continue
            pp = PurePosixPath(rel)
            key = (str(pp.parent), pp.stem.lower())
            srt, lrf = side.get((*key, "srt")), side.get((*key, "lrf"))
            clip = {"name": pp.stem, "path": rel, "media": e["info"], "srt": srt[0] if srt else None, "proxy": lrf[0] if lrf else None}
            if srt:
                clip["_srt_start"], clip["_track"] = srt[1]["info"]["clock_start"], srt[1]["info"]["track"]
            groups.setdefault(str(pp.parent), []).append(clip)
        groups = {k: v for k, v in ((k, pair_views(v)) for k, v in groups.items()) if v}
        flights = []
        for folder, clips in groups.items():
            clips.sort(key=lambda c: (c.get("_srt_start") or c["media"].get("created") or 0, c["name"]))
            flights.append(self._suggest(folder, clips, logs, lidars, vessels=vessels))
        ignored = set(self.data.get("ignored", []))
        taken = {f["name"].casefold() for f in self.data["flights"]}
        for f in flights:
            f.pop("others", None)
            for c in f["clips"]:
                for k in [k for k in c if k.startswith("_")]:
                    del c[k]
            f["ignored"] = f["folder"] in ignored
            name, n = f["name"], 2
            while name.casefold() in taken:
                name, n = f"{f['name']} {n}", n + 1
            f["name"] = name
            taken.add(name.casefold())
        flights.sort(key=lambda f: (min((c["media"].get("created") or 0 for c in f["clips"]), default=0), f["folder"]))
        return {"flights": flights, "logs": [_brief(g) for g in logs], "lidars": [_brief(g) for g in lidars],
                "vessels": [_brief(g) for g in vessels], "problems": problems,
                "platforms": {k: v["name"] for k, v in PLATFORMS.items()}, "sub": sub}

    def _suggest(self, folder: str, clips: list, logs: list, lidars: list, vessels: list = (), zone: float | None = None) -> dict:
        parts = [p for p in PurePosixPath(folder).parts if p != "."]
        if any(p.upper() == "DCIM" for p in parts):          # a drone's card copied whole: named by the folders above DCIM
            parts = parts[:[p.upper() for p in parts].index("DCIM")]
        out = {"folder": folder, "name": " ".join(parts[-2:]) or self.root.name, "tz_h": 0.0, "created_is_local": False,
               "log": None, "lidar": None, "vessel": None, "platform": None, "match_note": None, "tz_from": None, "others": []}
        enc = " ".join(c["media"]["encoder"] for c in clips).lower().replace(" ", "")
        srt = any(c["srt"] for c in clips)
        for k, v in PLATFORMS.items():
            if any(e.lower().replace(" ", "") in enc for e in v["match"]["encoder"]):
                out["platform"] = k
                break
        else:
            out["platform"] = next((k for k, v in PLATFORMS.items() if v["match"]["srt"] == srt), next(iter(PLATFORMS)))
            out["platform_guessed"] = True
        got = match_log(clips, logs, zone)
        if got:
            out.update(self._choice(got, got["place"], lidars, vessels, clips, zone), match_note=got["note"])
            out["others"] = [self._choice(o, _place_zone(o["log"]), lidars, vessels, clips, zone) for o in got["others"]]
        else:
            out["match_note"] = "No flight log covers these clips' times. Without one there are no positions."
            if zone is not None:
                out.update(tz_h=zone, tz_from="hand")
            else:
                for c in clips:   # the SRT's local clock beside the file's UTC creation time still gives the camera's zone
                    if c.get("_srt_start") and c["media"].get("created"):
                        h = round((c["_srt_start"] - c["media"]["created"]) / 1800) / 2
                        if abs(c["_srt_start"] - c["media"]["created"] - h * 3600) < 120 and -12 <= h <= 14:
                            out.update(tz_h=h, tz_from="srt")
                            break
        odd = _stray(clips)
        if odd:
            out["match_note"] = " ".join(x for x in (odd, out["match_note"]) if x)
        c = clips[0] if clips else None          # when the flight starts on the camera's local clock, to show and sort by
        if c:
            made = c["media"].get("created")
            out["start_local"] = c.get("_srt_start") or (made if out["created_is_local"] else made + out["tz_h"] * 3600 if made else None)
        out["clips"] = list(clips)
        return out

    @staticmethod
    def _choice(got: dict, place: float | None, lidars: list, vessels: list, clips: list, zone: float | None) -> dict:
        """A log and camera zone from match_log, as a flight's settings: the lidar log and vessel track that cover that
        log most, the camera's zone, and where that zone came from (tz_from: hand, srt, utc, place or fit)."""
        g, src, z = got["log"], got["src"], got["zone"]
        out = {"log": {"path": g["path"], "importer": g["importer"]}, "lidar": None, "vessel": None,
               "created_is_local": src == "created" and z != 0}
        if zone is not None:
            out.update(tz_h=zone, tz_from="hand")
        elif src == "created" and z == 0:              # the clips' times are UTC: the zone is only for showing local time
            out.update(tz_h=place if place is not None else (g.get("local_offset_h") or 0.0), tz_from="utc")
        else:
            out.update(tz_h=z, tz_from="place" if z == place else "fit")
        if zone is None:
            for c in clips:       # the SRT's local clock beside the file's UTC creation time gives the camera's time zone
                if c.get("_srt_start") and c["media"].get("created") and not out["created_is_local"]:
                    h = round((c["_srt_start"] - c["media"]["created"]) / 1800) / 2
                    if abs(c["_srt_start"] - c["media"]["created"] - h * 3600) < 120 and -12 <= h <= 14:
                        out.update(tz_h=h, tz_from="srt")
                        break
        for key, files in (("lidar", lidars), ("vessel", vessels)):     # the file that covers most of the log (UTC already)
            x = max(files, key=lambda x: _shared(x["start"], x["end"], g["start"], g["end"]), default=None)
            if x and _shared(x["start"], x["end"], g["start"], g["end"]) > 30:
                out[key] = {"path": x["path"], "importer": x["importer"]}
        return out

    def files_for(self, fid: str) -> dict:
        """The logs, lidar logs and vessel tracks in the data folder, with how far each overlaps this flight's clips."""
        f = self.flight(fid)
        spans = [(v["utc0"], v["utc0"] + c["media"]["duration"]) for c in self.record(fid)["clips"]
                 if (v := f.sync["clips"].get(c["id"])) and v.get("utc0") is not None]
        cat = self.catalog()
        if self.root.is_dir():
            cat.refresh(None)                    # new or changed logs only; quick when nothing has
        out = {}
        for kind in ("log", "lidar", "vessel"):
            rows = []
            for rel, e in sorted(cat.of(kind).items()):
                i = e["info"]
                ov = sum(max(0.0, _shared(a, b, i["start"], i["end"])) for a, b in spans)
                near = min((abs(i["start"] - a) for a, _ in spans), default=1e12)
                rows.append({"path": rel, "importer": i["importer"], "start": i["start"], "end": i["end"], "overlap_s": round(ov, 1), "_near": near})
            rows.sort(key=lambda r: (-r["overlap_s"], r["_near"]))
            for r in rows:
                r.pop("_near")
            out[kind + "s"] = rows
        return out


# DJI's enterprise drones (the Mavic 3T and 3TA) name each camera's video of one recording alike, ending in a letter:
# V the wide camera, T thermal, S the split screen of both, W wide and Z zoom on others.
VIEW_NAME = re.compile(r"^(DJI_\d{14}_\d{4})_([A-Z])$", re.IGNORECASE)


def _base(name: str) -> str | None:
    m = VIEW_NAME.match(name)
    return m.group(1).upper() if m else None


def pair_views(clips: list) -> list:
    """Clips as found in one folder, with each thermal video (_T) joined to the wide one filmed with it (_V, or _W or _Z)
    as its `thermal`, and split-screen videos (_S) left out: they can't be placed on the water. A thermal video with no
    other filmed with it stays a clip of its own, with `sensor` thermal."""
    by = {}
    for c in clips:
        m = VIEW_NAME.match(c["name"])
        if m:
            by.setdefault(m.group(1).upper(), {})[m.group(2).upper()] = c
    out = []
    for c in clips:
        m = VIEW_NAME.match(c["name"])
        if not m:
            out.append(c)
            continue
        views, letter = by[m.group(1).upper()], m.group(2).upper()
        if letter == "S":
            continue
        if letter == "T":
            if not any(x in views for x in "VWZ"):
                out.append({**c, "sensor": "thermal"})
            continue
        main = next(views[x] for x in "VWZ" if x in views)
        if c is not main:
            continue          # only one wide video of a recording (a zoom video beside it isn't used yet)
        t = views.get("T")
        out.append({**c, "thermal": {k: t.get(k) for k in ("name", "path", "srt", "media")}} if t else c)
    return out


def _new_clip(c: dict) -> dict:
    """A clip as stored in a flight, with ids for it and its thermal video."""
    out = {"id": _id("c"), "name": c["name"], "path": c["path"], "srt": c.get("srt"), "proxy": c.get("proxy"), "media": c["media"], "anchor": None}
    if c.get("sensor") == "thermal":
        out["sensor"] = "thermal"
    if c.get("thermal"):
        out["thermal"] = {"id": _id("c"), **{k: c["thermal"].get(k) for k in ("name", "path", "srt", "media")}}
    return out


def _stray(clips: list) -> str | None:
    """A clip hours away from the rest of its folder, such as a video from another day copied into it."""
    # one clock for all: the files' creation times if every clip has one (an SRT's clock is local time), else the SRTs'
    key = "created" if all(c["media"].get("created") for c in clips) else "_srt_start"
    t = sorted(((c["media"].get("created") if key == "created" else c.get("_srt_start")), c["name"]) for c in clips)
    t = [x for x in t if x[0]]
    if len(t) < 2:
        return None
    mid = t[len(t) // 2][0]
    far = [(n, abs(x - mid) / 3600) for x, n in t if abs(x - mid) > 6 * 3600]
    if not far:
        return None
    n, hrs = max(far, key=lambda x: x[1])
    more = f" (and {len(far) - 1} more)" if len(far) > 1 else ""
    return f"{n}{more} is {hrs:.0f} hours from the other clips: check it belongs to this flight."


def _shared(a0, a1, b0, b1):
    return min(a1, b1) - max(a0, b0)


def _brief(g: dict) -> dict:
    return {k: g[k] for k in ("path", "importer", "start", "end", "local_offset_h") if k in g}


def _dist_m(lat1, lon1, lat2, lon2):
    k = math.pi / 180
    x = (lon2 - lon1) * k * math.cos((lat1 + lat2) * k / 2)
    return 6371000 * math.hypot(x, (lat2 - lat1) * k)


ZONES = [z / 2 for z in range(-24, 29)]


TZ_FROM = ("hand", "srt", "utc", "place", "fit", "picture")      # where a flight's camera zone came from (see _choice)


def match_log(clips: list, logs: list, zone: float | None = None) -> dict | None:
    """The flight log, and the time zone of the camera's clock, that best fit these clips.

    A clip's clock is its SRT's (local time) or its file's creation time (UTC, or local on some cameras).
    Each log and zone is scored, in order, by: whether the drone's GPS in the SRT agrees with the log;
    whether the zone is a likely one (local time where the log's drone took off, else the log's own zone,
    else a whole hour: zones such as UTC-3:30 are tried but rank lower); and how much of the clips the log
    covers. A shift of half an hour can slide clips into the wrong log, so a match that wins only on
    coverage is marked for checking. With `zone` (chosen by hand) only that zone is tried for the camera's
    clock (a creation time may still be UTC). `others`: the next best logs and zones, to try if the
    picture's movement doesn't follow the best one.
    """
    cands = []                                   # (camera time of media 0, duration, source, clip)
    for c in clips:
        if c["media"].get("created"):
            cands.append((c["media"]["created"], c["media"]["duration"], "created", c))
        if c.get("_srt_start"):
            cands.append((c["_srt_start"], c["media"]["duration"], "srt", c))
    if not cands or not logs:
        return None
    lo, hi = min(x[0] for x in cands) - 15 * 3600, max(x[0] for x in cands) + 15 * 3600
    scored = []
    for g in logs:
        if g["end"] < lo or g["start"] > hi:
            continue
        track = g.get("track") or []
        tt = np.array([p[0] for p in track]) if track else None
        for src in ("srt", "created"):
            mine = [x for x in cands if x[2] == src]
            if not mine:
                continue
            total = sum(x[1] for x in mine)
            for z in ZONES if zone is None else ([zone, 0.0] if src == "created" and zone != 0 else [zone]):
                sh = [_shared(s - z * 3600, s - z * 3600 + d, g["start"], g["end"]) for s, d, _, _ in mine]
                if max(sh) <= -600:                     # a clip may stop before the log starts, like one that only films the GPS clock
                    continue
                cover = sum(max(0.0, x) for x in sh) / total if total else 0
                gps = 0
                if src == "srt" and tt is not None and len(tt) > 1:
                    d = []
                    for s, _, _, c in mine:
                        for mt, la, lo_ in c.get("_track") or []:
                            u = s - z * 3600 + mt
                            if tt[0] <= u <= tt[-1]:
                                j = int(np.searchsorted(tt, u))
                                j = min(max(j, 0), len(tt) - 1)
                                d.append(_dist_m(la, lo_, track[j][1], track[j][2]))
                    if len(d) >= 3:
                        m = float(np.median(d))
                        gps = 1 if m < 300 else -1 if m > 1000 else 0
                whole = z == int(z)
                own = g.get("local_offset_h")
                place = _place_zone(g)
                if src == "created" and z == 0 or zone is not None:
                    zone_ok = 2                            # a creation time in UTC, as it should be; or the zone chosen
                elif place is not None:                    # local time where the drone took off: the camera's likeliest
                    zone_ok = 2 if z == place else 1 if whole else 0
                elif own is not None:                      # (a log with no position: the zone of the phone that wrote it)
                    zone_ok = 2 if z == own else 1 if whole else 0
                else:
                    zone_ok = 2 if whole else 0
                scored.append(((gps, zone_ok, round(min(cover, 1.0), 1), cover), g, src, z))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0]
    gps, zone_ok, _, cover = best[0]
    note = []
    if gps < 0:
        note.append("The drone's GPS in the SRT doesn't agree with this log.")
    own, place = best[1].get("local_offset_h"), _place_zone(best[1])
    if zone_ok < 2 and gps <= 0:
        z = best[3]
        why = (f"isn't local time where the drone flew ({zone_name(place)})" if place is not None else "isn't the log's own" if own is not None
               else "isn't a whole hour")
        note.append(f"The time zone ({zone_name(z)}) {why}.")
    if cover < 0.5:
        note.append(f"The log covers only {round(100 * cover)}% of the clips.")
    rival = next((x for x in scored[1:] if x[1]["path"] != best[1]["path"] and x[0][:2] == best[0][:2] and x[0][3] >= 0.5), None)
    if rival and gps <= 0:
        note.append(f"{PurePosixPath(rival[1]['path']).name} fits these times too.")
    others, seen = [], {(best[1]["path"], best[3])}
    for x in scored[1:]:
        if x[0][3] >= 0.3 and x[0][0] >= 0 and x[3] == int(x[3]) and (x[1]["path"], x[3]) not in seen and len(others) < 3:
            seen.add((x[1]["path"], x[3]))
            others.append({"log": x[1], "src": x[2], "zone": x[3]})
    return {"log": best[1], "src": best[2], "zone": best[3], "note": " ".join(note) or None, "place": place, "others": others}


def _place_zone(g: dict) -> float | None:
    """The UTC offset, in hours, where and when a log's drone took off (its first position), daylight saving included;
    None without a position. A camera's clock is most likely set to local time there, whatever zone the phone that
    wrote the log was in (AirData keeps the phone's)."""
    if "_place" not in g:
        g["_place"] = None
        if g.get("track"):
            from . import timezones
            t, la, lo = g["track"][0]
            try:
                g["_place"] = (timezones.local_at(float(la), float(lo), float(t)) or {}).get("offset_h")
            except (OSError, ValueError):
                pass
    return g["_place"]


def zone_name(z: float) -> str:
    h, m = divmod(round(abs(z) * 60), 60)
    return f"UTC{'+' if z >= 0 else '−'}{h}" + (f":{m:02d}" if m else "")


def _bad(what):
    raise ProjectError(f"That isn't a valid {what}.")


def _num(v, lo, hi) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ProjectError("Type a number.") from None
    if not lo <= v <= hi:
        raise ProjectError(f"The number must be from {lo} to {hi}.")
    return v


def _meta(v) -> dict:
    from .flightlist import FIELD_NAMES
    if not isinstance(v, dict):
        raise ProjectError("A flight's metadata is a set of fields.")
    return {k: str(x).strip()[:2000] for k, x in v.items() if k in FIELD_NAMES and str(x or "").strip()}


def _camera(v):
    if v is None:
        return None
    out = {}
    for k, lo, hi in (("focal_mm", 1, 1000), ("sensor_width_mm", 1, 100), ("used_width", 0.1, 1)):
        if v.get(k) not in (None, ""):
            out[k] = _num(v[k], lo, hi)
    if v.get("dist"):
        d = [_num(x, -10, 10) for x in v["dist"]]
        if len(d) > 5:
            raise ProjectError("Lens distortion takes up to five numbers: k1, k2, p1, p2, k3.")
        out["dist"] = d
    return out or None


def list_folder(path: str | None) -> dict:
    """Folders inside a folder, for the folder picker."""
    p = Path(path).expanduser() if path else Path.home()
    if not p.is_absolute() or not p.is_dir():
        raise ProjectError(f"{p} isn't a folder.")
    dirs = []
    try:
        for e in os.scandir(p):
            try:
                if e.is_dir() and not e.name.startswith((".", "$")):
                    dirs.append({"name": e.name, "path": str(p / e.name), "project": (p / e.name / "project.json").is_file()})
            except OSError:
                continue
    except OSError as e:
        raise ProjectError(f"{p} can't be opened: {e.strerror}. The system may be asking for permission.") from e
    places = [{"name": "Home", "path": str(Path.home())}]
    if os.name == "nt":
        places += [{"name": f"{c}:", "path": f"{c}:\\"} for c in "CDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.isdir(f"{c}:\\")]
    elif Path("/Volumes").is_dir():
        places += [{"name": v.name, "path": str(v)} for v in sorted(Path("/Volumes").iterdir()) if v.is_dir()]
    dirs.sort(key=lambda d: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", d["name"])])
    return {"path": str(p), "parent": None if p.parent == p else str(p.parent), "dirs": dirs, "places": places,
            "project": (p / "project.json").is_file()}


def make_folder(parent: str, name: str) -> str:
    """A new folder in a folder, for the folder picker; its path."""
    p = Path(str(parent or "")).expanduser()
    name = str(name or "").strip()
    if not p.is_absolute() or not p.is_dir():
        raise ProjectError(f"{p} isn't a folder.")
    if not name or name in (".", "..") or re.search(r'[/\\:*?"<>|]', name):
        raise ProjectError("A folder name can't be empty or have / \\ : * ? \" < > | in it.")
    q = p / name
    if q.exists():
        raise ProjectError(f"There's already a {name} in that folder.")
    try:
        q.mkdir()
    except OSError as e:
        raise ProjectError(f"{q} couldn't be made: {e.strerror}.") from e
    return str(q)


def remove_project(folder: str, open_folder: Path | None = None) -> str:
    """Take a saved project off this computer's list: one in the projects folder goes to the Trash (with its annotations
    and everything else in its folder, so it can be got back); one opened from another folder is only taken off the
    list, its folder left as it is. Returns what was done: "trash" or "forgotten"."""
    from .config import forget_recent, to_trash
    d = Path(folder)
    if open_folder is not None and d.exists() and d.resolve() == Path(open_folder).resolve():
        raise ProjectError("Close this project before deleting it.")
    mine = d.exists() and d.parent.resolve() == projects_dir().resolve()
    if mine:
        if not (d / "project.json").is_file():
            raise ProjectError(f"{d.name} isn't a project.")
        try:
            to_trash(d)
        except OSError as e:
            raise ProjectError(f"{d.name} couldn't be moved to the Trash: {e}") from e
    forget_recent(d)
    return "trash" if mine else "forgotten"


def list_projects() -> list[dict]:
    """The projects in the projects folder, with those opened from elsewhere on this computer: newest first."""
    from .config import recent
    seen, out = set(), []
    folders = [d for d in projects_dir().iterdir() if d.is_dir()] + [Path(x) for x in recent()]
    for d in folders:
        f = d / "project.json"
        key = str(d.resolve()) if d.exists() else str(d)
        if key in seen:
            continue
        seen.add(key)
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            out.append({"folder": str(d), "name": data.get("name") or d.name, "flights": len(data.get("flights", [])),
                        "changed": f.stat().st_mtime, "elsewhere": d.parent.resolve() != projects_dir().resolve()})
        except (OSError, ValueError):
            continue
    return sorted(out, key=lambda x: -x["changed"])
