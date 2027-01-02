"""A Mavic 3TA flight (1T): its clip's thermal video, RGB | Thermal above the video, measuring on the thermal video, and
the thermal camera in Setup › Camera. Uses the project the main walkthrough made."""
import asyncio

from playwright.async_api import async_playwright

import lib
from lib import check

FLIGHT = "2026-08-13-NEA-DR 1T"


async def main():
    lib.start()
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project(FLIGHT)
        await js("__app.setView('wide')"); await P.wait(1500)
        f = await js("(()=>{const f=__app.flight;return [f.platform, f.clips.length, f.clips[0].name, f.clips[0].thermal?.name, !!f.log, !!f.vessel]})()")
        check(f == ["dji_mavic3ta", 1, "DJI_20260813132003_0005_V", "DJI_20260813132003_0005_T", True, True],
              "the Mavic 3TA flight: one clip with its thermal video (the split screen left out), its log and vessel track", f)
        check(await pg.locator("#view-switch").is_visible(), "RGB | Thermal above the video")
        await js("__app.viewer.seek(12.0)"); await P.wait(2500)
        wide = await js("[__app.viewer.clip.sensor||'wide', ...__app.viewer.size]")
        check(wide == ["wide", 3840, 2160], "RGB: the wide video", wide)
        await pg.click('#view-switch button[data-view="thermal"]'); await P.wait(2500)
        th = await js("[__app.viewer.clip.sensor, ...__app.viewer.size, Math.abs(__app.viewer.t - 12) < 0.04, __app.vclip.view_of === __app.cid]")
        check(th == ["thermal", 640, 512, True, True], "Thermal: the thermal video, at the same moment (to within a frame)", th)
        check(await js("!!__app.viewer.pose?.position && __app.viewer.pose.cam.w === 640"), "the thermal video placed with its own lens")
        await P.shot("thermal_frame", "#stage")
        await P.top("Setup"); await P.sub("Camera"); await P.wait(500)
        await P.key("c"); await P.click_img(1500, 1000, 300); await P.click_img(1900, 1000, 1500)
        m = await js("(()=>{const m=__app.ann.meas.list.find(x=>x.kind==='calibration');return m&&[m.clip===__app.vid, m.length_m>0]})()")
        check(m == [True, True], "a calibration measured on the thermal video", m)
        await pg.click('#view-switch button[data-view="wide"]'); await P.wait(2000)
        check(await js("__app.viewer.clip.sensor||'wide'") == "wide" and await js("__app.ann.meas.onFrame().length") == 0,
              "back to RGB: the thermal measurement isn't drawn on the wide video")
        await pg.locator("[data-keep=meas-list-cal] tr").nth(1).click(); await P.wait(2500)
        check(await js("__app.viewer.clip.sensor") == "thermal", "picking it goes back to the thermal video")
        await pg.reload(); await P.wait(5000)
        check(await js("__app.viewer.clip?.sensor") == "thermal", "the thermal video is chosen again on coming back")
        await P.top("Setup"); await P.sub("Camera"); await P.wait(800)
        check("Thermal camera" in await js("document.getElementById('side-body').innerText"), "Setup › Camera: the thermal camera")
        # RGB–thermal alignment: three pairs clicked, made for a thermal camera turned 1° right of the wide one
        import sys
        sys.path.insert(0, str(lib.ROOT))
        from app import align, geo
        wc, tc = geo.Camera.from_lens(3840, 2160, 4.44, 6.4), geo.Camera.from_lens(640, 512, 9.09, 5.12)
        A = align.matrix(1.0, 0, 0)
        await js("__app.setView('wide')"); await P.wait(2000)
        for t in ([120, 110], [520, 140], [320, 420]):
            w = wc.project(A @ tc.ray(*t))
            await pg.click('#thermal-align button:text-is("Mark a pair here")'); await P.wait(2500)
            check(await js("__app.viewer.clip.sensor") == "thermal", "a pair starts on the thermal video")
            await pg.mouse.click(*(await P.at(t))); await P.wait(2500)
            check(await js("__app.viewer.clip.sensor||'wide'") == "wide", "after the thermal click, the RGB video")
            await pg.mouse.click(*(await P.at(list(w)))); await P.wait(2000)
        al = await js("__app.flight.thermal_align")
        check(al and len(al["pairs"]) == 3 and abs(al["yaw_deg"] - 1.0) < 0.1 and abs(al["pitch_deg"]) < 0.1, "three pairs: the thermal camera turned about 1° right", al and [al["yaw_deg"], al["pitch_deg"], al["roll_deg"], al["rms_px"]])
        await P.shot("thermal_align", "#pane-side")
        # a polygon drawn on the thermal video shows, dashed, on the RGB video
        await js("__app.setView('thermal')"); await P.wait(2000)
        await P.top("Annotate"); await P.sub("Markup"); await P.wait(800)
        await P.key("3")
        for t in ([300, 230], [360, 230], [360, 290], [300, 290]):
            await pg.mouse.click(*(await P.at(t))); await P.wait(300)
        await P.key("Enter", 600); await P.key("r", 300); await P.key("Enter", 1500)
        mk = await js("(()=>{const m=__app.ann.mk.get(__app.ann.mk.sel);return m&&[m.sensor,m.views.length,m.views[0]?.pts[0]]})()")
        check(mk and mk[:2] == ["thermal", 1], "the polygon, drawn on the thermal video, has a place on the RGB video", mk)
        await js("__app.setView('wide')"); await P.wait(2500)
        tr = await js("__app.ann.mk.translated().map(x=>x.pts[0])")
        want = wc.project(A @ tc.ray(300, 230))
        check(len(tr) == 1 and abs(tr[0][0] - want[0]) < 15 and abs(tr[0][1] - want[1]) < 15, "… drawn there, where the aligned cameras put it", [tr, want])
        await P.shot("thermal_markup_on_rgb", "#stage")
        # the Markup layer turned off hides it, even though it was just picked
        await js("__app.ann.focus = 'k:' + __app.ann.mk.list[0].id"); await P.wait(200)
        await pg.click("#layers-btn"); await P.wait(300)
        await pg.locator('#layers-menu input[aria-label="markup pause"]').uncheck(); await P.wait(300)
        hidden = await js("(()=>{const k='k:'+__app.ann.mk.list[0].id; return [__app.ann.focus, __app.ann.show('markup', k)]})()")
        check(hidden == [None, False], "Markup turned off in Layers: the markup on the RGB video hidden, picked or not", hidden)
        await pg.locator('#layers-menu input[aria-label="markup pause"]').check(); await P.wait(300)
        await pg.keyboard.press("Escape"); await pg.mouse.click(5, 5); await P.wait(300)
        await P.key("Escape"); await pg.mouse.click(*(await P.at(tr[0]))); await P.wait(800)
        check(await js("__app.viewer.clip.sensor||'wide'") == "wide" and "Drawn on the thermal video" in await js("document.getElementById('markup-panel')?.innerText || ''"), "on the RGB video it is only to look at, with a way to its own")
        for m in await js("__app.ann.mk.list.map(m=>m.id)"):
            await js(f"fetch(`/api/flight/${{__app.fid}}/markups/{m}`,{{method:'DELETE',headers:{{'X-App':'1'}}}})")
        await js("fetch(`/api/flight/${__app.fid}/thermal-align`,{method:'DELETE',headers:{'X-App':'1'}})"); await P.wait(500)
        await pg.reload(); await P.wait(5000)
        await P.top("Setup"); await P.sub("Camera"); await P.wait(800)
        await P.sub("Flight"); await P.wait(800)
        check("thermal:" in await js("document.getElementById('side-body').innerText"), "Setup › Flight: the clip's thermal video")
        was = await js("__app.viewer.clip.sensor||'wide'")
        await P.key("t", 2500)
        now = await js("__app.viewer.clip.sensor||'wide'")
        check(now != was, "T switches between the RGB and thermal video", [was, now])
        await P.key("t", 2500)
        check(await js("__app.viewer.clip.sensor||'wide'") == was, "… and back")
        # the camera's clock was on Eastern time in the Atlantic zone: local time is where the flight was, by itself
        await P.sub("Sync"); await P.wait(800)
        z = await js("[__app.flight.local_h, __app.flight.tz_h, __app.flight.tz_from]")
        check(z[0] == -3 and z[1] == -4 and z[2] == "srt", "local time where the flight was (UTC−3), the camera's clock on UTC−4 from the SRT", z)
        check("(UTC−3)" in await js("document.getElementById('readout')?.textContent || ''"), "the readout's local time in UTC−3")
        # the camera's zone chosen by hand matches the logs again in that zone; back again, the same log
        await P.sub("Flight"); await P.wait(1500)
        log0 = await js("__app.flight.log.path")
        yes = lambda d: asyncio.ensure_future(d.accept())               # clearing the picture match asks first
        pg.on("dialog", yes)
        await pg.select_option('[aria-label="Time zone the camera’s clock was set to"]', "-3"); await P.wait(4000)
        z = await js("[__app.flight.tz_h, __app.flight.tz_from, (__app.flight.log||{}).path||null]")
        check(z[0] == -3 and z[1] == "hand", "the camera's zone chosen by hand: matched again in UTC−3", z)
        await pg.select_option('[aria-label="Time zone the camera’s clock was set to"]', "-4"); await P.wait(4000)
        z = await js("[__app.flight.tz_h, __app.flight.tz_from, __app.flight.log.path]")
        check(z[0] == -4 and z[2] == log0 and "Chosen by hand" in await js("document.getElementById('side-body').innerText"), "… and back in UTC−4: the same log, marked as chosen by hand", z)
        pg.remove_listener("dialog", yes)
        await P.sub("Review"); await P.wait(2500)
        row = await js("[...document.querySelectorAll('.ready-list tr')].map(r=>r.innerText).find(t=>t.includes('Heading')) || ''")
        check("treated as true" in row, "the 3TA's heading taken as true", row)
        await pg.click('#view-switch button[data-view="thermal"]'); await P.wait(1500)
        # the project closed (here, or in another window) while a video is on screen: nothing is drawn for it any more
        err = await js("fetch('/api/project/close',{method:'POST',headers:{'X-App':'1'}}).then(r=>r.json()).then(st=>{__app.state=st;"
                       "try{__app.viewer.draw();__app.ann.draw(__app.viewer.canvas.getContext('2d'),{x:0,y:0,s:1});return null}catch(e){return String(e)}})")
        check(err is None, "drawing with no project open (as for a moment when one closes) does nothing", err)
        await pg.set_viewport_size({"width": 1400, "height": 900}); await P.wait(800)
        await js("__app.update(__app.state)"); await P.wait(1500)
        check(not P.errors, "no errors in the page", P.errors)
        await js("fetch('/api/project/open',{method:'POST',headers:{'X-App':'1','Content-Type':'application/json'},"
                 f"body:JSON.stringify({{folder:{repr(str(lib.WORK / 'settings' / 'projects' / 'Test'))}}})}})")
        await P.wait(1000)
        await js("__app.ui.view='wide'; __app.saveUI()"); await P.wait(1000)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
