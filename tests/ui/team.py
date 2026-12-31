"""Working as a team, in the browser: the lead shares the main walkthrough's project, publishes a reviewed flight and
assigns it; an analyst joins, opens it from their flights, annotates, marks it complete and their work is copied to the
team folder; the lead sees it, in the Team page and Metrics › Project, and saves everyone's tables. Runs last: it leaves
the project shared."""
import json
import shutil

from playwright.async_api import async_playwright

import lib
from lib import check

FLIGHT = "2026-08-14-NEA-DR 1B"


async def main():
    shared, out = lib.WORK / "OneDrive", lib.outdir("team")
    shutil.rmtree(shared, ignore_errors=True)
    shared.mkdir()
    lib.start()
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        bad = []
        pg.on("response", lambda r: bad.append(r.url) if r.status >= 400 else None)

        async def call(path, body, method="POST", flight=None):
            return await js(f"fetch('/api/{path}',{{method:'{method}',headers:{{'X-App':'1','Content-Type':'application/json'{', ' + repr('X-Flight') + ':' + json.dumps(flight) if flight else ''}}},"
                            f"body:JSON.stringify({json.dumps(body)})}}).then(r=>r.json())")

        # a copy of the main walkthrough's project, so this can be run again
        test = lib.WORK / "settings" / "projects" / "Test"
        mine = lib.WORK / "settings" / "projects" / "Team test"
        shutil.rmtree(mine, ignore_errors=True)
        shutil.copytree(test, mine, ignore=shutil.ignore_patterns("cache", "team-sync.json"))
        d = json.loads((mine / "project.json").read_text())
        d.pop("team", None)
        for f in d["flights"]:
            f.pop("published", None)
        d.update(id="pteamtest", name="Team test")
        (mine / "project.json").write_text(json.dumps(d))
        for x in (lib.WORK / "settings" / "projects").iterdir():
            if x.name.startswith("Team test ("):
                shutil.rmtree(x)                        # the analyst's project from an earlier run
        await pg.goto(lib.URL); await P.wait(1500)
        await call("project/close", {})
        await call("project/open", {"folder": str(mine)})
        await call("project/relocate", {"data_root": str(lib.data_folder())})
        await pg.reload(); await P.wait(2500)
        P.errors.clear(); bad.clear()                  # the page as it was before (another project) asked for its frames as it closed
        await P.flight(FLIGHT)
        lead_folder = str(mine)
        await call("settings", {"annotator": "Lead"}, "PUT")
        # the flight reviewed, then the project shared
        await pg.click("#bar .readytag"); await P.wait(1500)
        check(await js("__app.page") == "review", "the readiness tag in the top bar opens Setup › Review")
        if await pg.locator('button:text-is("Mark reviewed")').count():
            await pg.click('button:text-is("Mark reviewed")'); await P.wait(1200)
        check("Ready to analyze" in await pg.locator("#bar .readytag").inner_text(), "the top bar says it's ready to analyze")
        await P.top("Project"); await P.sub("Team"); await P.wait(800)
        await pg.click('button:text-is("Share with a team…")')
        await P.choose(shared); await P.wait(2000)
        check((shared / "master" / "team.json").is_file(), "the team folder made in the shared folder")
        await pg.click('button:text-is("Change…")'); await P.wait(400)
        await pg.fill("dialog textarea", "Ana\nBen"); await pg.click('dialog button:text-is("Save")'); await P.wait(1200)
        await pg.wait_for_selector('#side-body td b:text-is("Ana")', timeout=5000)
        check(await pg.locator('#side-body td b:text-is("Ana")').count() == 1, "analysts listed")
        await pg.click('button:text-matches("^Publish 1 reviewed flight")'); await P.wait(1500)
        check(any("published" in t for t in await P.toasts()), "the reviewed flight published")
        await pg.click('button:text-is("Assign…")'); await P.wait(400)
        await pg.select_option('dialog [aria-label="Flights"]', label=FLIGHT)
        await pg.select_option('dialog [aria-label="Analysts"]', label="Ana")
        await pg.select_option('dialog [aria-label="What to annotate"]', label="Follows")
        await pg.fill('dialog [aria-label="Notes"]', "Pilot flight")
        await pg.click('dialog button:text-is("Assign")'); await P.wait(1500)
        row = pg.locator('#assignments tbody tr')
        check(await row.count() == 1 and "Not started" in await row.inner_text(), "the assignment listed, not started")
        await P.shot("team-lead", "#pane-side")
        # the analyst joins
        await call("project/close", {})
        await call("settings", {"annotator": "Ana"}, "PUT")
        await pg.reload(); await P.wait(2000)
        await P.top("Project"); await P.sub("Team"); await P.wait(600)
        check("null" not in await js("document.getElementById('side-body').innerText"), "the Join box, with nothing stray in it")
        await pg.click('#side-body .box button:text-is("Choose…")')
        await P.choose(shared); await P.wait(1200)
        await pg.select_option('[aria-label="Your name in the team"]', "Ana"); await P.wait(300)
        await pg.click('button:text-is("Join")'); await P.wait(3000)
        check(await js("__app.state.project?.team?.role") == "analyst", "joined as an analyst")
        await P.sub("Current"); await P.wait(1500)
        mine = pg.locator('#my-flights tbody tr')
        check(await mine.count() == 1 and "Pilot flight" in await mine.inner_text(), "Project › Current lists her flights")
        check(await pg.locator('button:text-is("Find flights…")').count() == 0, "no Find flights for an analyst")
        await mine.first.click(); await P.wait(4000)
        check(await js("__app.flight?.name") == FLIGHT, "her flight opened")
        await P.top("Setup"); await P.sub("Camera"); await P.wait(800)
        check(await pg.locator('#side-tabs button:has-text("Setup") svg.lock').count() == 1, "a padlock on Setup for an analyst")
        check(await pg.locator('#side-body .locknote').count() == 1 and await js("document.querySelector('[aria-label=\"Launch height above the water\"]').disabled"),
              "setup is the lead's: locked")
        check(not await js("document.querySelector('.unlocked select[aria-label=\"Calibration object\"]').disabled"), "calibration can still be measured")
        fid = await js("__app.fid")
        cid = await js("__app.flight.clips[0].id")
        r = await call(f"flight/{fid}/animals", {"label": "", "catalog": "3101"}, flight=fid)
        aid = r["animals"][0]["id"]
        await call(f"flight/{fid}/follows", {"animal": aid, "start": {"clip": cid, "frame": 1500, "media_s": 50}}, flight=fid)
        await P.top("Project"); await P.sub("Team"); await P.wait(1000)
        await pg.click('#sync-box button:text-is("Sync now")'); await P.wait(2000)
        check((await pg.locator("#bar .syncnote").inner_text()).startswith("Team: copied"), "the bar says when her work was copied")
        copy = shared / "analysts" / "Ana" / "annotations" / f"{fid}.json"
        check(copy.is_file() and json.loads(copy.read_text())["animals"][0]["catalog"] == "3101", "her annotations in her folder of the team folder")
        pg.on("dialog", lambda d: d.accept())
        await pg.select_option("#status-menu", "complete"); await P.wait(2500)
        st = json.loads((shared / "analysts" / "Ana" / "status.json").read_text())
        check(st["flights"][fid]["status"]["state"] == "complete", "marked complete: copied straight away")
        await P.shot("team-analyst")
        # the lead sees it
        await call("project/close", {})
        await call("settings", {"annotator": "Lead"}, "PUT")
        await call("project/open", {"folder": lead_folder})
        await pg.reload(); await P.wait(2500)
        await P.top("Project"); await P.sub("Team"); await P.wait(1500)
        check("Complete" in await pg.locator('#assignments tbody tr').inner_text(), "the lead sees it complete")
        await P.flight(FLIGHT); await P.wait(1500)
        await pg.wait_for_selector('#view-as:not([hidden])', timeout=8000)
        await pg.select_option('#view-as', label="Ana (complete)"); await P.wait(2500)
        check(await js("__app.flight.viewing?.analyst") == "Ana" and await js("__app.ann.animals[0]?.catalog") == "3101", "the lead sees Ana's annotations on the flight")
        await P.top("Annotate"); await P.sub("Follow"); await P.wait(600)
        check(await pg.locator('#side-body .note:has-text("read only")').count() == 1, "… said to be read only")
        await P.shot("team-view-as")
        await pg.select_option('#view-as', label="Your annotations"); await P.wait(2500)
        check(await js("__app.flight.viewing") is None, "back to the lead's own")
        await P.top("Project"); await P.sub("Team"); await P.wait(1200)
        await P.top("Project"); await P.sub("Summary"); await P.wait(1500)
        await pg.select_option('[aria-label="Whose annotations"]', "team"); await P.wait(2500)
        check(await pg.locator('#project-metrics tbody tr.pm-row:has-text("Ana")').count() == 1, "Metrics › Project: the team's")
        await pg.click('#project-metrics tbody tr.pm-row:has-text("Ana")'); await P.wait(800)
        det = await pg.locator('#project-metrics tr.pm-detail').inner_text() if await pg.locator('#project-metrics tr.pm-detail').count() else ""
        check("Follows" in det and "3101" in det and await js("__app.page") == "summary", "a click on a flight opens its details there, not the flight", det[:200])
        await P.shot("team-metrics", "#pane-side")
        await P.top("Project"); await P.sub("Team"); await P.wait(1500)
        await pg.click('button:text-is("Save everyone’s tables…")')
        await P.choose(out)
        got = await P.until(lambda: [x for x in out.glob("*/follows.csv")], 15)
        check(got and "egno" in got[0].read_text().splitlines()[0] and "3101" in got[0].read_text(), "everyone's tables, with the EGNO", got)
        check(not P.errors, "no errors in the page", (P.errors, bad))
        await b.close()


if __name__ == "__main__":
    lib.run(main)
