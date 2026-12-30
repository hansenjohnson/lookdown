"""The local web server. It answers only this computer."""
from __future__ import annotations

import asyncio
import contextvars
import csv
import io
import json
import logging
import math
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web

from . import __version__, annotations, assist, branding, clips, config, diag, measure, media, metrics, motion, native, timesync, vessel
from .annotations import AnnotationError
from .flight import PLATFORMS
from .importers import ImportProblem
from .project import Project, ProjectError, list_folder, list_projects, make_folder

log = logging.getLogger("app.server")
WEB = Path(__file__).parent / "web"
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
               "notices": list(config.NOTICES),
               "platforms": {k: {x: v[x] for x in ("name", "camera", "camera_note", "heading_ref", "heading_note")} for k, v in PLATFORMS.items()},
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
                clips = [{**c, "missing": not p.path(c["path"]).is_file(), "play": self.play_state(p, c)} for c in f["clips"]]
                job = self.jobs.get("motion:" + f["id"])
                fl.append({**f, "clips": clips, "resolved": s, "start_utc": p.rough_start(f), "motion_job": job and {k: job[k] for k in ("progress", "error", "clip") if k in job}})
            out["project"] = {"name": p.data["name"], "template": p.data["template"], "folder": str(p.folder),
                              "data_root": str(p.root) if p.has_root else None, "root_missing": not p.root.is_dir(), "flights": fl, "ignored": p.data.get("ignored", [])}
        return out

    def play_source(self, p: Project, c: dict) -> Path | None:
        """What the browser plays: the drone's own small copy, the original if it's small, or our copy."""
        if c.get("proxy") and p.path(c["proxy"]).is_file():
            return p.path(c["proxy"])
        src = p.path(c["path"])
        if not src.is_file():
            return None
        if c["media"]["codec"] in media.PLAYS_IN_BROWSER and c["media"]["width"] <= 1920 and "10" not in c["media"]["pix_fmt"]:
            return src
        made = media.proxy_path(src)
        return made if made.is_file() else None

    def play_state(self, p, c) -> dict:
        if self.play_source(p, c):
            return {"ready": True}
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
        self.stop.set()
        self.stop = threading.Event()
        self.jobs.clear()
        self.frames.clear()
        self.project = p

    async def new(self, req):
        """A new project, kept in the projects folder: a name and the data folder are all it needs."""
        b = await req.json()
        root = Path(str(b.get("data_root") or "")).expanduser()
        if not str(b.get("data_root") or "").strip() or not root.is_absolute():
            raise ProjectError("Choose the data folder: where the videos and logs are.")
        self._open(await self.run(Project.new, b.get("name", ""), root))
        # offered again next time on this computer
        await self.run(config.save_settings, {"last_data_root": str(root), "last_project": str(self.project.folder)})
        return await self.changed()

    async def open(self, req):
        p = await self.run(Project.load, Path((await req.json())["folder"]).expanduser())
        self._open(p)
        await self.run(config.save_settings, {"last_project": str(p.folder)})
        return await self.changed()

    async def close(self, req):
        self._open(None)
        await self.run(config.save_settings, {"last_project": None})
        return await self.changed()

    async def rename(self, req):
        await self.run(self.need().rename, (await req.json()).get("name", ""))
        return await self.changed()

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
        return reply(await self.run(self.need().rematch, req.match_info["id"]))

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
            f, out = p.flight(fid), io.StringIO()
            w = csv.writer(out, lineterminator="\n")
            w.writerow(["utc", "local_time", "utc_sigma_s", "log_utc_sigma_s", "flight", "clip", "video_file", "frame", "media_s", "drone_lat", "drone_lon", "camera_height_m",
                        "height_source", "camera_heading_true_deg", "camera_pitch_deg", "camera_roll_deg", "cm_per_px_center"])
            for c in f.rec["clips"]:
                s = f.sync["clips"][c["id"]]
                if s["utc0"] is None:
                    continue
                fps = c["media"]["fps"][0] / c["media"]["fps"][1]
                k = math.ceil(s["utc0"] / step)
                while k * step < s["utc0"] + c["media"]["duration"]:
                    m = k * step - s["utc0"]
                    x = f.pose(c, m)
                    when = datetime.fromtimestamp(round(k * step, 3), timezone.utc)
                    row = [when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
                           (when + timedelta(hours=f.rec["tz_h"])).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                           round(s["sigma_s"], 2), round(f.sync["log"]["sigma_s"], 2) if f.log else "",
                           f.rec["name"], c["name"], c["path"], int(m * fps + 1e-3), round(m, 3)]
                    if x["position"]:
                        row += [f"{x['lat']:.7f}", f"{x['lon']:.7f}", round(x["height"], 2), f.height_source, round(x["heading"], 1),
                                round(x["pitch"], 1), round(x["roll"], 1), "" if x["cm_per_px"] is None else round(x["cm_per_px"], 3)]
                    else:
                        row += [""] * 8
                    w.writerow(row)
                    k += 1
            return f.rec["name"], out.getvalue()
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
        r = web.FileResponse(src, chunk_size=1 << 20)
        r.content_type = "video/mp4"
        return r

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
        fid = req.match_info["id"]
        f = p.flight(fid)
        key = "motion:" + fid
        if key in self.jobs and not self.jobs[key].get("error"):
            return await self.changed()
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
        job = self.jobs[key] = {"progress": 0.0, "clip": todo[0][0]["name"]}
        stop, total = self.stop, sum(c["media"]["duration"] for c, _, _ in todo)

        def work():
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
        """The GPS clock filmed in this clip read `reading` at media time `t`."""
        p, f, c = self._clip(req)
        b = await req.json()

        def set_it():
            start, _ = f.camera_start(c)
            if start is None:
                raise ProjectError("This clip has no creation time or SRT, so the date isn't known.")
            t = float(b["t"])
            try:
                utc, tz = timesync.read_clock(str(b["reading"]), start + t, f.rec["tz_h"])
            except ValueError as e:
                raise ProjectError(str(e)) from None
            c["anchor"] = {"media_s": t, "utc": utc, "reading": str(b["reading"]).strip(), "tz_h": tz}
            p.save()
        await self.run(set_it)
        return await self.changed()

    async def unanchor(self, req):
        p, f, c = self._clip(req)
        c["anchor"] = None
        await self.run(p.save)
        return await self.changed()

    # ------------------------------------------------------------ annotations: animals, follows, steps, behaviors, measurements
    def _flight(self, req):
        p = self.need()
        fid = req.match_info["id"]
        return p, p.flight(fid), p.store(fid)

    def _clips(self, f):
        return {c["id"]: c for c in f.rec["clips"]}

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
                "measurements": measure.compute_all(f, s, t), "proposers": sorted(assist.PROPOSERS)}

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

    async def reveal(self, req):
        """Open one of the program's own folders in Finder, Explorer or the file manager. Only those folders."""
        which = (await req.json()).get("which")
        info = self.about_info()
        path = {"project": info["project_dir"], "data": info["data_dir"], "settings": info["settings_dir"], "cache": info["cache_dir"],
                "export": getattr(self, "last_export", None), "projects": str(config.projects_dir()), "logs": str(config.log_dir())}.get(which)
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

    async def table_csv(self, req):
        """steps, follows, behaviors, surfacings, measurements, widths, vessel or all: in UTC and SI units."""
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
            elif which in ("follows", "surfacings"):
                sums = metrics.summaries(f, s, t, rows, behs, animals)
                w.writerow(metrics.FOLLOW_COLUMNS if which == "follows" else metrics.RUN_COLUMNS)
                w.writerows(metrics.follow_csv(sums) if which == "follows" else metrics.run_csv(sums))
            elif which == "measurements":
                worst = t["measure"].get("exclude_grade")
                pcts = [round(x * 100, 3) for x in annotations.stations(t["measure"]["width_step_pct"])]
                catalog = {a["id"]: a.get("catalog", "") for a in s.data["animals"]}
                w.writerow(ex.MEASURE_COLUMNS + [f"width_{q:g}pct_m" for q in pcts])
                w.writerows(ex.measure_row(f, m, t, animals, catalog, "", "", worst, pcts) for m in meas)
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

        def go():
            out = ex.export(p, f, s, ex.frames_of(p, self.frames), parent=dest)
            self.last_export = str(out)
            return {"folder": str(out), "measurements": len(s.measurements), "follows": len(s.follows)}
        got = await self.run(go)
        if b.get("open", True):
            try:
                open_folder(got["folder"])
            except Exception:
                pass
        return reply(got)

    def build(self) -> web.Application:
        a = web.Application(middlewares=[guard], client_max_size=64 << 20)      # a frame's drawing can be a few MB
        r = a.router

        async def home(req):
            return web.Response(text=(WEB / "index.html").read_text(encoding="utf-8").replace("{{NAME}}", branding.NAME), content_type="text/html")

        async def alive(req):
            return reply({"slug": branding.SLUG, "version": __version__})
        r.add_get("/", home)
        r.add_static("/static", WEB)
        for m, path, h in (("GET", "alive", alive), ("GET", "{which:guide|changelog}", self.doc), ("GET", "state", self.get_state), ("GET", "fs", self.fs), ("POST", "fs/folder", self.mkdir), ("POST", "pick/folder", self.pick_folder), ("POST", "diagnostics", self.diagnostics), ("POST", "project/new", self.new),
                           ("POST", "project/open", self.open), ("POST", "project/close", self.close), ("PATCH", "project", self.rename), ("POST", "log", self.page_log), ("POST", "project/relocate", self.relocate),
                           ("POST", "scan", self.scan), ("GET", "scan", self.scan_progress), ("GET", "flight/{id}/files", self.files),
                           ("DELETE", "flight/{id}/clips/{cid}", self.remove_clip), ("POST", "flight/{id}/reload", self.reload_flight),
                           ("GET", "flight/{id}/rematch", self.rematch),
                           ("PUT", "project/ignored", self.ignored), ("POST", "flights", self.add), ("PATCH", "flight/{id}", self.patch),
                           ("DELETE", "flight/{id}", self.remove), ("GET", "flight/{id}/series", self.series),
                           ("GET", "flight/{id}/frames.csv", self.table), ("POST", "flight/{id}/frames.csv", self.table),
                           ("POST", "flight/{id}/motion", self.motion), ("DELETE", "flight/{id}/motion", self.unmotion), ("GET", "clip/{id}/index", self.index),
                           ("GET", "clip/{id}/frame.jpg", self.frame), ("GET", "clip/{id}/frame.png", self.frame), ("GET", "clip/{id}/step", self.step), ("GET", "clip/{id}/video", self.video),
                           ("POST", "clip/{id}/proxy", self.proxy), ("GET", "clip/{id}/pose", self.pose), ("POST", "clip/{id}/locate", self.locate),
                           ("POST", "clip/{id}/anchor", self.anchor), ("DELETE", "clip/{id}/anchor", self.unanchor),
                           ("GET", "flight/{id}/annotations", self.ann_list), ("POST", "flight/{id}/animals", self.animal_add),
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
                           ("GET", "flight/{id}/metrics", self.metrics), ("POST", "flight/{id}/export", self.export),
                           ("POST", "clip/{id}/still", self.still), ("POST", "flight/{id}/clip", self.clip_start),
                           ("POST", "job/{job}/overlay", self.clip_overlay), ("POST", "job/{job}/go", self.clip_go),
                           ("GET", "job/{job}", self.clip_status), ("DELETE", "job/{job}", self.clip_stop),
                           *[(m, f"flight/{{id}}/{t}.csv", self.table_csv) for t in ("steps", "follows", "behaviors", "surfacings", "measurements", "widths", "vessel", "all")
                             for m in ("GET", "POST")],
                           ("PUT", "project/template", self.template), ("PUT", "settings", self.set_settings),
                           ("GET", "about", self.about), ("POST", "reveal", self.reveal), ("POST", "cache/clear", self.clear_cache)):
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
