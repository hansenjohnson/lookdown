"""The survey vessel: its clock check in Sync, its timeline feeds and points, the boat on the 2D and 3D maps, and the
vessel's columns in the steps. Uses the project the main walkthrough made."""
from playwright.async_api import async_playwright

import lib
from lib import check


async def main():
    lib.start()
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project()
        v = await js("[__app.flight.vessel?.path, __app.series?.vessel?.track.utc.length > 0]")
        check(v == ["effort/2026-08-14-CWI-NEA.csv", True], "the flight's vessel track", v)
        await P.top("Setup"); await P.sub("Sync"); await P.wait(800)
        box = await pg.locator('#side-body h3:text-is("Survey vessel") + .box').inner_text()
        check("takeoff and landing" in box.lower() and "vessel clock" not in box.lower() and "barely moving" not in box, "the takeoff and landing check in Sync, without a vessel clock column", box[:300])
        heads = await js("[...document.querySelectorAll('#side-body h2, #side-body h3')].map(x=>x.textContent)")
        check([x.rstrip("i") for x in heads[:3]] == ["Time zones", "GPS clock", "Clips"], "Sync starts with the time zones", heads)
        await P.sub("Camera"); await P.wait(600)
        check(await pg.locator('[aria-label="Launch height above the water"]').count() == 1, "the launch height in Setup › Camera")
        order = await js("(()=>{const t=document.getElementById('side-body').innerText;return [t.indexOf('Objects and known lengths'), t.indexOf('Measure it')]})()")
        check(0 <= order[0] < order[1], "Calibration: the objects and known lengths before the measurements", order)
        await P.sub("Flight"); await P.wait(600)
        check(await pg.locator('[aria-label="Launch height above the water"]').count() == 0, "Setup › Flight: no heights")
        await pg.wait_for_selector('#flight-meta table'); await P.wait(800)
        heads = await js("[...document.querySelectorAll('#side-body h3, #side-body h4')].map(x=>x.textContent)")
        check([x.rstrip("i") for x in heads[:5]] == ["Metadata", "Notes", "Files", "Videos", "Logs"], "Setup › Flight: metadata, then every file the flight uses", heads)
        check(await pg.locator('#side-body [aria-label="Flight log file"], #side-body select').count() >= 3 and await pg.locator('#side-body button:text-is("Look for clips again")').count() == 1, "the log pickers and Look for clips again in Setup › Flight")
        await pg.fill('[aria-label="Cruise ID"]', "GSL 2026"); await pg.keyboard.press("Tab"); await P.wait(1200)
        check(await js("__app.flight.meta?.cruise") == "GSL 2026", "a typed cruise ID kept", await js("__app.flight.meta"))
        txt = await js("document.getElementById('flight-meta').innerText")
        check("from the list" not in txt and "Field notes" in txt, "Metadata: no source notes; the list's notes are Field notes", txt[:200])
        await P.shot("setup-flight", "#pane-side")
        await js("document.getElementById('side-body').scrollTop = 600"); await P.wait(300)
        top = await js("(()=>{const a=document.querySelector('#side-body > .subtabs').getBoundingClientRect(),b=document.getElementById('side-body').getBoundingClientRect();return Math.round(a.top-b.top)})()")
        check(-2 <= top <= 2, "the subtabs stay at the top of the pane while it scrolls", top)
        await js("document.getElementById('side-body').scrollTop = 0")
        check(await pg.locator('#picture-btn').is_hidden() and await pg.locator('button:text-is("Picture ▾")').count() == 0, "no Picture menu over the video")
        await P.top("Settings"); await P.sub("Picture"); await P.wait(500)
        await pg.locator('#side-body input[aria-label="Brightness"]').fill("140"); await P.wait(400)
        check(await pg.locator('#picture-btn').is_visible() and await js("__app.ui.picture.brightness") == 140, "Settings › Picture: brightness changed, and the video says so")
        await pg.click('#side-body button:text-is("Reset")'); await P.wait(400)
        check(await pg.locator('#picture-btn').is_hidden(), "… reset")
        await P.top("Setup"); await P.wait(300)
        await P.sub("Sync"); await P.wait(600)
        check(await pg.locator('#side-body button:text-is("Look for clips again")').count() == 0, "Sync: clocks only, no file pickers")
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await pg.click("#feeds-btn"); await P.wait(400)
        check(await js("getComputedStyle(document.getElementById('feeds-menu')).overflowY") == "auto", "the feeds menu scrolls")
        await pg.locator('#feeds-menu label:has-text("Vessel track points") input').check(); await P.wait(400)
        await pg.keyboard.press("Escape"); await pg.mouse.click(5, 5); await P.wait(300)
        await js("__app.timeline.setView(__app.timeline.now-60, __app.timeline.now+60)"); await P.wait(400)
        hit = await js("(()=>{const t=__app.timeline,h=t.hits.find(q=>q.m.it?.vessel),r=t.c.getBoundingClientRect();return h?[r.left+h.x,r.top+h.y,h.m.u0]:null})()")
        check(hit, "vessel points on the timeline")
        if hit:
            await pg.mouse.click(hit[0], hit[1]); await P.wait(2000)
            check(abs(await js("__app.utc0(__app.clip)+__app.viewer.t") - hit[2]) < 1, "a click on a point goes to it")
        check(await js("__app.map.boat.getLayers().length") > 0, "the boat on the map")
        await js("(()=>{const s=__app.series,i=s.lat.findIndex(x=>x!=null);__app.map.cursor({lat:s.lat[i],lon:s.lon[i]})})()")
        z = await js("[+getComputedStyle(__app.map.cur.getPane()).zIndex, +getComputedStyle(__app.map.m.getPane('markerPane')).zIndex]")
        check(z[0] > z[1], "the pointer on the map is above every marker", z)
        await js("__app.map.cursor(null)")
        await js("__app.map.survey()"); await P.wait(600)
        await P.shot("vessel_map", ".pane:has(#map)")
        rows = await js("__app.ann.fol.rows.map(r=>r.vessel_whale_m)")
        check(any(x is not None for x in rows), "the steps measured from the vessel", rows)
        await pg.click('button:text-is("3D")'); await P.wait(4000)
        check(await js("__app.map.d3 ? __app.map.d3.G.boat.children[0]?.children.length : 0") == 3, "the boat in 3D: hull, cabin and bridge")
        dims = await js("(()=>{const g=__app.map.d3.G.boat.children[0],h=g.children[0].geometry,c=g.children[1];h.computeBoundingBox();"
                        "const b=h.boundingBox;return [+(b.max.y-b.min.y).toFixed(1), +(b.max.x-b.min.x).toFixed(1), +(c.position.z+c.geometry.parameters.depth/2).toFixed(1)]})()")
        check(dims == [15, 5, 5], "15 m long, 5 m wide and 5 m tall", dims)
        await P.shot("vessel_3d", ".pane:has(#map)")
        # opened with the 3D map showing, the flat map (hidden) fits the flight when it is first shown, not the whole globe
        await js("__app.ui.follow=false; __app.saveUI()"); await pg.reload(); await P.wait(5000)
        await pg.click('button:text-is("3D")'); await P.wait(1500)
        z = await js("__app.map.m.getZoom()")
        check(z > 8, "back on the flat map: the flight, not the globe", z)
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
