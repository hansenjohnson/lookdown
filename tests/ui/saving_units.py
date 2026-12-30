"""Where exports go: the page's folder picker (with New folder…), each table, Export…; then units of distance.
Uses the project the main walkthrough made."""
import asyncio

from playwright.async_api import async_playwright

import lib
from lib import check


async def main():
    lib.start()
    out = lib.outdir("saving")
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept("made by test")))
        await P.open_test_project()
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await pg.click('button:text-is("Save frame")')
        box = 'dialog [aria-label="Folder path"]'
        await pg.wait_for_selector(box); await P.wait(500)
        await pg.fill(box, str(out)); await pg.press(box, "Enter"); await P.wait(600)
        await pg.click('dialog button:text-is("New folder…")'); await P.wait(800)
        check(await pg.input_value(box) == str(out / "made by test"), "New folder… makes it and goes into it")
        await pg.click('dialog button:text-is("Use this folder")')
        check(len(await P.until(lambda: list((out / "made by test").glob("*.jpg")))) == 1, "the frame saved in the new folder")
        await P.top("Export"); await P.wait(600)
        for name in ("Steps…", "Vessel…", "Frame table…", "Export…"):
            await pg.click(f'button:text-is("{name}")'); await P.choose(out); await P.wait(8000 if name == "Export…" else 2000)
        files = sorted(x.name for x in out.iterdir())
        check(any(f.endswith("_steps.csv") for f in files) and any(f.endswith("_vessel.csv") for f in files)
              and any(f.endswith("_frames.csv") for f in files) and sum((out / f).is_dir() for f in files) == 2,
              "each table saved, and the whole export in a folder", files)
        await P.top("Settings"); await P.wait(300); await P.sub("General"); await P.wait(400)
        await pg.locator('select[aria-label="Long distance"]').select_option("nmi")
        await pg.locator('select[aria-label="Short distance"]').select_option("ft"); await P.wait(800)
        labels = await js("__app.timeline.feeds().filter(f=>f.id.startsWith('vessel')).map(f=>f.label).join(' | ')")
        check("ft" in labels or "nmi" in labels, "the vessel's feeds in the chosen units", labels)
        await P.shot("units", "#tl-body")
        await pg.locator('select[aria-label="Long distance"]').select_option("km")
        await pg.locator('select[aria-label="Short distance"]').select_option("m"); await P.wait(500)
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
