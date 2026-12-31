"""Working as a team: a lead shares a project, analysts annotate the flights assigned to them on their own computers.

The team folder is a shared folder (OneDrive or SharePoint, synced to each computer, or a network drive):

    <team folder>/
        master/team.json            the team: its name, lead, analysts, and the oldest version of the program it works with
        master/project.json         the flights the lead has published (their setup) and the annotation definitions
        master/assignments.json     who annotates which flight, in which round, and what
        analysts/<name>/annotations/<flight>[.r<round>].json    each analyst's annotations, copied there now and then
        analysts/<name>/status.json                             their status, counts and when they were copied

Only the lead writes master/, and each analyst only their own folder, so two people never write the same file. Files
are written whole to a temporary name and then put in place, so a reader (or the folder's syncing) never sees half of one.

An analyst's own work stays in their project on their computer, as when working alone: what is in the team folder is a
copy, made at natural moments (opening another flight, marking a flight complete, closing the project, Sync now) and every
few minutes while there are changes. Working alone is unchanged: a project without "team" has none of this.

Where the team folder is on each computer is kept in that computer's settings (as the data folder is), never in a file.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import secrets
import socket
import threading
from pathlib import Path

from . import __version__
from .annotations import Store, merged, status_of
from .config import read_json, replace, save_settings, settings, write_json
from .project import Project, ProjectError, projects_dir

FORMAT = 1
TYPES = {"all": "Everything", "follows": "Follows", "body_condition": "Body condition", "calibration": "Calibration"}
SYNC_EVERY_S = 180                  # with changes, they're copied at least this often
KEY = re.compile(r"^([A-Za-z0-9_-]+?)(?:\.r(\d+))?$")


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def computer() -> str:
    return socket.gethostname().split(".")[0] or "this computer"


def version_tuple(v: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:3])


def safe_name(name: str) -> str:
    """An analyst's name, also the name of their folder: letters, digits, spaces, dots, dashes."""
    n = re.sub(r"\s+", " ", str(name or "")).strip()
    if not n or not re.fullmatch(r"[\w .-]{1,40}", n) or n.strip(".") != n:
        raise ProjectError("An analyst's name is up to 40 letters, digits, spaces, dots or dashes (it names their folder).")
    return n


def write_shared(path: Path, data) -> None:
    """A file in the team folder: written whole to a temporary name, then put in place (no .bak beside it there)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    replace(tmp, path)


def read_shared(path: Path, missing=None):
    """A file in the team folder, or `missing` when it isn't there or can't be read (being synced, say)."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return missing


# ------------------------------------------------------------ where the team folder is on this computer
def folders() -> dict:
    f = settings().get("team_folders")
    return f if isinstance(f, dict) else {}


def set_folder(team_id: str, folder: Path) -> None:
    save_settings({"team_folders": {**folders(), team_id: str(folder)}})


