"""The Tools pane in a window of its own: it is drawn there by the main window, so its tools act on the video there. A
calibration measured with Measure it in the popped-out pane (and with its C key), clicks on the video in the main window,
the tabs changed from the popped-out pane, and the pane put back. Uses the project the main walkthrough made."""
from playwright.async_api import async_playwright

import lib
from lib import check


async def main():
    lib.start()
    async with async_playwright() as p:
        b, P = await lib.browser(p)
        pg, js = P.pg, P.js
        await P.open_test_project()
        await js("__app.viewer.seek(61.5)"); await P.wait(1500)
        await P.top("Setup"); await P.sub("Camera"); await P.wait(600)
        before = await js("__app.ann.meas.list.filter(x=>x.kind==='calibration').length")
        async with pg.expect_popup() as got:
            await pg.click('#pane-side .ph-btns button[title="Open in its own window"]')
        w = await got.value
        await w.wait_for_load_state(); await w.wait_for_selector('#side-body button:has-text("Measure it")', timeout=15000); await P.wait(800)
        check(await js("document.getElementById('pane-side').hidden") is True, "the Tools pane leaves the main window")
        check(await w.locator('#side-tabs button').count() == 6, "its tabs, in its own window")
        # Measure it, pressed in the popped-out pane; the ends clicked on the video in the main window
        await w.click('#side-body button:has-text("Measure it")'); await P.wait(300)
        await pg.bring_to_front()
        await P.click_img(1500, 1200, 300); await P.click_img(1900, 1200, 1500)
        n = await js("__app.ann.meas.list.filter(x=>x.kind==='calibration').length")
        check(n == before + 1, "a calibration measured with the tools in the popped-out pane", [before, n])
        check(await w.locator('#side-body [data-keep="meas-list-cal"] tr').count() >= n, "… listed in the popped-out pane")
        # its key, pressed in the popped-out window, goes to the main one
        await w.bring_to_front(); await w.locator('#side-body h2').first.click(); await w.keyboard.press("c"); await P.wait(400)
        check(await js("!!__app.ann.meas.tool"), "C pressed in the popped-out window starts measuring in the main one")
        await w.keyboard.press("Escape"); await P.wait(300)
        # its tabs choose the main window's page (and so its tools)
        await w.click('#side-tabs button:has-text("Annotate")'); await P.wait(400)
        await w.click('#side-body .subtabs button:has-text("Markup")'); await P.wait(600)
        check(await js("__app.page") == "markup" and await w.locator('#side-body [aria-label="Markup tool"]').count() == 1, "Annotate › Markup chosen in the popped-out pane")
        # put back
        await w.click('#pane-side button[title="Put this back in the main window"]'); await P.wait(1500)
        check(await js("!document.getElementById('pane-side').hidden && !!document.querySelector('#side-body [aria-label=\"Markup tool\"]')"), "put back, drawn in the main window again")
        for m in await js("__app.ann.meas.list.filter(x=>x.kind==='calibration').slice(" + str(before) + ").map(x=>x.id)"):
            await js(f"fetch(`/api/flight/${{__app.fid}}/measurements/{m}`,{{method:'DELETE',headers:{{'X-App':'1'}}}})")
        check(not P.errors, "no errors in the page", P.errors)
        await b.close()


if __name__ == "__main__":
    lib.run(main)
