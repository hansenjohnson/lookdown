"""The local web server. It answers only this computer."""
from __future__ import annotations

import asyncio
import contextvars
import csv
import io
import json
import logging
import re
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from aiohttp import web

from . import __version__, annotations, assist, branding, clips, config, diag, markup, measure, media, metrics, motion, native, projectmetrics, review, team, timesync, vessel
from .annotations import AnnotationError
from .export import PARTS as EXPORT_PARTS
from .flight import PLATFORMS, local_h_of, parsed, thermal_view
from .importers import ImportProblem
from .project import Project, ProjectError, list_folder, list_projects, make_folder, remove_project, zone_name

log = logging.getLogger("app.server")
WEB = Path(__file__).parent / "web"
# changes to a flight's annotations: refused while the flight is marked complete or nothing to annotate
EDITS = re.compile(r"^/api/flight/[^/]+/(animals|follows|behaviors|measurements)(/|$)")
# markup can be added to a flight marked complete (it changes no result), but not to an analyst's copy or with too old a version
MARKUPS = re.compile(r"^/api/flight/[^/]+/markups(/|$)")
# what only the lead changes in a team: the flights and their setup, and the annotation definitions (an analyst's are the
# lead's, as published)
SETUP = re.compile(r"^/api/(scan|flights|project/(template|ignored|flight-list|motion)|flight/[^/]+(/(clips/[^/]+|reload|motion|review|horizon(/\d+)?|thermal-align(/\d+|/copy)?))?|clip/[^/]+/anchor)$")
LOCAL = {"127.0.0.1", "localhost", "::1"}


def _plain(x):
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(type(x).__name__)


def reply(data, status=200):
    return web.json_response(data, status=status, dumps=lambda d: json.dumps(d, default=_plain, allow_nan=False))


WANT: contextvars.ContextVar = contextvars.ContextVar("want", default=None)


@web.middleware
async def guard(req, handler):
    """Only pages served from here may use this server, so another website can't reach your files through it."""
    host = urlsplit("//" + req.headers.get("Host", "")).hostname
    origin = req.headers.get("Origin")
    if host not in LOCAL or (origin and urlsplit(origin).hostname not in LOCAL):
        raise web.HTTPForbidden(text="Only this computer may use this server.")
    if req.method not in ("GET", "HEAD") and req.headers.get("X-App") != "1":
        raise web.HTTPForbidden(text="Missing header.")
    WANT.set(req.headers.get("X-Flight") or None)
    t0 = time.monotonic()
    try:
        r = await handler(req)
    except (ProjectError, AnnotationError, media.MediaProblem, ImportProblem, OSError) as e:
        log.info("%s %s: refused: %s", req.method, req.path, e)
        return reply({"error": str(e)}, 400)
    except (ValueError, KeyError, TypeError) as e:
        log.exception("%s %s", req.method, req.path)
        return reply({"error": f"Something in that request wasn't right: {e}"}, 400)
    except web.HTTPException:
        raise
    except Exception:
        log.exception("%s %s failed", req.method, req.path)
        raise
    # what was done (not every frame and look-up): enough to follow the steps that led to a problem
    if req.method not in ("GET", "HEAD") and req.path.startswith("/api") and req.path != "/api/log":
        log.info("%s %s %s (%.0f ms)", req.method, req.path, r.status, 1000 * (time.monotonic() - t0))
    if req.path.startswith("/api") or req.path.startswith("/static/js") or req.path == "/":
        r.headers.setdefault("Cache-Control", "no-store")
    return r


def open_folder(path: str) -> None:
    """Show a folder in the computer's file browser."""
    import os
    import subprocess
    import sys
    if sys.platform == "darwin":
        subprocess.Popen(["open", path])
    elif sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 - a folder of our own, checked above
    else:
        subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def save_file(path, suffix: str) -> Path:
    """A file chosen in a Save dialog: its folder must be there and writable; it gets `suffix` if it has none."""
    p = Path(str(path)).expanduser()
    save_folder(p.parent)
    return p if p.suffix else p.with_suffix(suffix)


def save_folder(path) -> Path:
    """A folder chosen to save into: it must be there and writable."""
    import os
    p = Path(str(path or "")).expanduser()
    if not str(path or "").strip() or not p.is_absolute():
        raise ProjectError("Choose a folder to save into.")
    if not p.is_dir():
        raise ProjectError(f"{p} isn't a folder that's there.")
    if not os.access(p, os.W_OK):
        raise ProjectError(f"{p} can't be written to.")
    return p


PIECE = 8 << 20        # the most of a video sent for one request


async def send_pieces(req, path: Path, content_type: str, run) -> web.StreamResponse:
    """A file for a <video>: each range the browser asks for answered with at most PIECE bytes (it asks again for the
    rest, as it does while playing anyway), read here rather than sent by the operating system. Windows can't send
    more than 2 GB at once, and Python asks it to send up to 4 GB, so a browser starting a clip over 2 GB (asking for
    all of it from the start) got nothing, and the clip wouldn't play. Without a range, the whole file, in pieces."""
    size = path.stat().st_size
    head = {"Accept-Ranges": "bytes", "Content-Type": content_type, "Cache-Control": "no-cache"}
    try:
        rng = req.http_range if req.headers.get("Range") else None
    except ValueError:
        rng = None
    if rng is None:
        r = web.StreamResponse(status=200, headers={**head, "Content-Length": str(size)})
        await r.prepare(req)
        with open(path, "rb") as fh:
            while True:
                data = await run(fh.read, 1 << 20)
                if not data:
                    break
                await r.write(data)
        await r.write_eof()
        return r
    start, stop = rng.start, rng.stop
    if start is None:                          # the last n bytes (bytes=-n)
        start, stop = max(0, size + (stop or 0)) if stop and stop < 0 else 0, size
    elif start < 0:
        start, stop = max(0, size + start), size
    stop = size if stop is None else min(stop, size)
    if start >= size or stop <= start:
        return web.Response(status=416, headers={"Content-Range": f"bytes */{size}"})
    stop = min(stop, start + PIECE)

    def read():
        with open(path, "rb") as fh:
            fh.seek(start)
            return fh.read(stop - start)
    data = await run(read)
    return web.Response(status=206, body=data, headers={**head, "Content-Range": f"bytes {start}-{start + len(data) - 1}/{size}"})