class Team:
    """A team folder."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        self.master = self.folder / "master"

    @classmethod
    def of(cls, p: Project) -> "Team":
        """The team folder of a shared project, on this computer."""
        t = p.team
        if not t:
            raise ProjectError("This project isn't shared with a team.")
        f = folders().get(t["id"])
        if not f:
            raise ProjectError("Where the team folder is on this computer isn't known. Choose it on Project › Team.")
        return cls(Path(f))

    @property
    def there(self) -> bool:
        return (self.master / "team.json").is_file()

    def info(self) -> dict:
        got = read_shared(self.master / "team.json")
        if not isinstance(got, dict) or got.get("format") != FORMAT:
            raise ProjectError(f"{self.folder} isn't a team folder, or it can't be read just now.")
        return got

    def published(self) -> dict | None:
        got = read_shared(self.master / "project.json")
        return got if isinstance(got, dict) else None

    def assignments(self) -> list[dict]:
        got = read_shared(self.master / "assignments.json", {})
        return got.get("assignments", []) if isinstance(got, dict) else []

    def analyst_dir(self, name: str) -> Path:
        return self.folder / "analysts" / name

    def analyst_status(self, name: str) -> dict:
        got = read_shared(self.analyst_dir(name) / "status.json", {})
        return got if isinstance(got, dict) else {}


# ------------------------------------------------------------ the lead
def share(p: Project, folder: Path, lead: str) -> Team:
    """Share a project with a team: the team folder is made in `folder` (or in a new folder there, if it holds other files)."""
    if p.team:
        raise ProjectError("This project is already shared with a team.")
    if not lead.strip():
        raise ProjectError("Enter your name as the annotator in Settings first: it names the team's lead.")
    folder = Path(folder)
    if not folder.is_dir():
        raise ProjectError(f"{folder} isn't a folder that's there.")
    if (folder / "master" / "team.json").exists():
        raise ProjectError("That folder is already a team folder.")
    if any(x for x in folder.iterdir() if not x.name.startswith(".")):
        base = re.sub(r"[^\w .()-]+", "_", p.data["name"]).strip(" .") or "Team"
        sub, n = folder / f"{base} team", 2
        while sub.exists():
            sub, n = folder / f"{base} team {n}", n + 1
        folder = sub
    t = Team(folder)
    tid = "t" + secrets.token_hex(6)
    (folder / "analysts").mkdir(parents=True, exist_ok=True)
    write_shared(t.master / "team.json", {"format": FORMAT, "id": tid, "name": p.data["name"], "lead": lead.strip(), "analysts": [],
                                          "min_version": __version__, "created": now()})
    write_shared(t.master / "assignments.json", {"format": FORMAT, "assignments": []})
    p.data["team"] = {"id": tid, "role": "lead", "name": p.data["name"]}
    p.save()
    set_folder(tid, folder)
    publish(p, t, [])
    return t


def _save_info(t: Team, info: dict) -> None:
    write_shared(t.master / "team.json", info)


def set_analysts(p: Project, t: Team, names: list[str]) -> dict:
    """The team's analysts (names, each also a folder). One with assignments can't be taken off."""
    info = t.info()
    names = list(dict.fromkeys(safe_name(n) for n in names))
    gone = {a["name"] for a in info["analysts"]} - set(names)
    busy = sorted({a["analyst"] for a in t.assignments() if a["analyst"] in gone})
    if busy:
        raise ProjectError(f"{', '.join(busy)} still {'has' if len(busy) == 1 else 'have'} assignments. Take those off first.")
    was = {a["name"]: a for a in info["analysts"]}
    info["analysts"] = [was.get(n) or {"name": n, "added": now()} for n in names]
    _save_info(t, info)
    for n in names:
        t.analyst_dir(n).mkdir(parents=True, exist_ok=True)
    return info


def publish(p: Project, t: Team, fids: list[str]) -> dict:
    """Publish flights to the team: their setup (as reviewed) and the annotation definitions. Flights published before are
    published again with their setup as it is now; only reviewed flights can be published."""
    from . import review
    recs = {f["id"]: f for f in p.data["flights"]}
    for fid in fids:
        r = recs.get(fid)
        if not r:
            raise ProjectError("That flight isn't in the project.")
        st = review.review_state(r)
        if not st or st["stale"]:
            raise ProjectError(f"{r['name']} hasn't been reviewed (Setup › Review) since its setup last changed.")
    stamp = now()
    for fid in fids:
        recs[fid]["published"] = {"at": stamp, "fingerprint": review.fingerprint(recs[fid])}
    p.save()
    out = [f for f in p.data["flights"] if f.get("published")]
    write_shared(t.master / "project.json", {"format": FORMAT, "team_id": p.team["id"], "name": p.data["name"], "app_version": __version__,
                                             "published_at": stamp, "template": p.data["template"], "flights": out})
    info = t.info()
    if version_tuple(__version__) > version_tuple(info.get("min_version", "0")):
        info["min_version"] = __version__              # analysts work with this version or newer, so files match
        _save_info(t, info)
    return {"published": len(out)}


def publish_state(rec: dict) -> dict | None:
    """Whether a flight is published, and whether its setup has changed since."""
    from . import review
    pub = rec.get("published")
    if not pub:
        return None
    return {"at": pub["at"], "stale": pub.get("fingerprint") != review.fingerprint(rec)}


def assign(p: Project, t: Team, fid: str, analyst: str, kind: str = "all", notes: str = "") -> list[dict]:
    """A flight assigned to an analyst: round 1, or the next round if they have it already."""
    rec = next((f for f in p.data["flights"] if f["id"] == fid), None)
    if not rec or not rec.get("published"):
        raise ProjectError("Publish the flight to the team before assigning it.")
    if analyst not in {a["name"] for a in t.info()["analysts"]}:
        raise ProjectError(f"{analyst} isn't one of the team's analysts.")
    if kind not in TYPES:
        raise ProjectError("That kind of assignment isn't known.")
    got = t.assignments()
    rnd = 1 + max((a["round"] for a in got if a["flight"] == fid and a["analyst"] == analyst), default=0)
    got.append({"id": "a" + secrets.token_hex(5), "flight": fid, "flight_name": rec["name"], "analyst": analyst, "round": rnd,
                "type": kind, "notes": str(notes or "")[:500], "assigned": now()})
    write_shared(t.master / "assignments.json", {"format": FORMAT, "assignments": got})
    return got


def change_assignment(t: Team, aid: str, changes: dict | None) -> list[dict]:
    """Change an assignment's kind or notes, or take it off (changes None). Annotations already copied are kept."""
    got = t.assignments()
    a = next((x for x in got if x["id"] == aid), None)
    if not a:
        raise ProjectError("That assignment isn't there any more.")
    if changes is None:
        got.remove(a)
    else:
        if "type" in changes:
            if changes["type"] not in TYPES:
                raise ProjectError("That kind of assignment isn't known.")
            a["type"] = changes["type"]
        if "notes" in changes:
            a["notes"] = str(changes["notes"] or "")[:500]
    write_shared(t.master / "assignments.json", {"format": FORMAT, "assignments": got})
    return got


