"""Annotate › Markup in the browser, in three steps (tool, make it, describe it): a point, a path, a polygon, a frame and a
clip, numbered M1…; Other named; a flag resolved; the table; the timeline's lane; and Project › Summary opening the
flight at a markup."""
import json

from playwright.async_api import async_playwright

import lib
from lib import check


async def main():
    lib.start()
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project()
        fid = await js("__app.fid")
        for m in await js("__app.ann.mk.list.map(m=>m.id)"):           # from an earlier run
            await js(f"fetch(`/api/flight/${{__app.fid}}/markups/{m}`,{{method:'DELETE',headers:{{'X-App':'1'}}}})")
        await js("__app.ann.load()")
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await P.top("Annotate"); await P.sub("Markup"); await P.wait(800)
        tools = [t.replace("\n", "").replace(" ", "") for t in await pg.locator('#side-body [aria-label="Markup tool"] button').all_inner_texts()]
        check(tools == ["1Point", "2Path", "3Polygon", "4Frame", "5Clip"], "step 1: the five tools", tools)
        check(await pg.locator('#markup-describe').count() == 0, "no categories before a markup is made")
        # a point: placed, then described (None by default), then saved
        await P.key("1"); await P.click_img(1900, 1000, 800)
        check(await pg.locator('#markup-describe button.chipbtn').count() == 7 and await js("__app.ann.mk.draft?.category") == "none", "step 3: the seven categories, None chosen")
        await pg.fill('#markup-text', 'Calf rolling'); await pg.keyboard.press("Tab")
        await pg.click('#markup-describe button:text-is("Save")'); await P.wait(1500)
        got = await js("__app.ann.mk.list.map(m=>[m.label,m.shape,m.category,m.text])")
        n0 = int(got[0][0][1:]) if got else 0              # numbers are never given again, so an earlier run's are skipped
        check(got == [[f"M{n0}", "point", "none", "Calf rolling"]], "a point, numbered, with its notes", got)
        # a path of three points, finished with Enter; Measurement by its key; saved with Enter
        await P.key("Escape"); await P.key("2")
        for x, y in ((1200, 1500), (1500, 1550), (1800, 1500)):
            await P.click_img(x, y, 300)
        await P.key("Enter", 600); await P.key("m", 300); await P.key("Enter", 1500)
        path = await js("__app.ann.mk.list.find(m=>m.shape==='path')")
        check(path and len(path["pts"]) == 3 and path["category"] == "measurement" and path["label"] == f"M{n0 + 1}", "the next number: a path of three points, a measurement", path and [path["label"], path["category"]])
        # a polygon closed by clicking its first corner, a region of interest
        await P.key("Escape"); await P.key("3")
        for x, y in ((2400, 1300), (2900, 1300), (2900, 1700), (2400, 1700), (2400, 1300)):
            await P.click_img(x, y, 300)
        await P.wait(500); await P.key("r", 300); await P.key("Enter", 1500)
        poly = await js("__app.ann.mk.list.find(m=>m.shape==='polygon')")
        check(poly and len(poly["pts"]) == 4 and poly["category"] == "region", "a polygon closed on its first corner", poly and poly["pts"])
        sizes = await js("[...document.querySelectorAll('#markup-table tr')].slice(1).map(r=>r.cells[5].innerText)")
        check(len(sizes) == 3 and any("²" in s for s in sizes), "the table: a length and an area", sizes)
        await P.shot("markup")
        # a frame: a flag, then resolved
        await P.key("Escape"); await P.key("4", 600)
        check(await pg.locator('#markup-making button:text-is("Use this frame")').count() == 1, "step 2 for a frame: Use this frame")
        await P.key("Enter", 600); await P.key("f", 300)
        await pg.fill('#markup-text', 'Lead: same animal as B?'); await pg.keyboard.press("Tab")
        await pg.click('#markup-describe button:text-is("Save")'); await P.wait(1500)
        flag = await js("__app.ann.mk.list.find(m=>m.shape==='frame')")
        check(flag and flag["status"] == "open" and flag["category"] == "flag", "a frame flagged, open", flag)
        await pg.click('#side-body button:text-is("Mark resolved")'); await P.wait(1200)
        check(await js("__app.ann.mk.list.find(m=>m.shape==='frame').status") == "resolved", "… resolved")
        # a clip, with I and O; Other, named
        await P.key("Escape"); await P.key("5", 600)
        check(await js("!!__app.cut && __app.timeline.cut?.a === __app.cut.a"), "a clip's stretch shown on the timeline")
        await js("__app.viewer.seek(63.0)"); await P.wait(1500); await P.key("o", 600)
        await P.key("Enter", 600); await P.key("o", 600)
        await pg.fill('#markup-other', 'Entanglement'); await pg.keyboard.press("Enter")
        await pg.click('#markup-describe button:text-is("Save")'); await P.wait(1500)
        clip = await js("(()=>{const m=__app.ann.mk.list.find(m=>m.shape==='clip');return m&&[m.label,m.category,m.other,+(m.end_utc-m.utc).toFixed(1),!!__app.cut]})()")
        check(clip and clip[:3] == [f"M{n0 + 4}", "other", "Entanglement"] and 1.2 < clip[3] < 1.8 and not clip[4], "a clip, Other named Entanglement; the stretch cleared", clip)
        # selecting by clicking the polygon, and dragging a corner
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await P.key("Escape")
        await P.click_img(2650, 1500, 800)
        check(await js("__app.ann.mk.sel") == poly["id"], "a click inside the polygon selects it")
        before = await js("__app.ann.mk.get(__app.ann.mk.sel).area_px")
        await P.drag(poly["pts"][2], 60, 40)
        check(await js("__app.ann.mk.get(__app.ann.mk.sel).area_px") != before, "dragging a corner changes its area")
        # a label dragged to where it can be read, kept with the flight; undo puts it back
        box = await js(f"(()=>{{const b=__app.ann.labelBoxes.find(q=>q.key==='k:{poly['id']}');return b&&[(b.x0+b.x1)/2,(b.y0+b.y1)/2]}})()")
        check(box, "the polygon's label can be grabbed")
        if box:
            await P.drag(box, 0, 120)
            off = await js(f"(()=>{{const o=__app.ann.labels['k:{poly['id']}'],s=__app.viewer.now().s;return o&&[o[0]*s,o[1]*s]}})()")
            check(off and abs(off[1] - 120) < 4 and abs(off[0]) < 4, "its label dragged 120 px down", off)
            await pg.keyboard.press("Control+z"); await P.wait(1200)
            check(not await js(f"__app.ann.labels['k:{poly['id']}']"), "… and undone")
        # a row of the table goes there without opening it; Edit opens it
        await P.key("Escape")
        await pg.locator('#markup-table tr', has_text="Clip").first.click(); await P.wait(1500)
        check(await js("__app.ann.mk.sel") is None and await pg.locator('#markup-panel').count() == 0 and (await js("__app.ann.focus")).startswith("k:"), "a row goes to its markup, not open to change")
        await pg.locator('#markup-table tr', has_text="Clip").first.locator('button:text-is("Edit")').click(); await P.wait(800)
        check(await pg.locator('#markup-panel').count() == 1, "Edit opens it")
        await pg.click('#markup-panel button.chipbtn:has-text("Flag")'); await P.wait(1200)
        await pg.click('#markup-panel button:text-is("Mark resolved")'); await P.wait(1200)
        await pg.click('#markup-panel button:text-is("Done")'); await P.wait(800)
        st = await js("[...document.querySelectorAll('#markup-table tr')].find(r=>r.innerText.includes('Clip'))?.innerText")
        check(st and "resolved" in st and "open" not in st.replace("resolved", ""), "a clip flagged then resolved shows resolved", st)
        check(await pg.locator('#markup-panel').count() == 0, "… and its box stays closed")
        lanes = await js("__app.timeline.data?.lanes?.map(l=>l.label) || __app.ann.events().lanes.map(l=>l.label)")
        check("Markup" in lanes, "a Markup lane on the timeline", lanes)
        # Project › Summary: the metrics, then every flight's markup; a click opens the flight at it
        await P.top("Metrics"); await P.wait(400)
        check(await pg.locator('#side-body > .subtabs button').count() == 0, "Metrics: only This flight")
        await P.top("Project"); await P.sub("Summary"); await P.wait(2500)
        heads = await js("[...document.querySelectorAll('#side-body h2, #side-body h3')].map(x=>x.textContent.replace(/i$/,''))")
        check(heads[0] == "Summary" and "Flights" in heads[1:3] and heads[-1] == "Markup", "Project › Summary: the metrics, then the markup", heads)
        rows = pg.locator('#project-markup tbody tr')
        check(await rows.count() == 5 and f"1B-M{n0}" in await rows.first.inner_text(), "every markup listed, named with its flight", [await rows.count(), await rows.first.inner_text()])
        await pg.select_option('#project-markup [aria-label="Markup category"]', "region"); await P.wait(1200)
        await pg.locator('#project-markup tbody tr').first.click(); await P.wait(3000)
        check(await js("__app.page") == "markup" and await js("__app.ann.focus") == "k:" + poly["id"] and await js("__app.ann.mk.sel") is None, "a click opens the flight at the markup, picked out but not open to change")
        r = await js(f"fetch('/api/flight/{fid}/markup.csv',{{headers:{{'X-App':'1','X-Flight':{json.dumps(fid)}}}}}).then(r=>r.text())")
        check(r.count("\n") == 6 and r.startswith("flight,markup,category,tool"), "markup.csv has a row each", r[:80])
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