class App:
    def __init__(self):
        self.project: Project | None = None
        self.frames = media.FramePool()
        self.work = ThreadPoolExecutor(4)
        self.encoder = ThreadPoolExecutor(1)
        self.analysis = ThreadPoolExecutor(1)
        self.exporter = ThreadPoolExecutor(1)          # clips, one at a time
        self.jobs: dict[str, dict] = {}
        self.stop = threading.Event()
        self.sync: team.Sync | None = None       # an analyst's copying to the team folder
        self.team_note: dict | None = None
        self.seen_flight = None
        self.viewing: dict[str, dict] = {}       # the lead looking at an analyst's copied annotations, by flight

    async def run(self, f, *a):
        return await asyncio.get_running_loop().run_in_executor(self.work, f, *a)

    def need(self) -> Project:
        if not self.project:
            raise ProjectError("No project is open.")
        return self.project

    # ------------------------------------------------------------ state
    def state(self, want: str | None = None) -> dict:
        """Everything the page shows. Flights are worked out in full only when wanted (the one open) or already worked out."""
        out = {"app": {"name": branding.NAME, "slug": branding.SLUG, "tagline": branding.TAGLINE, "version": __version__}, "project": None,
               "notices": list(config.NOTICES), "export_parts": [{"id": i, "name": n, "files": w} for i, n, w in EXPORT_PARTS],
               "platforms": {k: {x: v.get(x) for x in ("name", "camera", "camera_note", "thermal", "thermal_note", "heading_ref", "heading_note")} for k, v in PLATFORMS.items()},
               "default_template": annotations.DEFAULT_TEMPLATE,
               "kinds": {"parts": annotations.PARTS, "landmarks": annotations.LANDMARKS, "grades": annotations.GRADES,
                         "animal_measures": annotations.ANIMAL_MEASURES, "orientations": annotations.ORIENTATIONS,
                         "grade_groups": annotations.GRADE_GROUPS, "midline_through": annotations.MIDLINE_THROUGH,
                         "midline_default": annotations.MIDLINE_DEFAULT,
                         "vessel_measures": {k: [{x: m[x] for x in ("id", "name", "unit")} for m in L]
                                             for k, L in (("drone", vessel.DRONE_MEASURES), ("whale", vessel.WHALE_MEASURES))}},
               "settings": config.settings(), "projects": list_projects(), "projects_dir": str(config.projects_dir())}
        p = self.project
        if p:
            fl = []
            for f in p.data["flights"]:
                s = p.flight(f["id"]).summary() if f["id"] == want or p.worked_out(f["id"]) else None
                clips = [{**c, "missing": not p.path(c["path"]).is_file(), "play": self.play_state(p, c),
                          **({"thermal": {**c["thermal"], "missing": not p.path(c["thermal"]["path"]).is_file(),
                                          "play": self.play_state(p, thermal_view(c))}} if c.get("thermal") else {})} for c in f["clips"]]
                job = self.jobs.get("motion:" + f["id"])
                fl.append({**f, "clips": clips, "resolved": s, "reviewed": review.review_state(f), "published": team.publish_state(f), "round": p.rounds.get(f["id"], 1), "local_h": local_h_of(f), "status": {k: v for k, v in self.flight_status_of(p, f["id"]).items() if k != "history"},
                           "viewing": ({k: self.viewing[f["id"]][k] for k in ("assignment", "analyst", "round", "synced_at")} if f["id"] in self.viewing else None), "start_utc": p.rough_start(f), "motion_job": job and {k: job[k] for k in ("progress", "error", "clip", "queued") if k in job}})
            pj = self.jobs.get("prepare")
            out["prepare"] = pj and {k: v for k, v in pj.items() if k != "stop"}
            out["project"] = {"id": p.data["id"], "name": p.data["name"], "template": p.data["template"], "folder": str(p.folder),
                              "data_root": str(p.root) if p.has_root else None, "root_missing": not p.root.is_dir(), "flights": fl, "ignored": p.data.get("ignored", []),
                              "team": self.team_state(p)}
        return out

    def play_source(self, p: Project, c: dict) -> Path | None:
        """What the browser plays: the drone's own small copy, the original if it's small, a playback copy kept with the
        raw data (made for every project that uses the drive), or this computer's own copy."""
        if c.get("proxy") and p.path(c["proxy"]).is_file():
            return p.path(c["proxy"])
        src = p.path(c["path"])
        if not src.is_file():
            return None
        if not media.needs_copy(c["media"]):
            return src
        shared = media.shared_copy(p.root, c["path"], src)
        if shared:
            return shared
        made = media.proxy_path(src)
        return made if made.is_file() else None

    # ------------------------------------------------------------ playback copies kept with the raw data
    def prepare_todo(self, p: Project, fids=None) -> list[tuple[dict, dict]]:
        """The videos of these flights (all, by default) that need a playback copy and have none kept with the raw data."""
        out = []
        for f in p.data["flights"]:
            if fids and f["id"] not in fids:
                continue
            for c in f["clips"]:
                for v in ([c, thermal_view(c)] if c.get("thermal") else [c]):
                    src = p.path(v["path"])
                    if (v.get("proxy") and p.path(v["proxy"]).is_file()) or not src.is_file() or not media.needs_copy(v["media"]):
                        continue
                    if not media.shared_copy(p.root, v["path"], src):
                        out.append((f, v))
        return out

    async def prepare(self, req):
        """Make playback copies of the project's videos (or some flights'), kept with the raw data in the data folder, one
        after another in the background. Ones already there are skipped; it can be stopped and started again."""
        p = self.need()
        b = await req.json()
        if "prepare" in self.jobs and not self.jobs["prepare"].get("done"):
            return await self.changed()
        todo = await self.run(self.prepare_todo, p, b.get("flights"))
        if not todo:
            raise ProjectError("Every video that needs a playback copy has one kept with the raw data.")
        if not os.access(p.root, os.W_OK):
            raise ProjectError(f"The data folder ({p.root}) can't be written to, so playback copies can't be kept there.")
        stop = threading.Event()
        job = self.jobs["prepare"] = {"done": False, "total": len(todo), "made": 0, "progress": 0.0, "current": "", "errors": [], "stop": stop}

        def work():
            for i, (f, v) in enumerate(todo):
                if stop.is_set() or self.stop.is_set():
                    break
                job["current"] = f"{f['name']} · {v['name']}"
                try:
                    media.make_shared(p.root, v["path"], lambda x: job.update(progress=(i + x) / len(todo)), stop)
                    job["made"] += 1
                except InterruptedError:
                    break
                except Exception as e:
                    log.exception("shared playback copy of %s", v["path"])
                    job["errors"].append(f"{v['name']}: {e}")
            job.update(done=True, current="", progress=1.0, stopped=stop.is_set())
        self.encoder.submit(work)
        return await self.changed()

    async def prepare_count(self, req):
        """How many of the project's videos still need a playback copy kept with the raw data."""
        p = self.need()
        todo = await self.run(self.prepare_todo, p, None)
        return reply({"todo": len(todo), "names": [f"{f['name']} · {v['name']}" for f, v in todo], "folder": str(p.root / media.SHARED_DIR),
                      "there": (p.root / media.SHARED_DIR).is_dir(), "writable": p.root.is_dir() and os.access(p.root, os.W_OK)})

    async def prepare_stop(self, req):
        j = self.jobs.get("prepare")
        if j:
            j["stop"].set()
        return await self.changed()

    def play_state(self, p, c) -> dict:
        src = self.play_source(p, c)
        if src:
            # which file plays, so the page loads it afresh when that changes (a copy made, or made again) rather than
            # going on reading a file that was replaced under it
            try:
                tag = f"{src.name}-{src.stat().st_size}-{src.stat().st_mtime_ns}"
            except OSError:
                tag = src.name
            return {"ready": True, "src": tag}
        j = self.jobs.get(c["id"])
        return {"ready": False, "progress": j["progress"] if j else None, "error": j.get("error") if j else None}

    async def get_state(self, req):
        return await self.changed()

    async def changed(self):
        # the flight open in the page that asked (an executor thread doesn't see the request's context, so it's read here)
        return reply(await self.run(self.state, WANT.get()))

    # ------------------------------------------------------------ projects
    async def fs(self, req):
        return reply(await self.run(list_folder, req.query.get("path")))

    async def mkdir(self, req):
        b = await req.json()
        return reply({"path": await self.run(make_folder, b.get("parent"), b.get("name"))})

    def _open(self, p: Project):
        if self.project and self.project.analyst and self.sync:
            self.sync.run()                 # closing (or opening another): the last changes go to the team folder
        self.sync = team.Sync(p) if p and p.analyst else None
        self.team_note = team.refresh(p) if p and p.analyst else None
        self.seen_flight = None
        self.viewing = {}
        self.stop.set()
        self.stop = threading.Event()
        self.jobs.clear()
        self.frames.clear()
        self.project = p

    async def new(self, req):
        """A new project, kept in the projects folder: a name and the data folder are all it needs."""
        if self.project:
            raise ProjectError("Close the project open first (Project › Current › Close project), then create the new one.")
        b = await req.json()
        root = Path(str(b.get("data_root") or "")).expanduser()
        if not str(b.get("data_root") or "").strip() or not root.is_absolute():
            raise ProjectError("Choose the data folder: where the videos and logs are.")
        await self.run(self._open, await self.run(Project.new, b.get("name", ""), root))
        # offered again next time on this computer
        await self.run(config.save_settings, {"last_data_root": str(root), "last_project": str(self.project.folder)})
        return await self.changed()

    async def open(self, req):
        p = await self.run(Project.load, Path((await req.json())["folder"]).expanduser())
        await self.run(self._open, p)
        await self.run(config.save_settings, {"last_project": str(p.folder)})
        return await self.changed()

    async def close(self, req):
        await self.run(self._open, None)
        await self.run(config.save_settings, {"last_project": None})
        return await self.changed()

    async def rename(self, req):
        await self.run(self.need().rename, (await req.json()).get("name", ""))
        return await self.changed()

    async def remove_project(self, req):
        """Project › Saved › Delete: a project in the projects folder goes to the Trash; one from elsewhere leaves the list."""
        b = await req.json()
        how = await self.run(remove_project, str(b.get("folder") or ""), self.project.folder if self.project else None)
        return reply({"done": how, "state": await self.run(self.state, WANT.get())})

    async def relocate(self, req):
        root = Path((await req.json())["data_root"]).expanduser()
        if not root.is_dir():
            raise ProjectError(f"{root} isn't a folder.")
        await self.run(self.need().set_root, root)
        return await self.changed()

    async def scan(self, req):
        """Look through the data folder. A second request (GET scan) meanwhile says how far it has got."""
        b = await req.json() if req.can_read_body else {}
        job = self.jobs["scan"] = {"done": 0, "total": None}
        try:
            return reply(await self.run(self.need().scan, str(b.get("sub") or ""), lambda d, n: job.update(done=d, total=n), self.stop))
        finally:
            self.jobs.pop("scan", None)

    async def scan_progress(self, req):
        return reply(self.jobs.get("scan") or {"done": None, "total": None})

    async def remove_clip(self, req):
        await self.run(self.need().remove_clip, req.match_info["id"], req.match_info["cid"])
        return await self.changed()

    async def reload_flight(self, req):
        got = await self.run(self.need().reload_flight, req.match_info["id"])
        st = json.loads((await self.changed()).text)
        return reply({**st, "reloaded": got})

    async def rematch(self, req):
        """The log and time zone the clips suggest now; with ?zone=, with the camera's clock in that zone (chosen by hand)."""
        z = req.query.get("zone")
        try:
            zone = None if z in (None, "") else float(z)
        except ValueError:
            raise ProjectError("That isn't a time zone.")
        if zone is not None and not -14 <= zone <= 14:
            raise ProjectError("That isn't a time zone.")
        return reply(await self.run(self.need().rematch, req.match_info["id"], zone))

    async def files(self, req):
        return reply(await self.run(self.need().files_for, req.match_info["id"]))

    async def ignored(self, req):
        await self.run(self.need().set_ignored, (await req.json()).get("folders", []))
        return await self.changed()

    # ------------------------------------------------------------ flights
    async def add(self, req):
        await self.run(self.need().add_flights, (await req.json())["flights"])
        return await self.changed()

    async def patch(self, req):
        await self.run(self.need().update_flight, req.match_info["id"], await req.json())
        return await self.changed()

    async def remove(self, req):
        await self.run(self.need().remove_flight, req.match_info["id"])
        return await self.changed()

    async def series(self, req):
        p = self.need()
        return reply(await self.run(lambda: p.flight(req.match_info["id"]).series()))

    async def table(self, req):
        """One row per whole UTC second (or every `step` seconds) of each clip: when, and where the camera was."""
        p, fid = self.need(), req.match_info["id"]
        step = float(req.query.get("step", 1))
        if not 0.1 <= step <= 60:
            raise ProjectError("The step must be from 0.1 to 60 seconds.")

        def make():
            from . import export as ex
            f = p.flight(fid)
            return f.rec["name"], ex.frame_table(f, step)
        name, text = await self.run(make)
        fn = re.sub(r"[^\w.-]+", "_", f"{branding.SLUG}_{name}_frames") + ".csv"
        return await self._csv(req, fn, text)

    async def pick_folder(self, req):
        """The computer's own folder dialog: {path} (null if cancelled), or {unavailable} if it can't be shown here."""
        b = await req.json()
        try:
            return reply({"path": await self.run(native.choose_folder, b.get("start"), b.get("prompt") or "Choose a folder")})
        except native.Unavailable:
            return reply({"path": None, "unavailable": True})

    async def _ask_save(self, b: dict, name: str, prompt: str, suffix: str):
        """Where to save one file: {ask, start} opens the computer's own Save dialog suggesting `name`; else {folder} (the page's
        own picker), where it gets a name of its own that replaces nothing. A Path, or a reply when cancelled or unavailable."""
        if b.get("ask"):
            try:
                got = await self.run(native.choose_save, b.get("start"), name, prompt)
            except native.Unavailable:
                return reply({"unavailable": True})
            return save_file(got, suffix) if got else reply({"cancelled": True})
        dest = save_folder(b.get("folder"))
        path, n = dest / name, 2
        while path.exists():
            path, n = dest / f"{Path(name).stem}_{n}{Path(name).suffix}", n + 1
        return path

    async def _csv(self, req, fn: str, text: str):
        """A table: downloaded (GET), or saved (POST: in a Save dialog, or into a chosen folder)."""
        if req.method == "GET":
            return web.Response(text=text, content_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{fn}"'})
        path = await self._ask_save(await req.json(), fn, "Save the table as", ".csv")
        if not isinstance(path, Path):
            return path
        dest = path.parent
        await self.run(config.write_text, path, text)
        self.last_export = str(dest)
        return reply({"path": str(path)})

    # ------------------------------------------------------------ clips
    def _clip(self, req):
        p = self.need()
        f, c = p.find_clip(req.match_info["id"])
        return p, f, c

    async def index(self, req):
        """Frame count and spacing from the file itself, and whether the spacing is even."""
        p, f, c = self._clip(req)

        def look():
            s = self.frames.get(p.path(c["path"]))
            return {"frames": len(s), "last_s": s.time_of(len(s) - 1)}
        return reply(await self.run(look))

    async def frame(self, req):
        """The original's frame on screen at media time `t`: frame.jpg, or frame.png losslessly (for measuring)."""
        p, f, c = self._clip(req)
        t, w = float(req.query["t"]), int(req.query.get("w", 0)) or None
        fmt = "png" if req.path.endswith(".png") else "jpeg"

        def get():
            s = self.frames.get(p.path(c["path"]))
            n = s.frame_at(t)
            return n, s.time_of(n), s.image(n, w, fmt)
        n, exact, img = await self.run(get)
        return web.Response(body=img, content_type="image/" + fmt, headers={"X-Frame": str(n), "X-Media-Time": f"{exact:.6f}"})

    async def step(self, req):
        """Media time of the frame `by` frames away."""
        p, f, c = self._clip(req)
        t, by = float(req.query["t"]), int(req.query["by"])

        def get():
            s = self.frames.get(p.path(c["path"]))
            n = max(0, min(len(s) - 1, s.frame_at(t) + by))
            return {"frame": n, "media_s": s.time_of(n)}
        return reply(await self.run(get))

    async def video(self, req):
        p, f, c = self._clip(req)
        src = self.play_source(p, c)
        if not src:
            raise web.HTTPNotFound()
        return await send_pieces(req, src, "video/mp4", self.run)

    async def proxy(self, req):
        p, f, c = self._clip(req)
        cid = c["id"]
        if self.play_source(p, c) or (cid in self.jobs and not self.jobs[cid].get("error")):
            return await self.changed()
        src = p.path(c["path"])
        job = self.jobs[cid] = {"progress": 0.0}
        stop = self.stop

        def work():
            try:
                media.make_proxy(src, media.proxy_path(src), lambda x: job.update(progress=x), stop)
            except InterruptedError:
                pass
            except Exception as e:
                log.exception("playback copy of %s", src)
                job["error"] = str(e) or type(e).__name__
        self.encoder.submit(work)
        return await self.changed()

    async def motion(self, req):
        """Match the log to the picture's movement, in the background. Clips are read once and the result kept."""
        p = self.need()
        await self.run(self.start_motion, p, req.match_info["id"])
        return await self.changed()

    def start_motion(self, p, fid: str, queued: bool = False) -> bool:
        """Queue one flight's match of its log to the picture's movement (one at a time, in the background). False if it is
        already queued or running; ProjectError if it can't be done."""
        f = p.flight(fid)
        key = "motion:" + fid
        if key in self.jobs and not self.jobs[key].get("error"):
            return False
        if not f.log:
            raise ProjectError("This flight has no log to match.")
        guess = f.motion_guess()
        T = f.log["t"]
        todo = []
        for c in f.rec["clips"]:
            start, _ = f.camera_start(c)
            src = self.play_source(p, c) or p.path(c["path"])
            if start is None or not src.is_file():
                continue
            q0 = start - guess
            if q0 + c["media"]["duration"] < T[0] - 60 or q0 > T[-1] + 60:
                continue
            todo.append((c, start, src))
        if not todo:
            raise ProjectError("No clip of this flight overlaps its log, or the videos aren't there.")
        job = self.jobs[key] = {"progress": 0.0, "clip": todo[0][0]["name"], "queued": queued}
        stop, total = self.stop, sum(c["media"]["duration"] for c, _, _ in todo)

        def work():
            if self.jobs.get(key) is not job:          # taken off the queue (Stop) before its turn
                return
            job["queued"] = False
            try:
                got, done, res = [], 0.0, None
                for c, start, src in todo:
                    job["clip"] = c["name"]
                    d = c["media"]["duration"]
                    m = motion.measure(src, lambda x: job.update(progress=min(0.99, (done + x * d) / total)), stop, p.folder / "cache" / "motion")
                    done += d
                    got.append((c, start, m))
                    res = motion.match([(m, s0, f.camera(cc).f * motion.WIDTH / cc["media"]["width"]) for cc, s0, m in got], f.log, guess)
                    if res and res["ok"] and res["pairs"] >= 1500 and res["sigma_s"] <= 0.1:
                        break
                if not res:
                    res = {"ok": False, "why": "The clips and the log don't overlap in flight."}
                if not res.get("ok"):                  # the wrong log or time zone? try the next best ones on the same clips
                    job["clip"] = "other logs"
                    other = self._other_log(p, f, got)
                    if other:
                        got, res = other
                    elif other is not None:
                        res["why"] += " No other log or time zone fits it either."
                if res.get("ok"):
                    res["log_at_media0"] = {c["id"]: s0 - res["camera_minus_log_s"] for c, s0, _ in got}
                res["clips"] = [c["name"] for c, _, _ in got]
                rec = p.record(fid)
                rec["motion"] = res
                p.save()
                del self.jobs[key]
            except InterruptedError:
                self.jobs.pop(key, None)
            except Exception as e:
                log.exception("motion match for %s", fid)
                job["error"] = str(e) or type(e).__name__
        self.analysis.submit(work)
        return True

    @staticmethod
    def _other_log(p, f, got: list):
        """When the picture's movement doesn't follow the flight's log, try the next best logs and camera zones (as Match
        again ranks them; only the zone chosen, if it was chosen by hand) on the clips already measured. The first that
        the picture follows is put in the flight's setup, and (measured clips with their new clock, result) returned.
        None: nothing else to try; False: nothing else fits."""
        rec = p.record(f.rec["id"])
        alts = (p.rematch(rec["id"], rec["tz_h"] if rec.get("tz_from") == "hand" else None) or {}).get("others") or []
        alts = [a for a in alts if (a["log"]["path"], a["tz_h"], a["created_is_local"]) != ((rec.get("log") or {}).get("path"), rec["tz_h"], rec.get("created_is_local"))]
        tried = False
        for a in alts:
            try:
                L = parsed("log", a["log"]["importer"], p.path(a["log"]["path"]))
            except (OSError, ImportProblem):
                continue
            moved = []
            for c, _, m in got:
                if c["id"] in f.srt:
                    s0 = f.srt[c["id"]]["meta"]["clock_start"] - a["tz_h"] * 3600
                else:
                    s0 = c["media"]["created"] - (a["tz_h"] * 3600 if a["created_is_local"] else 0)
                moved.append((c, s0, m))
            res = motion.match([(m, s0, f.camera(c).f * motion.WIDTH / c["media"]["width"]) for c, s0, m in moved], L, 0.0, span=120.0)
            if res is None:
                continue
            tried = True
            if res["ok"]:
                old = PurePosixPath((rec.get("log") or {}).get("path") or "none").name
                p.update_flight(rec["id"], {"log": a["log"]["path"], "lidar": (a["lidar"] or {}).get("path"),
                                            "vessel": (a["vessel"] or {}).get("path"), "tz_h": a["tz_h"],
                                            "created_is_local": a["created_is_local"], "tz_from": "picture",
                                            "match_note": f"The picture's movement didn't follow {old}; it follows this log, with the camera's clock on {zone_name(a['tz_h'])}."})
                return moved, res
        return False if tried else None

    async def project_motion(self, req):
        """Batch processing: match every flight's log to the picture's movement, one flight after another. GET: how many
        are matched, waiting, or can't be; POST queues those not matched yet (or every one, with redo); DELETE takes the
        waiting ones off the queue (the one being read finishes)."""
        p = self.need()
        if req.method == "DELETE":
            for k in [k for k, j in self.jobs.items() if k.startswith("motion:") and j.get("queued")]:
                del self.jobs[k]
            return await self.changed()
        if req.method == "GET":
            return reply(await self.run(self.motion_overview, p))
        b = await req.json()
        started, skipped = 0, []
        for rec in p.data["flights"]:
            m = rec.get("motion")
            if m and m.get("ok") and not b.get("redo"):
                continue
            try:
                if await self.run(self.start_motion, p, rec["id"], True):
                    started += 1
            except ProjectError as e:
                skipped.append(f"{rec['name']}: {e}")
        return reply({"started": started, "skipped": skipped, "state": await self.run(self.state, WANT.get())})

    def motion_overview(self, p) -> dict:
        rows = []
        for rec in p.data["flights"]:
            j, m = self.jobs.get("motion:" + rec["id"]), rec.get("motion")
            state = ("error" if j.get("error") else "queued" if j.get("queued") else "running") if j else \
                ("matched" if m and m.get("ok") else "failed" if m else "not_matched")
            rows.append({"id": rec["id"], "name": rec["name"], "state": state, "log": bool(rec.get("log")),
                         "sigma_s": m.get("sigma_s") if m else None, "why": (j or {}).get("error") or (m or {}).get("why"),
                         "progress": (j or {}).get("progress"), "clip": (j or {}).get("clip")})
        n = {}
        for r in rows:
            n[r["state"]] = n.get(r["state"], 0) + 1
        return {"flights": rows, "counts": n}

    async def horizon_mark(self, req):
        """Fit to horizon: add a mark (points along the real horizon on a frame), take one away (DELETE with its number), or
        all of them (DELETE); the flight's pitch and roll correction is worked out again from those left."""
        p = self.need()
        fid = req.match_info["id"]
        rec = p.record(fid)
        marks = list((rec.get("attitude") or {}).get("marks") or [])
        if req.method == "POST":
            b = await req.json()
            f = p.flight(fid)
            c = f.clip(b.get("clip"))
            if not c:
                raise ProjectError("That clip isn't in this flight.")
            pts = b.get("pts") or []
            if not isinstance(pts, list) or not 2 <= len(pts) <= 20:
                raise ProjectError("Mark at least two points along the horizon.")
            pts = [[round(float(x), 2), round(float(y), 2)] for x, y in pts]
            if not (await self.run(f.pose, c, float(b["media_s"]), True)).get("position"):
                raise ProjectError("The log has no camera position at this moment, so the horizon can't be fitted here.")
            marks.append({"clip": c["id"], "frame": int(b.get("frame") or 0), "media_s": round(float(b["media_s"]), 6), "pts": pts})
        elif "i" in req.match_info:
            i = int(req.match_info["i"])
            if not 0 <= i < len(marks):
                raise ProjectError("That mark isn't there any more.")
            marks.pop(i)
        else:
            marks = []

        def work():
            from . import horizon
            got = horizon.fit(p.flight(fid), marks) if marks else None
            rec["attitude"] = {**got, "marks": marks} if got else None
            p.save()
        await self.run(work)
        return await self.changed()

    async def thermal_align(self, req):
        """RGB–thermal alignment (Setup › Camera): add a pair (the same feature clicked in a clip and in its thermal video, at
        the same moment), take one away (DELETE with its number) or all (DELETE); the alignment is worked out again from
        those left. POST .../copy gives this flight's alignment to the project's other flights of the same platform that
        have thermal videos and no pairs of their own."""
        p = self.need()
        fid = req.match_info["id"]
        rec = p.record(fid)
        pairs = list((rec.get("thermal_align") or {}).get("pairs") or [])
        if req.method == "POST" and req.path.endswith("/copy"):
            a = rec.get("thermal_align")
            if not a or not pairs:
                raise ProjectError("This flight's cameras aren't aligned yet.")
            n = 0
            for other in p.data["flights"]:
                if other["id"] == fid or other.get("platform") != rec.get("platform") or not any(c.get("thermal") for c in other["clips"]):
                    continue
                if (other.get("thermal_align") or {}).get("pairs"):
                    continue
                other["thermal_align"] = {**{k: v for k, v in a.items() if k not in ("pairs", "per_pair")}, "pairs": [], "copied_from": rec["name"]}
                n += 1
            log.info("thermal alignment of %s copied to %d flights", rec["name"], n)
            await self.run(p.save)
            return await self.changed()
        if req.method == "POST":
            b = await req.json()
            f = p.flight(fid)
            c = f.clip(b.get("clip"))
            if not c or c.get("sensor") == "thermal" or not c.get("thermal"):
                raise ProjectError("Choose a clip that has a thermal video.")
            try:
                wide = [round(float(v), 2) for v in b["wide"]][:2]
                th = [round(float(v), 2) for v in b["thermal"]][:2]
            except (KeyError, TypeError, ValueError):
                raise ProjectError("A pair is a point in the RGB video and the same point in the thermal video.")
            if len(wide) != 2 or len(th) != 2:
                raise ProjectError("A pair is a point in the RGB video and the same point in the thermal video.")
            if len(pairs) >= 50:
                raise ProjectError("That's plenty of pairs: take some out first.")
            pairs.append({"clip": c["id"], "media_s": round(float(b.get("media_s") or 0), 6), "wide": wide, "thermal": th})
        elif "i" in req.match_info:
            i = int(req.match_info["i"])
            if not 0 <= i < len(pairs):
                raise ProjectError("That pair isn't there any more.")
            pairs.pop(i)
        else:
            pairs = []

        def work():
            from . import align
            f = p.flight(fid)
            c = next((x for x in f.rec["clips"] if x.get("thermal")), None)
            with_cams = []
            for q in pairs:            # each at its own moment's zoom
                qc = f.clip(q["clip"]) or c
                with_cams.append({**q, "wc": f.camera(qc, q["media_s"]), "tc": f.camera(f.sibling(qc), q["media_s"], aligned=False)})
            got = align.fit(f.camera(c), f.camera(f.sibling(c), aligned=False), with_cams) if pairs and c else None
            rec["thermal_align"] = {**got, "pairs": pairs} if got else None
            p.save()
        await self.run(work)
        return await self.changed()

    async def unmotion(self, req):
        p = self.need()
        rec = p.record(req.match_info["id"])
        rec["motion"] = None
        self.jobs.pop("motion:" + rec["id"], None)
        await self.run(p.save)
        return await self.changed()

    async def pose(self, req):
        p, f, c = self._clip(req)
        return reply(await self.run(f.pose, c, float(req.query["t"])))

    async def locate(self, req):
        p, f, c = self._clip(req)
        b = await req.json()
        return reply(await self.run(f.locate, c, float(b["t"]), b["points"]))

    async def anchor(self, req):
        """The GPS clock filmed in this clip read `reading` at media time `t` (on its thermal video: the clip's clock)."""
        p, f, c = self._clip(req)
        c = f.clip(c["view_of"]) if c.get("view_of") else c
        b = await req.json()

        def set_it():
            start, _ = f.camera_start(c)
            if start is None:
                raise ProjectError("This clip has no creation time or SRT, so the date isn't known.")
            t = float(b["t"])
            try:
                utc, tz = timesync.read_clock(str(b["reading"]), start + t, f.local_h)
            except ValueError as e:
                raise ProjectError(str(e)) from None
            c["anchor"] = {"media_s": t, "utc": utc, "reading": str(b["reading"]).strip(), "tz_h": tz}
            p.save()
        await self.run(set_it)
        return await self.changed()

    async def unanchor(self, req):
        p, f, c = self._clip(req)
        c = f.clip(c["view_of"]) if c.get("view_of") else c
        c["anchor"] = None
        await self.run(p.save)
        return await self.changed()

    # ------------------------------------------------------------ annotations: animals, follows, steps, behaviors, measurements
    def _flight(self, req):
        p = self.need()
        fid = req.match_info["id"]
        v = self.viewing.get(fid)
        if v:                   # the lead looking at an analyst's annotations: read only
            if req.method != "GET" and (EDITS.match(req.path) or MARKUPS.match(req.path) or req.path.endswith("/status")):
                raise AnnotationError(f"These are {v['analyst']}’s annotations (round {v['round']}), shown read only. "
                                      "Choose Your annotations (beside the flight’s status, at the top) to change your own.")
            return p, p.flight(fid), self.copy_store(v)
        s = p.store(fid)
        if req.method != "GET" and EDITS.match(req.path) and s.closed():
            raise AnnotationError(f"This flight is marked {s.status()['name'].lower()}. Reopen it (the status beside its name, at the top) to change it.")
        return p, p.flight(fid), s

    def _clips(self, f):
        return {c["id"]: c for c in f.all_clips()}

    def _who(self, b: dict) -> str:
        who = config.settings().get("annotator", "")
        if not who.strip() and not str(b.get("annotator") or "").strip():
            raise AnnotationError("Enter your name as the annotator in Settings first, so each annotation says who made it.")
        return who

    def _all(self, p, f, s) -> dict:
        """Everything annotated in a flight, worked out."""
        t = p.data["template"]
        animals = {a["id"]: a["label"] for a in s.data["animals"]}
        return {"animals": s.data["animals"], "follows": metrics.follow_times(f, s, animals),
                "steps": metrics.step_rows(f, s, t, animals), "behaviors": metrics.behavior_rows(f, s, t, animals),
                "measurements": measure.compute_all(f, s, t), "markups": markup.compute_all(f, s), "labels": s.data.get("labels") or {},
                "proposers": sorted(assist.PROPOSERS)}

    async def _then_all(self, req, work):
        """Do one change to a flight's annotations, then send everything back."""
        p, f, s = self._flight(req)

        def go():
            with s.lock:                 # one edit at a time
                work(p, f, s)
                snap = s.frozen()
            return self._all(p, f, snap)
        return reply(await self.run(go))

    @staticmethod
    def _locked(s, fn, *a):
        with s.lock:
            return fn(*a)

    async def flight_status(self, req):
        """Mark the flight complete or nothing to annotate, or reopen it. Marking it complete first lists what looks
        unfinished (an open follow, an ungraded measurement…); `confirm` marks it anyway."""
        p, f, s = self._flight(req)
        b = await req.json()
        state, who = b.get("state"), self._who(b)

        def go():
            if state == "complete" and not b.get("confirm"):
                left = self._unfinished(p, f, s.frozen())
                if left:
                    return {"unfinished": left}
            with s.lock:
                s.set_status(state, who)
            return {"status": s.status()}
        out = await self.run(go)
        if "status" in out:
            await self.after_status(p, req.match_info["id"])
        return reply(out)

    async def readiness(self, req):
        """Setup › Review: the flight's setup, checked (review.checklist), and whether it was reviewed."""
        p, f, s = self._flight(req)
        s = s.frozen()
        items = await self.run(review.checklist, p, f, s, p.data["template"])
        return reply({"items": items, "reviewed": review.review_state(p.record(f.rec["id"]))})

    async def mark_reviewed(self, req):
        """Mark the flight's setup reviewed (or not): who, when, and a fingerprint of the setup as it is."""
        p = self.need()
        fid, b = req.match_info["id"], await req.json()
        who = self._who(b) if b.get("reviewed", True) else ""
        rec = p.record(fid)

        def go():
            review.mark(rec, who, bool(b.get("reviewed", True)))
            p.save()
        await self.run(go)
        return await self.changed()

    async def after_status(self, p, fid):
        """In a team, a flight marked complete (or reopened) is copied to the team folder straight away."""
        if p.analyst:
            await self.sync_now(p)

    def _unfinished(self, p, f, s) -> list[str]:
        """What looks unfinished in a flight's annotations, said plainly."""
        out = []
        animals = {a["id"]: a["label"] for a in s.data["animals"]}
        for b in s.data["follows"]:
            if not b.get("end"):
                out.append(f"Follow {b.get('label', '')} of {animals.get(b['animal'], '?')} has no end.")
            if not any(x["follow"] == b["id"] for x in s.data["steps"]):
                out.append(f"Follow {b.get('label', '')} of {animals.get(b['animal'], '?')} has no steps marked.")
        for m in measure.compute_all(f, s, p.data["template"]):
            if m.get("type") == "body_condition" and not m.get("complete"):
                out.append(f"A body condition measurement of {animals.get(m.get('animal'), '?')} isn't finished (midline and every grade).")
            if m.get("kind") == "calibration" and not m.get("length_m"):
                out.append("A calibration measurement has no length.")
        cats = {c["id"]: c["name"] for c in p.data["template"]["markup"]["categories"]}
        for x in s.data["markups"]:
            if x.get("status") == "open":
                out.append(f"{markup.label(x)}, {markup.category_name(x, cats).lower()}, still open: {x['text'][:80] or 'no notes'}.")
        if not out and not s.data["follows"] and not s.data["measurements"]:
            out.append("Nothing has been annotated. If there's nothing to annotate in this flight, mark it that way instead.")
        return out

    async def ann_list(self, req):
        p, f, s = self._flight(req)
        return reply(await self.run(self._all, p, f, s.frozen()))

    async def animal_add(self, req):
        p, f, s = self._flight(req)
        b = await req.json()
        await self.run(self._locked, s, s.add_animal, b.get("label", ""), b.get("catalog", ""))
        return reply({"animals": s.data["animals"]})

    async def animal_patch(self, req):
        p, f, s = self._flight(req)
        await self.run(self._locked, s, s.update_animal, req.match_info["aid"], await req.json())
        return reply({"animals": s.data["animals"]})

    async def animal_delete(self, req):
        p, f, s = self._flight(req)
        await self.run(self._locked, s, s.remove_animal, req.match_info["aid"])
        return reply({"animals": s.data["animals"]})

    async def follow_add(self, req):
        b = await req.json()
        who = self._who(b)
        return await self._then_all(req, lambda p, f, s: s.add_follow(b, self._clips(f), who))

    async def follow_patch(self, req):
        b = await req.json()
        return await self._then_all(req, lambda p, f, s: s.update_follow(req.match_info["wid"], b, self._clips(f)))

    async def follow_delete(self, req):
        return await self._then_all(req, lambda p, f, s: s.remove_follow(req.match_info["wid"]))

    async def step_put(self, req):
        b = await req.json()
        who = self._who(b)
        return await self._then_all(req, lambda p, f, s: s.put_step(req.match_info["wid"], req.match_info["k"], b, self._clips(f), who))

    async def step_delete(self, req):
        return await self._then_all(req, lambda p, f, s: s.remove_step(req.match_info["wid"], req.match_info["k"]))

    async def behavior_add(self, req):
        b = await req.json()
        who = self._who(b)
        return await self._then_all(req, lambda p, f, s: s.add_behavior(b, p.data["template"], self._clips(f), who))

    async def behavior_patch(self, req):
        b = await req.json()
        return await self._then_all(req, lambda p, f, s: s.update_behavior(req.match_info["bid"], b, p.data["template"], self._clips(f)))

    async def behavior_delete(self, req):
        return await self._then_all(req, lambda p, f, s: s.remove_behavior(req.match_info["bid"]))

    async def measurement_add(self, req):
        b = await req.json()
        who = self._who(b)
        return await self._then_all(req, lambda p, f, s: s.add_measurement(b, p.data["template"], self._clips(f), who))

    async def measurement_patch(self, req):
        b = await req.json()
        return await self._then_all(req, lambda p, f, s: s.update_measurement(req.match_info["mid"], b, p.data["template"], self._clips(f)))

    async def measurement_delete(self, req):
        return await self._then_all(req, lambda p, f, s: s.remove_measurement(req.match_info["mid"]))

    async def markup_add(self, req):
        b = await req.json()
        who = self._who(b)
        return await self._then_all(req, lambda p, f, s: s.add_markup(b, p.data["template"], self._clips(f), who))

    async def markup_patch(self, req):
        b = await req.json()
        who = config.settings().get("annotator", "")
        return await self._then_all(req, lambda p, f, s: s.update_markup(req.match_info["mid"], b, p.data["template"], self._clips(f), who))

    async def markup_save(self, req):
        """A record on a markup that its frame or clip was saved as a file (the file itself is written by the frame or clip
        routes)."""
        b = await req.json()
        who = config.settings().get("annotator", "")
        return await self._then_all(req, lambda p, f, s: s.add_markup_save(req.match_info["mid"], b, who))

    async def label_put(self, req):
        """Where a saved annotation's label is drawn on the frame, moved from its usual place (or put back)."""
        b = await req.json()
        return await self._then_all(req, lambda p, f, s: s.set_label(b.get("key"), b.get("off")))

    async def markup_delete(self, req):
        return await self._then_all(req, lambda p, f, s: s.remove_markup(req.match_info["mid"]))

    async def template(self, req):
        await self.run(self.need().set_template, await req.json())
        return await self.changed()

    async def set_settings(self, req):
        """This computer's settings: the annotator's name, and how the window is laid out ("ui")."""
        b = await req.json()
        clean = {}
        if "annotator" in b:
            clean["annotator"] = str(b["annotator"]).strip()[:60]
        if "ui" in b:
            if not isinstance(b["ui"], dict) or len(json.dumps(b["ui"])) > 65536:
                raise ProjectError("Those layout settings aren't valid.")
            clean["ui"] = b["ui"]
        return reply(await self.run(config.save_settings, clean))

    def about_info(self) -> dict:
        import platform
        import sys
        from importlib import metadata
        play = config.cache_dir() / "playback"
        files = list(play.glob("*.mp4")) if play.is_dir() else []
        pkgs = {}
        for name in ("aiohttp", "av", "numpy", "pillow", "pygeomag"):
            try:
                pkgs[name] = metadata.version(name)
            except metadata.PackageNotFoundError:
                pkgs[name] = None
        try:
            import av
            ff = av.library_versions.get("libavcodec")
            pkgs["libavcodec (FFmpeg)"] = ".".join(map(str, ff)) if ff else None
        except Exception:
            pass
        return {"python": sys.version.split()[0], "os": f"{platform.system()} {platform.release()} ({platform.machine()})", "packages": pkgs,
                "settings_dir": str(config.settings_dir()), "log_file": str(config.log_dir() / config.LOG_NAME), "cache_dir": str(play), "cache_files": len(files),
                "cache_bytes": sum(f.stat().st_size for f in files),
                "project_dir": str(self.project.folder) if self.project else None,
                "data_dir": str(self.project.root) if self.project else None}

    async def page_log(self, req):
        """An error in the page, for the log file. At most 200 a session, so a loop can't fill it."""
        self.page_errors = getattr(self, "page_errors", 0) + 1
        if self.page_errors <= 200:
            b = await req.json()
            logging.getLogger("app.page").error("%s%s", str(b.get("message", ""))[:2000], ("\n" + str(b["stack"])[:4000]) if b.get("stack") else "")
        return reply({"ok": True})

    async def doc(self, req):
        """The user guide or the changelog, as Markdown, from the program's own files."""
        name = {"guide": "docs/USER_GUIDE.md", "changelog": "CHANGELOG.md"}[req.match_info["which"]]
        path = Path(__file__).resolve().parent.parent / name
        if not path.is_file():
            raise web.HTTPNotFound(text=f"{name} isn't with this copy of the program.")
        return web.Response(text=path.read_text(encoding="utf-8"), content_type="text/markdown", headers={"Cache-Control": "no-cache"})

    async def about(self, req):
        return reply(await self.run(self.about_info))

    async def diagnostics(self, req):
        """Save diagnostics: the zip for a bug report (diag.make_bundle), saved where the person chooses."""
        name = f"{branding.SLUG}-diagnostics-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
        path = await self._ask_save(await req.json(), name, "Save the diagnostics as", ".zip")
        if not isinstance(path, Path):
            return path
        state = {"open_flight": WANT.get(), "notices": list(config.NOTICES),
                 "jobs": sorted(k for k in self.jobs)}
        await self.run(diag.make_bundle, path, self.project, state)
        self.last_export = str(path.parent)
        return reply({"path": str(path)})

    async def check_updates(self, req):
        """Whether GitHub has a newer release than this one (only when asked: About › Check for updates)."""
        from . import updates
        try:
            return reply({"update": await self.run(updates.check)})
        except updates.UpdateError as e:
            raise ProjectError(str(e)) from None

    async def reveal(self, req):
        """Open one of the program's own folders in Finder, Explorer or the file manager. Only those folders."""
        which = (await req.json()).get("which")
        info = self.about_info()
        path = {"project": info["project_dir"], "data": info["data_dir"], "settings": info["settings_dir"], "cache": info["cache_dir"],
                "export": getattr(self, "last_export", None), "projects": str(config.projects_dir()), "logs": str(config.log_dir()),
                "program": str(Path(__file__).resolve().parent.parent),
                "playback": str(self.project.root / media.SHARED_DIR) if self.project else None}.get(which)
        if not path:
            raise ProjectError("That folder isn't known.")
        if which == "cache":
            Path(path).mkdir(parents=True, exist_ok=True)
        if not Path(path).is_dir():
            raise ProjectError(f"{path} isn't there.")
        open_folder(path)
        return reply({"ok": True})

    async def clear_cache(self, req):
        """Delete the playback copies this program made. Ones being made now are left alone."""
        busy = {str(media.proxy_path(self.project.path(c["path"]))) for f in (self.project.data["flights"] if self.project else [])
                for c in f["clips"] if c["id"] in self.jobs and "error" not in self.jobs[c["id"]] and self.project.path(c["path"]).is_file()}

        def go():
            play = config.cache_dir() / "playback"
            for f in play.glob("*.mp4") if play.is_dir() else []:
                if str(f) not in busy:
                    f.unlink(missing_ok=True)
            return self.about_info()
        return reply(await self.run(go))

    async def propose(self, req):
        """Suggestions for one step of a follow, from whatever proposers are installed (none yet)."""
        p, f, s = self._flight(req)
        s = s.frozen()
        wid, k = req.match_info["wid"], int(req.query["k"])

        def go():
            if not assist.PROPOSERS:
                return []
            b = s.follow(wid)
            data = self._all(p, f, s)
            mine = [r for r in data["steps"] if r["follow"] == wid and r["k"] < k]
            g0 = next(x["grid0_utc"] for x in data["follows"] if x["id"] == wid)
            utc = g0 + k * b["interval_s"]
            clip = next((c for c in f.rec["clips"] if (f.sync["clips"][c["id"]]["utc0"] or -1e18) <= utc
                         <= (f.sync["clips"][c["id"]]["utc0"] or -1e18) + c["media"]["duration"]), None)
            if clip is None:
                return []
            m = utc - f.sync["clips"][clip["id"]]["utc0"]
            src = p.path(clip["path"])

            def frame():
                fs = self.frames.get(src)
                return fs.rgb(fs.frame_at(m))
            return assist.propose(assist.Context(f, b, mine, k, utc, clip, m, frame))
        return reply(await self.run(go))

    def _worked(self, p, f, s):
        t = p.data["template"]
        animals = {a["id"]: a["label"] for a in s.data["animals"]}
        rows = metrics.step_rows(f, s, t, animals)
        behs = metrics.behavior_rows(f, s, t, animals)
        meas = measure.compute_all(f, s, t)
        return animals, rows, behs, meas

    async def metrics(self, req):
        p, f, s = self._flight(req)
        s = s.frozen()

        def go():
            animals, rows, behs, meas = self._worked(p, f, s)
            return {"summaries": metrics.summaries(f, s, p.data["template"], rows, behs, animals),
                    "measurements": measure.summary(meas, p.data["template"], animals),
                    "settings": {"speed_window_s": metrics.SPEED_WINDOW_S}}
        return reply(await self.run(go))

    # ------------------------------------------------------------ Metrics › Project
    def project_parts(self, p, progress=None) -> list[dict]:
        """Each started flight's results (projectmetrics.one_flight), kept until its setup or annotations change."""
        cache = self.__dict__.setdefault("_pm", {})
        out, todo = [], [f for f in p.data["flights"] if p.status(f["id"])["state"] != "not_started"]
        for i, rec in enumerate(todo):
            fid = rec["id"]
            ann = p.ann_file(fid)
            key = (p.data["id"], p.ann_key(fid), review.fingerprint(rec), ann.stat().st_mtime_ns if ann.exists() else 0, json.dumps(p.data["template"], sort_keys=True))
            got = cache.get(fid)
            if not got or got[0] != key:
                try:
                    part = projectmetrics.one_flight(p.flight(fid), p.store(fid).frozen(), p.data["template"])
                except Exception as e:          # one flight's trouble (a missing log, say) doesn't stop the rest
                    log.exception("project metrics of %s", rec["name"])
                    part = {"row": {"flight": rec["name"], "flight_id": fid, "status": p.status(fid)["name"], "problem": str(e)}, "measurements": []}
                got = cache[fid] = (key, part)
            out.append(got[1])
            if progress:
                progress(i + 1, len(todo))
        return out

    async def flight_meta_get(self, req):
        p = self.need()
        return reply(await self.run(p.flight_meta, req.match_info["id"]))

    async def flight_list_find(self, req):
        """Spreadsheets in the data folder that could be the survey's flight list (or the computer's own Open dialog, with ask)."""
        p = self.need()
        if req.method == "POST":
            try:
                got = await self.run(native.choose_file, str(p.root), "Choose the survey's flight list", ("xlsx", "csv"))
            except native.Unavailable:
                return reply({"unavailable": True})
            return reply({"path": got})

        def look():
            out = []
            for dirpath, dirs, files in os.walk(p.root):
                rel = Path(dirpath).relative_to(p.root)
                dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("DCIM", "MISC", media.SHARED_DIR)] if len(rel.parts) < 3 else []
                for fn in files:
                    low = fn.lower()
                    if fn.startswith((".", "~$")):
                        continue
                    if low.endswith((".xlsx", ".xlsm")) or (low.endswith(".csv") and "flight" in low and ("list" in low or "log" in low) and "airdata" not in low):
                        out.append((rel / fn).as_posix())
            return sorted(out)[:50]
        return reply({"files": await self.run(look), "current": p.data.get("flight_list")})

    async def flight_list_set(self, req):
        p = self.need()
        await self.run(p.set_flight_list, (await req.json()).get("path"))
        return await self.changed()

    async def project_markups(self, req):
        """Project › Markup: every flight's markup, newest first in each flight, worked out (kept until a flight changes)."""
        p = self.need()

        def go():
            cache = self.__dict__.setdefault("_pmk", {})
            out = []
            for rec in p.data["flights"]:
                fid = rec["id"]
                ann = p.ann_file(fid)
                if not ann.exists():
                    continue
                key = (p.data["id"], p.ann_key(fid), review.fingerprint(rec), ann.stat().st_mtime_ns)
                got = cache.get(fid)
                if not got or got[0] != key:
                    try:
                        s = p.store(fid).frozen()
                        animals = {a["id"]: a for a in s.data["animals"]}
                        items = [{**{k: m[k] for k in ("id", "n", "label", "category", "other", "shape", "text", "utc", "end_utc", "clip", "frame", "media_s",
                                                       "status", "annotator", "length_m", "area_m2", "warnings", "saves")},
                                  "ref": f"{markup.short(rec['name'])}-{m['label']}",
                                  "animal": (animals.get(m.get("animal")) or {}).get("label", ""), "egno": str((animals.get(m.get("animal")) or {}).get("catalog") or "").strip(),
                                  "flight": rec["name"], "flight_id": fid} for m in markup.compute_all(p.flight(fid), s)] if s.markups else []
                    except Exception as e:
                        log.exception("markup of %s", rec["name"])
                        items = [{"flight": rec["name"], "flight_id": fid, "problem": str(e)}]
                    got = cache[fid] = (key, items)
                out += got[1]
            return {"markups": out, "categories": p.data["template"]["markup"]["categories"]}
        return reply(await self.run(go))

    async def project_metrics(self, req):
        """Metrics › Project: every started flight, and each EGNO across flights."""
        p = self.need()

        team_wide = req.query.get("source") == "team"

        def go():
            return projectmetrics.combine(self.team_project_parts(p) if team_wide else self.project_parts(p))
        return reply(await self.run(go))

    async def project_metrics_csv(self, req):
        """Metrics › Project as tables: flights, individuals (by EGNO), or body condition measurements."""
        p = self.need()
        which = req.match_info["which"]
        if which not in ("flights", "individuals", "measurements"):
            raise ProjectError("That table isn't known.")
        team_wide = req.query.get("source") == "team"
        got = await self.run(lambda: projectmetrics.combine(self.team_project_parts(p) if team_wide else self.project_parts(p)))
        name = f"{branding.SLUG}_{re.sub(r'[^A-Za-z0-9_-]+', '_', p.data['name'])}_{which}.csv"
        return await self._csv(req, name, projectmetrics.csv_text(got[which]))

    async def table_csv(self, req):
        """steps, follows, behaviors, measurements, widths, vessel or all: in UTC and SI units."""
        p, f, s = self._flight(req)
        s = s.frozen()                   # what it is now, while editing goes on
        which = req.path.rsplit("/", 1)[-1][:-4]

        def make():
            from . import export as ex
            t = p.data["template"]
            animals, rows, behs, meas = self._worked(p, f, s)
            out = io.StringIO()
            w = csv.writer(out, lineterminator="\n")
            if which == "steps":
                w.writerow(metrics.STEP_COLUMNS)
                w.writerows(metrics.step_csv(rows))
            elif which == "behaviors":
                w.writerow(metrics.BEHAVIOR_COLUMNS)
                w.writerows(metrics.behavior_csv(f, behs))
            elif which == "follows":
                w.writerow(metrics.FOLLOW_COLUMNS)
                w.writerows(metrics.follow_csv(metrics.summaries(f, s, t, rows, behs, animals)))
            elif which == "measurements":
                worst = t["measure"].get("exclude_grade")
                pcts = [round(x * 100, 3) for x in annotations.stations(t["measure"]["width_step_pct"])]
                catalog = {a["id"]: a.get("catalog", "") for a in s.data["animals"]}
                w.writerow(ex.MEASURE_COLUMNS + [f"width_{q:g}pct_m" for q in pcts])
                w.writerows(ex.measure_row(f, m, t, animals, catalog, "", "", worst, pcts) for m in meas)
            elif which == "markup":
                w.writerow(markup.COLUMNS)
                w.writerows(markup.rows(f, markup.compute_all(f, s), t, {a["id"]: a for a in s.data["animals"]}, lambda u: metrics.when(u, f.local_h)))
            elif which == "vessel":
                w.writerow(vessel.CSV_COLUMNS)
                w.writerows(vessel.csv_rows(f))
            elif which == "widths":
                w.writerow(ex.WIDTH_COLUMNS)
                w.writerows(ex.width_row(m, x, animals) for m in meas for x in m.get("widths_m") or [])
            else:
                w.writerow(metrics.LOG_COLUMNS)
                w.writerows(metrics.log_rows(f, rows, behs, meas, animals, t))
            return out.getvalue()
        text = await self.run(make)
        fn = re.sub(r"[^\w.-]+", "_", f"{branding.SLUG}_{f.rec['name']}_{which}") + ".csv"
        return await self._csv(req, fn, text)

    # ------------------------------------------------------------ frames and clips, as shown
    async def still(self, req):
        """Save the frame at media time t as shown: the picture adjustments in `picture`, and the page's drawing (the body,
        a transparent PNG the size of the frame, or empty for none). Into the chosen `folder`."""
        p, f, c = self._clip(req)
        t, picture = float(req.query["t"]), json.loads(req.query.get("picture") or "{}")
        dest = save_folder(req.query.get("folder"))
        body = await req.read()

        def go():
            src = self.frames.get(p.path(c["path"]))
            return clips.save_frame(f, c, src, t, dest, picture, body or None)
        path = await self.run(go)
        self.last_export = str(path.parent)
        return reply({"path": str(path), "folder": str(path.parent)})

    async def clip_start(self, req):
        """A clip from `segments` ([{clip, a, b}] in media seconds, in order): every frame of it, so the page can draw
        each one's annotations (when `overlay`) before `go`."""
        p, F, _ = self._flight(req)
        b = await req.json()
        if not b.get("ask"):
            save_folder(b.get("folder"))

        def go():
            return clips.plan(F, lambda c: self.frames.get(p.path(c["path"])), b["segments"])
        frames = await self.run(go)
        dest = await self._ask_save(b, self._clip_name(F, frames), "Save the clip as", ".mp4")
        if not isinstance(dest, Path):
            return dest
        jid = "clip:" + format(int(time.time() * 1000), "x")
        for k in [k for k, j in self.jobs.items() if k.startswith("clip:") and (j.get("done") or j.get("error"))]:
            self.jobs.pop(k)            # finished ones are forgotten when another starts
        self.jobs[jid] = {"fid": F.rec["id"], "frames": frames, "dest": dest, "overlays": {}, "size": b.get("size", "full"), "srt": bool(b.get("srt", True)),
                          "picture": b.get("picture") or {}, "stage": "drawing", "progress": 0.0, "stop": threading.Event()}
        return reply({"job": jid, "frames": frames if b.get("overlay") else None, "count": len(frames), "path": str(dest)})

    def _job(self, req) -> dict:
        j = self.jobs.get(req.match_info["job"])
        if not j or "frames" not in j:
            raise ProjectError("That clip isn't being made any more.")
        return j

    async def clip_overlay(self, req):
        """One frame's drawing (a transparent PNG), or `same` as an earlier frame's."""
        j, i = self._job(req), int(req.query["i"])
        if not 0 <= i < len(j["frames"]):
            raise ValueError("No such frame in this clip.")
        if "same" in req.query:
            j["overlays"][i] = int(req.query["same"])
        else:
            body = await req.read()
            if body:
                j["overlays"][i] = body
        return reply({"ok": True})

    async def clip_go(self, req):
        """Make the clip, in the background: GET job/{job} says how far it has got."""
        j = self._job(req)
        p = self.need()
        F = p.flight(j["fid"])
        dest = j["dest"]
        if j["stage"] != "drawing":
            raise ProjectError("That clip is already being made.")
        j["stage"] = "encoding"

        def work():
            try:
                got = clips.encode(F, lambda c: p.path(c["path"]), j["frames"], dest, j["size"], j["picture"], j["overlays"], j["srt"],
                                   lambda x: j.update(progress=x), j["stop"])
                j.update(done=True, result=got, stage="done")
                self.last_export = str(dest.parent)
            except InterruptedError:
                j.update(error="Stopped.", stage="stopped")
            except Exception as e:
                log.exception("clip %s", dest)
                j.update(error=str(e) or type(e).__name__, stage="failed")
            finally:
                j["overlays"] = {}
        self.exporter.submit(work)
        return reply({"job": req.match_info["job"], "path": str(dest)})

    @staticmethod
    def _clip_name(F, frames: list) -> str:
        """A clip's file name: the flight, when it starts (UTC) and how long it is."""
        first = frames[0]
        c0 = F.clip(first["clip"])
        u0 = F.sync["clips"][c0["id"]]["utc0"]
        when = (datetime.fromtimestamp(u0 + first["media_s"], tz=timezone.utc).strftime("%Y%m%dT%H%M%S") if u0 is not None else Path(c0["name"]).stem)
        secs = len(frames) * c0["media"]["fps"][1] / c0["media"]["fps"][0]
        return f"{re.sub(r'[^0-9A-Za-z_.-]+', '_', F.rec['name'])}_{when}_{secs:.0f}s.mp4"

    async def clip_status(self, req):
        j = self._job(req)
        return reply({k: j.get(k) for k in ("stage", "progress", "done", "error", "result")})

    async def clip_stop(self, req):
        j = self._job(req)
        j["stop"].set()
        if j["stage"] == "drawing":
            j.update(stage="stopped", error="Stopped.", overlays={})
        return reply({"ok": True})

    async def export(self, req):
        """Everything about a flight, in a new folder in the chosen `folder`, which is then opened."""
        from . import export as ex
        p, f, s = self._flight(req)
        s = s.frozen()                   # what it is now, while editing goes on
        b = await req.json() if req.can_read_body else {}
        dest = save_folder(b.get("folder"))

        include = b.get("include")
        if include is not None and (not isinstance(include, list) or not set(include) <= set(ex.PART_IDS)):
            raise ProjectError("Choose what to export from the list.")
        if include is not None and not include:
            raise ProjectError("Choose something to export.")

        def go():
            out = ex.export(p, f, s, ex.frames_of(p, self.frames), parent=dest, include=include)
            self.last_export = str(out)
            return {"folder": str(out), "measurements": len(s.measurements), "follows": len(s.follows)}
        got = await self.run(go)
        if b.get("open", True):
            try:
                open_folder(got["folder"])
            except Exception:
                pass
        return reply(got)

    # ------------------------------------------------------------ team
    def flight_status_of(self, p, fid: str) -> dict:
        """A flight's status: of the analyst's copy being looked at, if one is (dropped if it can't be read any more)."""
        if fid in self.viewing:
            try:
                return self.copy_store(self.viewing[fid]).status()
            except ProjectError:
                self.viewing.pop(fid, None)
        return p.status(fid)

    def copy_store(self, v: dict):
        """An analyst's copied annotations (read only), read again when the copy changes."""
        path = Path(v["path"])
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            raise ProjectError(f"{v['analyst']}’s copy of this flight isn’t in the team folder any more (or can’t be reached).")
        got = v.get("_store")
        if not got or got[0] != stamp:
            got = v["_store"] = (stamp, team.read_copy(v["flight"], path))
        return got[1]

    def team_copies(self, p, fid: str) -> list[dict]:
        """The analysts' copies of one flight in the team folder: who, which round, their status and when copied."""
        t = team.Team.of(p)
        ov = {a["id"]: a for a in team.overview(p, t)["assignments"]}
        return [{"assignment": a["id"], "analyst": a["analyst"], "round": a["round"], "type": a["type"], "path": str(f),
                 "status": ov[a["id"]]["status"], "synced_at": ov[a["id"]]["synced_at"]}
                for a, f in team.team_parts(p, t) if a["flight"] == fid and a["id"] in ov]

    async def team_view(self, req):
        """The lead: look at an analyst's copied annotations of a flight (read only), or at your own again. GET lists them."""
        p, t = self._lead()
        if req.method == "GET":
            fid = req.query.get("flight", "")
            got = await self.run(self.team_copies, p, fid)
            return reply({"copies": [{k: v for k, v in c.items() if k != "path"} for c in got],
                          "viewing": (self.viewing.get(fid) or {}).get("assignment")})
        b = await req.json()
        fid = b["flight"]
        if not b.get("assignment"):
            self.viewing.pop(fid, None)
        else:
            c = next((x for x in await self.run(self.team_copies, p, fid) if x["assignment"] == b["assignment"]), None)
            if not c:
                raise ProjectError("That analyst hasn’t copied this flight to the team folder yet.")
            self.viewing[fid] = {**c, "flight": fid}
        return await self.changed()

    def too_old(self, p) -> str | None:
        """The version a team needs, when this one is older (an analyst can then look, not annotate)."""
        need = (self.team_note or {}).get("min_version")
        return need if need and team.version_tuple(__version__) < team.version_tuple(need) else None

    def team_state(self, p) -> dict | None:
        t = p.team
        if not t:
            return None
        here = team.folders().get(t["id"])
        out = {**t, "folder": here, "folder_there": bool(here) and team.Team(Path(here)).there}
        if p.analyst:
            out.update(sync=self.sync.summary() if self.sync else None, too_old=self.too_old(p), offline=(self.team_note or {}).get("offline"),
                       rounds=p.rounds)
        return out

    async def sync_now(self, p, force=None):
        if self.sync and p is self.project:
            await self.run(self.sync.run, force)

    def _later_sync(self):
        p = self.project
        if p and p.analyst and self.sync:
            asyncio.get_running_loop().run_in_executor(self.work, self.sync.run)

    async def sync_timer(self, app):
        """While an analyst works, changes go to the team folder every few minutes."""
        async def loop():
            while True:
                await asyncio.sleep(30)
                p, s = self.project, self.sync
                if not (p and p.analyst and s):
                    continue
                try:
                    last = s.state.get("last_sync")
                    age = (datetime.now(timezone.utc) - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() if last else 1e9
                    if age >= team.SYNC_EVERY_S and await self.run(s.dirty):
                        await self.run(s.run)
                except Exception:
                    log.exception("copying to the team folder")
        task = asyncio.get_running_loop().create_task(loop())

        async def stop(_):
            task.cancel()
        app.on_cleanup.append(stop)

    async def team_get(self, req):
        """Project › Team: the lead's overview, an analyst's assignments, or nothing (working alone)."""
        p = self.need()
        if not p.team:
            return reply({"role": None})
        st = self.team_state(p)
        if not st["folder_there"]:
            return reply({**st, "missing": True})
        if p.analyst:
            return reply({**st, "types": team.TYPES, "assignments": await self.run(team.my_assignments, p)})
        got = await self.run(team.overview, p, team.Team.of(p))
        return reply({**st, **got})

    async def team_share(self, req):
        p = self.need()
        b = await req.json()
        await self.run(team.share, p, Path(str(b.get("folder") or "")).expanduser(), config.settings().get("annotator", ""))
        return await self.changed()

    async def team_locate(self, req):
        """Where the team folder is on this computer (it can be another path on each)."""
        p = self.need()
        f = Path(str((await req.json()).get("folder") or "")).expanduser()
        info = await self.run(team.Team(f).info)
        if info["id"] != (p.team or {}).get("id"):
            raise ProjectError("That's another team's folder.")
        await self.run(team.set_folder, info["id"], f)
        if p.analyst:
            self.team_note = await self.run(team.refresh, p)
        return await self.changed()

    def _lead(self):
        p = self.need()
        if (p.team or {}).get("role") != "lead":
            raise ProjectError("Only the team's lead does that.")
        return p, team.Team.of(p)

    async def team_analysts(self, req):
        p, t = self._lead()
        await self.run(team.set_analysts, p, t, (await req.json()).get("names", []))
        return reply({"ok": True})

    async def team_publish(self, req):
        p, t = self._lead()
        got = await self.run(team.publish, p, t, (await req.json()).get("flights", []))
        return reply({**got, "state": await self.run(self.state, WANT.get())})

    async def team_assign(self, req):
        p, t = self._lead()
        b = await req.json()
        for fid in b.get("flights") or [b.get("flight")]:
            for who in b.get("analysts") or [b.get("analyst")]:
                await self.run(team.assign, p, t, fid, who, b.get("type", "all"), b.get("notes", ""))
        return reply({"ok": True})

    async def team_assignment(self, req):
        p, t = self._lead()
        await self.run(team.change_assignment, t, req.match_info["aid"], None if req.method == "DELETE" else await req.json())
        return reply({"ok": True})

    async def team_peek(self, req):
        return reply(await self.run(team.peek, Path(req.query.get("folder", "")).expanduser()))

    async def team_join(self, req):
        if self.project:
            raise ProjectError("Close the project open first (Project › Current › Close project), then join the team.")
        b = await req.json()
        root = Path(str(b.get("data_root") or "")).expanduser()
        if not str(b.get("data_root") or "").strip() or not root.is_absolute():
            raise ProjectError("Choose your data folder: where your copy of the videos and logs is.")
        p = await self.run(team.join, Path(str(b.get("folder") or "")).expanduser(), str(b.get("name") or ""), root)
        await self.run(self._open, p)
        await self.run(config.save_settings, {"last_data_root": str(root), "last_project": str(p.folder)})
        return await self.changed()

    async def team_sync(self, req):
        p = self.need()
        if not (p.analyst and self.sync):
            raise ProjectError("Only an analyst's work is copied to the team folder.")
        b = await req.json()
        if b.get("use") == "other":
            await self.run(self.sync.use_other, b["key"])
        await self.sync_now(p, [b["key"]] if b.get("use") == "mine" else None)
        return await self.changed()

    async def team_round(self, req):
        """An analyst opens one round of a flight (its own annotations)."""
        p = self.need()
        b = await req.json()
        if b["flight"] not in {f["id"] for f in p.data["flights"]}:
            raise ProjectError("That flight hasn't been published to you.")
        p.rounds[b["flight"]] = max(1, int(b.get("round") or 1))
        return await self.changed()

    def team_project_parts(self, p) -> list[dict]:
        """Every analyst's copied annotations, worked out as in Metrics › Project (one row per flight, analyst and round)."""
        cache = self.__dict__.setdefault("_tpm", {})
        out = []
        for a, f in team.team_parts(p, team.Team.of(p)):
            rec = next((x for x in p.data["flights"] if x["id"] == a["flight"]), None)
            if not rec:
                continue
            key = (f.stat().st_mtime_ns, review.fingerprint(rec), json.dumps(p.data["template"], sort_keys=True), a["type"])
            extra = {"analyst": a["analyst"], "round": a["round"], "assignment": team.TYPES.get(a["type"], a["type"])}
            got = cache.get(str(f))
            if not got or got[0] != key:
                try:
                    part = projectmetrics.one_flight(p.flight(a["flight"]), team.read_copy(a["flight"], f), p.data["template"], extra)
                except Exception as e:
                    log.exception("team metrics of %s", f)
                    part = {"row": {"flight": rec["name"], "flight_id": rec["id"], **extra, "problem": str(e)}, "measurements": []}
                got = cache[str(f)] = (key, part)
            out.append(got[1])
        return out

    async def team_export(self, req):
        """Every analyst's annotations in one set of tables: a row per annotation, with the flight, analyst and round, and
        the EGNO beside each animal's field ID (field IDs are each analyst's own; the EGNO is what joins them)."""
        p, t = self._lead()
        b = await req.json()
        if b.get("ask"):
            try:
                got = await self.run(native.choose_folder, b.get("start"), "Save the team's tables in")
            except native.Unavailable:
                return reply({"unavailable": True})
            if not got:
                return reply({"cancelled": True})
            b["folder"] = got
        base = save_folder(b.get("folder"))

        def make():
            from . import export as ex
            stamp = time.strftime("%Y%m%d-%H%M%S")
            name = f"{branding.SLUG}_{re.sub(r'[^A-Za-z0-9_-]+', '_', p.data['name'])}_team_{stamp}"
            dest, n = base / name, 2
            while dest.exists():
                dest, n = base / f"{name}_{n}", n + 1
            dest.mkdir()
            tmpl = p.data["template"]
            head = ["flight", "flight_id", "analyst", "round", "assignment", "status"]
            tables = {"follows": [], "steps": [], "behaviors": [], "measurements": []}
            pcts = [round(x * 100, 3) for x in annotations.stations(tmpl["measure"]["width_step_pct"])]
            cols = {"follows": metrics.FOLLOW_COLUMNS, "steps": metrics.STEP_COLUMNS, "behaviors": metrics.BEHAVIOR_COLUMNS,
                    "measurements": ex.MEASURE_COLUMNS + [f"width_{q:g}pct_m" for q in pcts]}
            worst = tmpl["measure"].get("exclude_grade")
            problems, marks = [], []
            for a, f in team.team_parts(p, t):
                rec = next((x for x in p.data["flights"] if x["id"] == a["flight"]), None)
                if not rec:
                    continue
                try:
                    F, s = p.flight(a["flight"]), team.read_copy(a["flight"], f)
                    animals, rows, behs, meas = self._worked(p, F, s)
                    egno = {x["label"]: projectmetrics.egno(x) for x in s.data["animals"]}
                    catalog = {x["id"]: x.get("catalog", "") for x in s.data["animals"]}
                    pre = [rec["name"], rec["id"], a["analyst"], a["round"], team.TYPES.get(a["type"], a["type"]), s.status()["name"]]
                    got = {"steps": metrics.step_csv(rows), "behaviors": metrics.behavior_csv(F, behs),
                           "follows": metrics.follow_csv(metrics.summaries(F, s, tmpl, rows, behs, animals)),
                           "measurements": [ex.measure_row(F, m, tmpl, animals, catalog, "", "", worst, pcts) for m in meas]}
                    for k, rs in got.items():
                        i = cols[k].index("animal")
                        tables[k] += [pre + list(r[:i + 1]) + [egno.get(r[i], "")] + list(r[i + 1:]) for r in rs]
                    marks += [pre + r for r in markup.rows(F, markup.compute_all(F, s), tmpl, {x["id"]: x for x in s.data["animals"]},
                                                          lambda u, F=F: metrics.when(u, F.local_h))]
                except Exception as e:
                    log.exception("team export of %s", f)
                    problems.append(f"{rec['name']} ({a['analyst']}, round {a['round']}): {e}")
            for k, rs in tables.items():
                i = cols[k].index("animal")
                out = io.StringIO()
                w = csv.writer(out, lineterminator="\n")
                w.writerow(head + cols[k][:i + 1] + ["egno"] + cols[k][i + 1:])
                w.writerows(rs)
                config.write_text(dest / f"{k}.csv", out.getvalue())
            out = io.StringIO()
            w = csv.writer(out, lineterminator="\n")
            w.writerow(head + markup.COLUMNS)
            w.writerows(marks)
            config.write_text(dest / "markup.csv", out.getvalue())
            summ = projectmetrics.combine(self.team_project_parts(p))
            for k in ("flights", "individuals"):
                config.write_text(dest / f"{k}.csv", projectmetrics.csv_text(summ[k]))
            ov = team.overview(p, t)
            config.write_text(dest / "assignments.csv", projectmetrics.csv_text(
                [{"flight": a["flight_name"], "flight_id": a["flight"], "analyst": a["analyst"], "round": a["round"],
                  "assignment": team.TYPES.get(a["type"], a["type"]), "status": a["status"]["name"], "marked_by": a["status"].get("by", ""),
                  "copied_at": a["synced_at"], "notes": a["notes"]} for a in ov["assignments"]]))
            config.write_text(dest / "README.txt", "\n".join([
                f"{branding.NAME} {__version__}: the annotations of the team {ov['info']['name']}, as copied to the team folder by {time.strftime('%Y-%m-%d %H:%M')}.",
                "Each row names its flight, analyst and round. Field IDs (animal) are each analyst's own labels within a flight;",
                "the EGNO (catalog ID) is what joins the same individual across analysts and flights.",
                "", "Files: assignments.csv, flights.csv (one row per flight, analyst and round), individuals.csv (per EGNO),",
                "follows.csv, steps.csv, behaviors.csv, measurements.csv, markup.csv. Times are UTC; units are SI.",
                *(["", "Couldn't be worked out:"] + problems if problems else [])]) + "\n")
            return dest, problems
        dest, problems = await self.run(make)
        self.last_export = str(dest)
        return reply({"path": str(dest), "problems": problems})

    def build(self) -> web.Application:
        @web.middleware
        async def team_guard(req, handler):
            """An analyst doesn't change setup; with too old a version, they can look but not annotate. Opening another
            flight is a moment to copy the last one's changes to the team folder."""
            p = self.project
            if p and p.analyst and req.path.startswith("/api/"):
                if req.method not in ("GET", "HEAD"):
                    if SETUP.match(req.path):
                        raise ProjectError("In a team, only the lead changes the flights, their setup and the annotation definitions.")
                    need = self.too_old(p)
                    if need and (EDITS.match(req.path) or MARKUPS.match(req.path) or req.path.endswith("/status")):
                        raise ProjectError(f"This team works with {branding.NAME} {need} or newer. Update it (Settings › About) to annotate; you can still look.")
                want = req.headers.get("X-Flight")
                if want and want != self.seen_flight:
                    if self.seen_flight:
                        self._later_sync()
                    self.seen_flight = want
            return await handler(req)

        a = web.Application(middlewares=[guard, team_guard], client_max_size=64 << 20)      # a frame's drawing can be a few MB
        a.on_startup.append(self.sync_timer)
        r = a.router

        async def home(req):
            return web.Response(text=(WEB / "index.html").read_text(encoding="utf-8").replace("{{NAME}}", branding.NAME), content_type="text/html")

        async def alive(req):
            return reply({"slug": branding.SLUG, "version": __version__})
        r.add_get("/", home)
        r.add_static("/static", WEB)
        for m, path, h in (("GET", "alive", alive), ("GET", "{which:guide|changelog}", self.doc), ("GET", "state", self.get_state), ("GET", "fs", self.fs), ("POST", "fs/folder", self.mkdir), ("POST", "pick/folder", self.pick_folder), ("POST", "diagnostics", self.diagnostics), ("POST", "updates/check", self.check_updates), ("POST", "project/new", self.new),
                           ("POST", "project/open", self.open), ("POST", "project/close", self.close), ("POST", "project/remove", self.remove_project), ("PATCH", "project", self.rename), ("POST", "log", self.page_log), ("POST", "project/relocate", self.relocate),
                           ("POST", "scan", self.scan), ("GET", "scan", self.scan_progress), ("GET", "flight/{id}/files", self.files),
                           ("DELETE", "flight/{id}/clips/{cid}", self.remove_clip), ("POST", "flight/{id}/reload", self.reload_flight),
                           ("GET", "flight/{id}/rematch", self.rematch),
                           ("PUT", "project/ignored", self.ignored), ("POST", "flights", self.add), ("PATCH", "flight/{id}", self.patch),
                           ("DELETE", "flight/{id}", self.remove), ("GET", "flight/{id}/series", self.series),
                           ("GET", "flight/{id}/frames.csv", self.table), ("POST", "flight/{id}/frames.csv", self.table),
                           ("POST", "flight/{id}/motion", self.motion), ("DELETE", "flight/{id}/motion", self.unmotion),
                           ("POST", "flight/{id}/horizon", self.horizon_mark), ("DELETE", "flight/{id}/horizon", self.horizon_mark),
                           ("DELETE", "flight/{id}/horizon/{i}", self.horizon_mark),
                           ("POST", "flight/{id}/thermal-align", self.thermal_align), ("DELETE", "flight/{id}/thermal-align", self.thermal_align),
                           ("DELETE", "flight/{id}/thermal-align/{i}", self.thermal_align), ("POST", "flight/{id}/thermal-align/copy", self.thermal_align), ("GET", "clip/{id}/index", self.index),
                           ("GET", "clip/{id}/frame.jpg", self.frame), ("GET", "clip/{id}/frame.png", self.frame), ("GET", "clip/{id}/step", self.step), ("GET", "clip/{id}/video", self.video),
                           ("POST", "clip/{id}/proxy", self.proxy), ("GET", "clip/{id}/pose", self.pose), ("POST", "clip/{id}/locate", self.locate),
                           ("POST", "clip/{id}/anchor", self.anchor), ("DELETE", "clip/{id}/anchor", self.unanchor),
                           ("GET", "flight/{id}/annotations", self.ann_list), ("POST", "flight/{id}/status", self.flight_status), ("GET", "flight/{id}/readiness", self.readiness), ("POST", "flight/{id}/review", self.mark_reviewed), ("POST", "flight/{id}/animals", self.animal_add),
                           ("PATCH", "flight/{id}/animals/{aid}", self.animal_patch), ("DELETE", "flight/{id}/animals/{aid}", self.animal_delete),
                           ("POST", "flight/{id}/follows", self.follow_add),
                           ("PATCH", "flight/{id}/follows/{wid}", self.follow_patch), ("DELETE", "flight/{id}/follows/{wid}", self.follow_delete),
                           ("PUT", "flight/{id}/follows/{wid}/steps/{k}", self.step_put),
                           ("DELETE", "flight/{id}/follows/{wid}/steps/{k}", self.step_delete),
                           ("GET", "flight/{id}/follows/{wid}/propose", self.propose),
                           ("POST", "flight/{id}/behaviors", self.behavior_add), ("PATCH", "flight/{id}/behaviors/{bid}", self.behavior_patch),
                           ("DELETE", "flight/{id}/behaviors/{bid}", self.behavior_delete),
                           ("POST", "flight/{id}/measurements", self.measurement_add), ("PATCH", "flight/{id}/measurements/{mid}", self.measurement_patch),
                           ("DELETE", "flight/{id}/measurements/{mid}", self.measurement_delete),
                           ("POST", "flight/{id}/markups", self.markup_add), ("PATCH", "flight/{id}/markups/{mid}", self.markup_patch),
                           ("DELETE", "flight/{id}/markups/{mid}", self.markup_delete),
                           ("POST", "flight/{id}/markups/{mid}/saves", self.markup_save), ("PUT", "flight/{id}/labels", self.label_put), ("GET", "project/markups", self.project_markups),
                           ("GET", "flight/{id}/meta", self.flight_meta_get), ("PUT", "project/flight-list", self.flight_list_set),
                           ("GET", "project/flight-lists", self.flight_list_find), ("POST", "project/flight-lists", self.flight_list_find),
                           ("GET", "flight/{id}/metrics", self.metrics), ("POST", "flight/{id}/export", self.export),
                           ("POST", "clip/{id}/still", self.still), ("POST", "flight/{id}/clip", self.clip_start),
                           ("POST", "job/{job}/overlay", self.clip_overlay), ("POST", "job/{job}/go", self.clip_go),
                           ("GET", "job/{job}", self.clip_status), ("DELETE", "job/{job}", self.clip_stop),
                           *[(m, f"flight/{{id}}/{t}.csv", self.table_csv) for t in ("steps", "follows", "behaviors", "measurements", "widths", "vessel", "markup", "all")
                             for m in ("GET", "POST")],
                           ("PUT", "project/template", self.template), ("PUT", "settings", self.set_settings),
                           ("GET", "about", self.about), ("GET", "project/metrics", self.project_metrics),
                           *[(m, "project/metrics/{which}.csv", self.project_metrics_csv) for m in ("GET", "POST")], ("POST", "reveal", self.reveal), ("POST", "cache/clear", self.clear_cache), ("POST", "project/prepare", self.prepare), *[(m, "project/motion", self.project_motion) for m in ("GET", "POST", "DELETE")],
                           ("GET", "team", self.team_get), ("POST", "team/share", self.team_share), ("POST", "team/locate", self.team_locate),
                           ("PUT", "team/analysts", self.team_analysts), ("POST", "team/publish", self.team_publish),
                           ("POST", "team/assignments", self.team_assign), ("PATCH", "team/assignments/{aid}", self.team_assignment),
                           ("DELETE", "team/assignments/{aid}", self.team_assignment), ("GET", "team/peek", self.team_peek),
                           ("POST", "team/join", self.team_join), ("POST", "team/sync", self.team_sync), ("POST", "team/round", self.team_round),
                           ("POST", "team/export", self.team_export),
                           ("GET", "team/view", self.team_view), ("POST", "team/view", self.team_view), ("GET", "project/prepare", self.prepare_count), ("DELETE", "project/prepare", self.prepare_stop)):
            r.add_route(m, "/api/" + path, h)

        async def bye(_):
            self.stop.set()
            self.frames.clear()
            self.work.shutdown(wait=False, cancel_futures=True)
            self.encoder.shutdown(wait=False, cancel_futures=True)
            self.analysis.shutdown(wait=False, cancel_futures=True)
            self.exporter.shutdown(wait=False, cancel_futures=True)
            for j in self.jobs.values():
                if isinstance(j.get("stop"), threading.Event):
                    j["stop"].set()
        a.on_cleanup.append(bye)
        return a