def overview(p: Project, t: Team) -> dict:
    """The Team page of the lead: the team, its analysts with their last copy, and every assignment with its status."""
    info = t.info()
    analysts = []
    status = {}
    for a in info["analysts"]:
        s = t.analyst_status(a["name"])
        status[a["name"]] = s.get("flights", {})
        analysts.append({**a, "synced_at": s.get("synced_at"), "computer": s.get("computer"), "app_version": s.get("app_version")})
    rows = []
    for a in t.assignments():
        key = p.ann_key(a["flight"], a["round"])
        s = status.get(a["analyst"], {}).get(key) or {}
        rows.append({**a, "key": key, "status": s.get("status") or {"state": "not_started", "name": "Not started"},
                     "counts": s.get("counts"), "synced_at": s.get("saved_at")})
    tot = {}
    for r in rows:
        tot[r["status"]["state"]] = tot.get(r["status"]["state"], 0) + 1
    return {"folder": str(t.folder), "info": info, "analysts": analysts, "assignments": rows, "totals": tot, "types": TYPES,
            "flights": [{"id": f["id"], "name": f["name"], "published": publish_state(f)} for f in p.data["flights"]]}


def team_parts(p: Project, t: Team) -> list[tuple[dict, Path]]:
    """Each assignment's annotations as copied to the team folder: (assignment, file), the ones that are there."""
    out = []
    for a in t.assignments():
        f = t.analyst_dir(a["analyst"]) / "annotations" / f"{p.ann_key(a['flight'], a['round'])}.json"
        if f.is_file():
            out.append((a, f))
    return out


def read_copy(fid: str, path: Path) -> Store:
    """An analyst's copied annotations, for reading only."""
    s = Store(path.parent, fid, path=path)
    s.path = None
    return s


# ------------------------------------------------------------ analysts
def peek(folder: Path) -> dict:
    """What joining a team folder would mean: its name, analysts and how many flights are published."""
    t = Team(folder)
    info = t.info()
    pub = t.published() or {}
    return {"name": info["name"], "lead": info["lead"], "analysts": [a["name"] for a in info["analysts"]],
            "flights": len(pub.get("flights", [])), "min_version": info.get("min_version"),
            "too_old": version_tuple(__version__) < version_tuple(info.get("min_version", "0"))}


