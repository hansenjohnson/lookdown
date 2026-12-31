"""The computer's own Save and folder dialogs, on Linux, with a stand-in zenity that answers at once.
(On a Mac or Windows the real dialogs would wait for a person, so this one is for Linux.) Uses the main walkthrough's project."""
import os
import platform
import sys

from playwright.async_api import async_playwright

import lib
from lib import check

FAKE = """#!/bin/sh
for a in "$@"; do case "$a" in --filename=*) f="${a#--filename=}";; esac; done
case "$*" in *--save*) echo "%s/$(basename "$f")";; *) echo "%s";; esac
"""


async def main():
    bin_, out = lib.WORK / "fakebin", lib.outdir("native")
    bin_.mkdir(parents=True, exist_ok=True)
    (bin_ / "zenity").write_text(FAKE % (out, out)); (bin_ / "zenity").chmod(0o755)
    lib.start({"APP_NATIVE_DIALOGS": "1", "PATH": f"{bin_}{os.pathsep}{os.environ['PATH']}"})
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project()
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await P.top("Export"); await P.wait(500); await pg.click('button:text-is("Export current frame…")'); await P.describe("None"); await P.wait(3000)
        check(await pg.locator('dialog [aria-label="Folder path"]').count() == 0, "no page picker: the computer's own dialog")
        await P.top("Export"); await P.wait(600)
        await pg.click('button:text-is("Export video clip…")'); await P.wait(500)
        await pg.click('button:text-is("Export clip…")'); await P.describe("None")
        t = ""
        for _ in range(60):
            await P.wait(1000)
            t = await js("document.getElementById('clip-progress')?.textContent") or ""
            if t.startswith("Made"):
                break
        files = await P.until(lambda: sorted(x.suffix for x in out.iterdir()) if t.startswith("Made") else [], 10)
        check(files.count(".jpg") == 1 and ".mp4" in files and ".srt" in files, "the frame and clip saved where the dialog said", files)
        check(await js("__app.ui.export_dir") == str(out), "the folder remembered")
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    if platform.system() != "Linux":
        sys.exit("native_dialogs.py runs on Linux only (it stands in for zenity).")
    lib.run(main)
