"""Save frame, and a clip marked with I and O and its end bar dragged on the timeline, exported with its subtitles.
Uses the project the main walkthrough made."""
from playwright.async_api import async_playwright

import lib
from lib import check


async def main():
    lib.start()
    out = lib.outdir("frames_clips")
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project()
        await js("__app.viewer.seek(61.5)"); await P.wait(2000)
        await P.top("Export"); await P.wait(500); await pg.click('button:text-is("Export current frame…")'); await P.choose(out)
        frames = await P.until(lambda: sorted(out.glob("*.jpg")))
        check(len(frames) == 1 and frames[0].stat().st_size > 50_000, "Save frame: a picture as shown", frames)
        await P.top("Export"); await P.wait(600)
        xs = await js("[...document.querySelectorAll('#side-body button')].filter(b=>/^Export (current frame|video clip)…$/.test(b.textContent)).map(b=>Math.round(b.getBoundingClientRect().right))")
        check(len(xs) == 2 and xs[0] == xs[1], "Export current frame… and Export video clip… both at the right", xs)
        await pg.click('button:text-is("Export video clip…")'); await P.wait(600)
        check(await js("__app.cut.b > __app.cut.a && __app.timeline.cut?.a === __app.cut.a"), "a clip marked, shown on the timeline")
        await js("__app.viewer.seek(62.5)"); await P.wait(1500)
        await P.key("o", 600)
        check(abs(await js("__app.cut.b-__app.cut.a") - 1.0) < 0.1, "O ends it here")
        await js("__app.timeline.setView(__app.cut.a-2, __app.cut.b+2)"); await P.wait(400)
        x = await js("(()=>{const t=__app.timeline,[t0,t1]=t.span(),X=u=>128+(u-t0)/(t1-t0)*(t.w-128-14),r=t.c.getBoundingClientRect();"
                     "return [r.left+X(__app.cut.b), r.top+r.height/2]})()")
        await pg.mouse.move(*x); await pg.mouse.down(); await pg.mouse.move(x[0] - 3, x[1], steps=3); await pg.mouse.up(); await P.wait(1200)
        check(await js("__app.cut.b-__app.cut.a") < 1.0, "the end bar dragged")
        await P.shot("clip_timeline", "#tl-body")
        await pg.click('button:text-is("Export clip…")'); await P.choose(out)
        t = ""
        for _ in range(120):
            await P.wait(1000)
            t = await js("document.getElementById('clip-progress')?.textContent") or ""
            if t.startswith("Made"):
                break
        check(t.startswith("Made"), "the clip made", t)
        made = sorted(x.suffix for x in out.iterdir() if x.suffix in (".mp4", ".srt"))
        check(made == [".mp4", ".srt"], "the clip and its subtitles", made)
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