def join(folder: Path, name: str, data_root: Path) -> Project:
    """Join a team as one of its analysts: a project of your own on this computer, from what the lead has published."""
    t = Team(folder)
    info = t.info()
    if name not in {a["name"] for a in info["analysts"]}:
        raise ProjectError(f"{name} isn't one of the team's analysts. Ask {info['lead']} to add you.")
    pub = t.published()
    if not pub:
        raise ProjectError("The lead hasn't published anything to the team yet.")
    if not data_root.is_dir():
        raise ProjectError(f"The data folder {data_root} isn't there.")
    title = f"{info['name']} ({name})"
    for x in _local_projects():
        if (x.get("team") or {}).get("id") == info["id"] and x["team"].get("analyst") == name:
            raise ProjectError(f"This computer already has {x['name']}, for {name} in this team. Open it in Project › Saved.")
    safe = re.sub(r"[^\w .()-]+", "_", title).strip(" .")
    folder_p, n = projects_dir() / safe, 2
    while folder_p.exists():
        folder_p, n = projects_dir() / f"{safe} {n}", n + 1
    p = Project.create(folder_p, title, data_root)
    p.data["team"] = {"id": info["id"], "role": "analyst", "name": info["name"], "analyst": name}
    set_folder(info["id"], t.folder)
    take_published(p, pub)
    pull(p, t)                          # what they've done on another computer
    return p


def _local_projects() -> list[dict]:
    out = []
    for f in projects_dir().glob("*/project.json"):
        d = read_json(f, None, None)
        if isinstance(d, dict):
            out.append(d)
    return out


def take_published(p: Project, pub: dict) -> bool:
    """An analyst's project as the lead published it: the flights' setup and the definitions. True if it changed."""
    new = {"flights": pub.get("flights", []), "template": pub.get("template")}
    if all(json.dumps(p.data.get(k), sort_keys=True) == json.dumps(v, sort_keys=True) for k, v in new.items() if v is not None):
        return False
    p.data["flights"] = new["flights"]
    if new["template"]:
        p.data["template"] = merged(new["template"])
    p._flights.clear()
    p.save()
    return True


def refresh(p: Project) -> dict:
    """On opening an analyst's project: the lead's latest flights and definitions, and anything copied from another
    computer. Without the team folder (offline), the last copy is used."""
    try:
        t = Team.of(p)
        pub = t.published()
        info = t.info()
    except ProjectError as e:
        return {"offline": str(e)}
    changed = take_published(p, pub) if pub else False
    pulled = pull(p, t)
    return {"changed": changed, "pulled": pulled, "min_version": info.get("min_version")}


def my_assignments(p: Project) -> list[dict]:
    """The analyst's assignments, with their status here."""
    t = Team.of(p)
    me = p.team["analyst"]
    names = {f["id"]: f["name"] for f in p.data["flights"]}
    out = []
    for a in t.assignments():
        if a["analyst"] != me:
            continue
        key = p.ann_key(a["flight"], a["round"])
        out.append({**a, "key": key, "flight_name": names.get(a["flight"], a.get("flight_name")), "published": a["flight"] in names,
                    "status": {k: v for k, v in p.status_of(key).items() if k != "history"}})
    return out


