"""Shared set-up for the browser walkthroughs: test data, a fresh program, a browser, and checks.

Each walkthrough is a script that drives the program in a real browser (Playwright) and checks what it shows. They need
the example data (videos, logs, the vessel's track), which is too large for the repository: set LOOKDOWN_TEST_DATA to its
folder (by default, test_data beside the repository's files). A small data folder of links to some of it is made for the run.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("LOOKDOWN_TEST_DATA") or ROOT / "test_data")
WORK = Path(os.environ.get("LOOKDOWN_UI_WORK") or Path(tempfile.gettempdir()) / "lookdown-ui")
PORT = int(os.environ.get("LOOKDOWN_UI_PORT", "8771"))
URL = f"http://127.0.0.1:{PORT}/"
SHOTS = WORK / "screenshots"
SAVED = WORK / "saved"

# what the walkthroughs use from the example data: flight 1B (one clip, its SRT and LRF), flight 1P (two clips), the flight
# logs, the lidar log and the vessel's tracks
SUBSET = ["2026-08-14-NEA-DR/1B/DJI_0478.MP4", "2026-08-14-NEA-DR/1B/DJI_0478.SRT", "2026-08-14-NEA-DR/1B/DJI_0478.LRF",
          "2026-07-04-NEA-DR/1P/DJI_0454.MOV", "2026-07-04-NEA-DR/1P/DJI_0455.MOV",
          "flight_records/Aug-14th-2026-05-42PM-Flight-Airdata.csv", "flight_records/Jul-4th-2026-08-50AM-Flight-Airdata.csv",
          "lidar/2026-07-04/LOG_0000.CSV", "effort/2026-08-14-CWI-NEA.csv", "effort/2026-07-04-CWI-NEA.csv",
          # flight 1T, a Mavic 3TA: one recording's wide (_V), thermal (_T) and split-screen (_S) videos, their log and vessel track
          *[f"2026-08-13-NEA-DR/1T/DCIM/DJI_202608131312_001/DJI_20260813132003_0005_{s}.{x}" for s in "VTS" for x in ("MP4", "SRT")],
          "flight_records/Aug-13th-2026-02-14PM-Flight-Airdata.csv", "effort/2026-08-13-CWI-NEA.csv"]
FAILS: list[str] = []


def data_folder() -> Path:
    """The data folder for the walkthroughs: links (or copies, where links can't be made) to SUBSET."""
    d = WORK / "data"
    if d.exists():
        return d
    missing = [p for p in SUBSET if not (DATA / p).exists()]
    if missing:
        sys.exit(f"The example data isn't in {DATA} (missing {missing[0]}). Set LOOKDOWN_TEST_DATA to its folder.")
    for p in SUBSET:
        (d / p).parent.mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(DATA / p, d / p)
        except OSError:
            shutil.copy2(DATA / p, d / p)
    return d


def fresh() -> None:
    """A clean start: no settings, projects or saved files from an earlier run (the data folder is kept)."""
    stop()
    for p in (WORK / "settings", SAVED, SHOTS):
        shutil.rmtree(p, ignore_errors=True)
    SAVED.mkdir(parents=True, exist_ok=True)
    SHOTS.mkdir(parents=True, exist_ok=True)


def outdir(name: str) -> Path:
    """An empty folder for one walkthrough's saved files."""
    d = SAVED / name
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    return d


def start(extra_env: dict | None = None) -> subprocess.Popen:
    """The program, with its own settings folder, the computer's dialogs turned off (the page's own picker is used)."""
    stop()
    # GitHub's latest release, a stand-in (About › Check for updates): a file, which urllib reads as it would the address
    gh = WORK / "github" / "releases"
    gh.mkdir(parents=True, exist_ok=True)
    (gh / "latest").write_text(json.dumps({"tag_name": "v99.0.0", "name": "v99.0.0 (a stand-in)", "published_at": "2027-01-01T00:00:00Z",
                                           "body": "## Changes\n\n- **Better** things.", "html_url": "https://example.com/release"}))
    env = {**os.environ, "APP_SETTINGS_DIR": str(WORK / "settings"), "APP_NATIVE_DIALOGS": "0", "APP_UPDATE_API": (WORK / "github").as_uri(),
           **(extra_env or {})}
    log = open(WORK / "server.log", "a")
    p = subprocess.Popen([sys.executable, "-m", "app", "--no-browser", "--port", str(PORT)], cwd=ROOT, env=env, stdout=log, stderr=log)
    (WORK / "server.pid").write_text(str(p.pid))
    for _ in range(100):
        try:
            with urllib.request.urlopen(URL + "api/alive", timeout=1) as r:
                if json.load(r).get("version"):
                    return p
        except OSError:
            time.sleep(0.2)
    sys.exit(f"The program didn't start: see {WORK / 'server.log'}")


def stop() -> None:
    f = WORK / "server.pid"
    if f.exists():
        try:
            os.kill(int(f.read_text()), 15)
            time.sleep(1)
        except (OSError, ValueError):
            pass
        f.unlink(missing_ok=True)


def check(ok, what: str, got=None) -> None:
    """A check: printed, and counted if it fails (the script then ends with an error)."""
    print(("  ok   " if ok else "  FAIL ") + what + ("" if ok or got is None else f": got {got!r}"))
    if not ok:
        FAILS.append(what)


def done() -> None:
    stop()
    if FAILS:
        print(f"{len(FAILS)} failed: " + "; ".join(FAILS))
        sys.exit(1)
    print("all passed")


class Page:
    """A browser page on the program, with the helpers every walkthrough uses."""
    SC = "(([x,y])=>{const v=__app.viewer.now(), r=__app.viewer.canvas.getBoundingClientRect(); return [r.left+v.x+x*v.s, r.top+v.y+y*v.s]})"

    def __init__(self, pg):
        self.pg, self.errors = pg, []
        pg.on("pageerror", lambda e: self.errors.append("page: " + str(e)))
        pg.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)

    def wait(self, ms=700):
        return self.pg.wait_for_timeout(ms)

    async def until(self, fn, s=30):
        """Wait (up to s seconds) for fn() to be true, as a file being written: its last value."""
        for _ in range(int(s * 2)):
            v = fn()
            if v:
                return v
            await self.wait(500)
        return fn()

    def js(self, code):
        return self.pg.evaluate(code)

    def top(self, name):
        return self.pg.click(f'#side-tabs button:text-is("{name}")')

    def sub(self, name):
        return self.pg.click(f'.subtabs button:text-is("{name}")')

    async def key(self, k, ms=500):
        await self.js("__app.viewer.canvas.focus()")
        await self.pg.keyboard.press(k)
        await self.wait(ms)

    async def at(self, p):
        """Where a point of the original frame (pixels) is on the screen."""
        return await self.pg.evaluate(self.SC, p)

    async def click_img(self, x, y, ms=600):
        """Click a place given in a 3840 x 2160 frame, scaled into the middle of the clip's own frame."""
        sz = await self.js("__app.viewer.size")
        x, y = x * sz[0] / 3840 * 0.8 + sz[0] * 0.1, y * sz[1] / 2160 * 0.8 + sz[1] * 0.05
        sx, sy = await self.at([x, y])
        await self.pg.mouse.click(sx, sy)
        await self.wait(ms)

    async def drag(self, p, dx, dy, ms=1200):
        sx, sy = await self.at(p)
        await self.pg.mouse.move(sx, sy)
        await self.pg.mouse.down()
        await self.pg.mouse.move(sx + dx, sy + dy, steps=5)
        await self.pg.mouse.up()
        await self.wait(ms)

    async def describe(self, category="Showcase"):
        """After the Export tab's Export current frame… or Export clip…: in Annotate › Markup, choose the markup's category
        and press Save markup and frame… (or clip…)."""
        await self.pg.wait_for_selector("#markup-describe")
        await self.pg.click(f'#markup-describe button.chipbtn:has-text("{category}")')
        await self.wait(200)
        await self.pg.click('#markup-describe button:has-text("Save markup and")')

    async def choose(self, folder):
        """Answer the page's own folder picker with a folder."""
        box = 'dialog [aria-label="Folder path"]'
        await self.pg.wait_for_selector(box)
        await self.wait(400)
        await self.pg.fill(box, str(folder))
        await self.pg.press(box, "Enter")
        await self.wait(500)
        await self.pg.click('dialog button:text-is("Use this folder")')

    async def toasts(self):
        return await self.js("[...document.querySelectorAll('.toast')].map(t=>t.textContent)")

    def shot(self, name, sel=None):
        return (self.pg.locator(sel).screenshot if sel else self.pg.screenshot)(path=str(SHOTS / f"{name}.png"))

    async def open_test_project(self, flight="2026-08-14-NEA-DR 1B"):
        """Open the project the first walkthrough made, and one of its flights."""
        await self.pg.goto(URL)
        await self.wait(1500)
        await self.js("fetch('/api/project/open',{method:'POST',headers:{'X-App':'1','Content-Type':'application/json'},"
                      f"body:JSON.stringify({{folder:{json.dumps(str(WORK / 'settings' / 'projects' / 'Test'))}}})}})")
        await self.pg.reload()
        await self.wait(3000)
        await self.flight(flight)

    async def flight(self, name):
        """Open a flight from Project › Current (the top bar has a menu of them too)."""
        if await self.js("__app.flight?.name") == name:
            return
        await self.top("Project"); await self.wait(300); await self.sub("Current"); await self.wait(300)
        await self.pg.click(f'table.flights tr:has-text("{name}")')
        await self.wait(3000)


async def browser(p):
    """Chromium from Playwright, or the browser CHROME points at."""
    exe = os.environ.get("CHROME")
    b = await p.chromium.launch(**({"executable_path": exe} if exe else {}))
    ctx = await b.new_context(viewport={"width": 1500, "height": 930})
    return b, Page(await ctx.new_page())


def run(main) -> None:
    asyncio.run(main())
    done()