# ------------------------------------------------------------ copying an analyst's work to the team folder
class Sync:
    """Copies an analyst's annotations to their folder in the team folder: only what changed, from a snapshot of each
    file as it is (never one half saved). What was copied, and when, is kept in the project (team-sync.json)."""

    def __init__(self, p: Project):
        self.p = p
        self.file = p.folder / "team-sync.json"
        self.lock = threading.Lock()
        got = read_json(self.file, {}, None)
        self.state = got if isinstance(got, dict) else {}
        self.state.setdefault("files", {})
        self.state.setdefault("conflicts", {})

    def save(self):
        write_json(self.file, self.state, keep=False)

    def keys(self) -> list[str]:
        out = []
        for f in (self.p.folder / "annotations").glob("*.json"):
            if KEY.match(f.stem):
                out.append(f.stem)
        return sorted(out)

    def dirty(self) -> list[str]:
        out = []
        for k in self.keys():
            try:
                m = (self.p.folder / "annotations" / f"{k}.json").stat().st_mtime_ns
            except OSError:
                continue
            if self.state["files"].get(k, {}).get("mtime_ns") != m:
                out.append(k)
        return out

    def summary(self) -> dict:
        return {"last_sync": self.state.get("last_sync"), "last_error": self.state.get("last_error"), "dirty": len(self.dirty()),
                "conflicts": [{"key": k, **v} for k, v in self.state["conflicts"].items()]}

    def run(self, force: list[str] | None = None) -> dict:
        """Copy every changed file (and `force`d ones, over another computer's copy). A problem (offline, say) is kept and
        tried again next time; nothing here is lost."""
        with self.lock:
            try:
                t = Team.of(self.p)
                if not t.there:
                    raise ProjectError(f"The team folder ({t.folder}) can't be reached. Is it synced, or the drive connected?")
                me, here = self.p.team["analyst"], computer()
                dest = t.analyst_dir(me) / "annotations"
                for k in sorted(set(self.dirty()) | set(force or [])):
                    remote = dest / f"{k}.json"
                    known = self.state["files"].get(k, {})
                    other = (read_shared(remote, {}) or {}).get("sync") or {}
                    if (k not in (force or []) and other and other.get("computer") != here
                            and other.get("at", "") > known.get("synced_at", "")):
                        # copied from another computer since this one last did: both are kept until the analyst chooses
                        self.state["conflicts"][k] = {"computer": other.get("computer"), "at": other.get("at")}
                        continue
                    local = self.p.folder / "annotations" / f"{k}.json"
                    m = local.stat().st_mtime_ns
                    s = self.p._stores.get(k)
                    data = s.frozen().data if s else read_json(local, None, None)
                    if not isinstance(data, dict):
                        continue
                    at = now()
                    write_shared(remote, {**data, "sync": {"computer": here, "at": at, "analyst": me, "app_version": __version__}})
                    self.state["files"][k] = {"mtime_ns": m, "synced_at": at}
                    self.state["conflicts"].pop(k, None)
                self._status(t, me, here)
                self.state.update(last_sync=now(), last_error=None)
            except (ProjectError, OSError) as e:
                self.state["last_error"] = str(e)
            self.save()
            return self.summary()

    def _status(self, t: Team, me: str, here: str):
        flights = {}
        was = t.analyst_status(me).get("flights", {})
        for k in self.keys():
            m = KEY.match(k)
            st = status_of(read_json(self.p.folder / "annotations" / f"{k}.json", {}, None) or {})
            flights[k] = {"flight": m.group(1), "round": int(m.group(2) or 1), "status": {x: st[x] for x in ("state", "name", "by", "at")},
                          "counts": st["counts"], "saved_at": self.state["files"].get(k, {}).get("synced_at") or (was.get(k) or {}).get("saved_at")}
        write_shared(t.analyst_dir(me) / "status.json", {"format": FORMAT, "analyst": me, "computer": here, "app_version": __version__,
                                                         "synced_at": now(), "flights": flights})

    def use_other(self, key: str) -> None:
        """Take the other computer's copy in place of this one's (this one's is kept aside, as .replaced-<time>)."""
        with self.lock:
            t = Team.of(self.p)
            remote = t.analyst_dir(self.p.team["analyst"]) / "annotations" / f"{key}.json"
            data = read_shared(remote)
            if not isinstance(data, dict):
                raise ProjectError("The other computer's copy can't be read just now.")
            local = self.p.folder / "annotations" / f"{key}.json"
            if local.exists():
                local.replace(local.with_name(f"{key}.replaced-{dt.datetime.now():%Y%m%d-%H%M%S}.json"))
            _take(self.p, key, data, self.state)
            self.state["conflicts"].pop(key, None)
            self.save()


def _take(p: Project, key: str, data: dict, state: dict) -> None:
    sync = data.pop("sync", {}) or {}
    local = p.folder / "annotations" / f"{key}.json"
    local.parent.mkdir(parents=True, exist_ok=True)
    write_json(local, data)
    p._stores.pop(key, None)
    state["files"][key] = {"mtime_ns": local.stat().st_mtime_ns, "synced_at": sync.get("at", now())}


def pull(p: Project, t: Team) -> int:
    """Copies made from another computer that this one doesn't have, or that are newer than this one's and this one hasn't
    changed since: taken here. (Changed on both: left for the analyst to choose, when copying.)"""
    s = Sync(p)
    me, here, n = p.team["analyst"], computer(), 0
    src = t.analyst_dir(me) / "annotations"
    if not src.is_dir():
        return 0
    dirty = set(s.dirty())
    for f in src.glob("*.json"):
        if not KEY.match(f.stem) or f.name.startswith("."):
            continue
        data = read_shared(f)
        if not isinstance(data, dict):
            continue
        sync = data.get("sync") or {}
        local = p.folder / "annotations" / f.name
        known = s.state["files"].get(f.stem, {})
        if not local.exists() or (sync.get("computer") != here and sync.get("at", "") > known.get("synced_at", "") and f.stem not in dirty):
            _take(p, f.stem, data, s.state)
            n += 1
    s.save()
    return n
