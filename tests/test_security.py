"""The server serves only this computer's own pages: another website's page, or a name that points at this computer
(DNS rebinding), is refused, and every change needs the X-App header the program's pages send."""
import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.server import App


def routes(app):
    return [(r.method, r.resource.canonical) for r in app.router.routes() if r.resource is not None and r.method != "HEAD"]


def fill(path):
    return path.replace("{id}", "x").replace("{cid}", "x").replace("{aid}", "x").replace("{wid}", "x").replace("{mid}", "x") \
        .replace("{bid}", "x").replace("{job}", "x").replace("{k}", "0").replace("{tail:.*}", "x")


def test_every_change_needs_the_header():
    """Every route that changes something, whatever it is, refuses a request without X-App (as from another site's form)."""
    async def go():
        a = App()
        built = a.build()
        changes = [(m, p) for m, p in routes(built) if m not in ("GET", "OPTIONS")]
        assert len(changes) > 40
        async with TestClient(TestServer(built), headers={}) as c:
            for m, p in changes:
                r = await c.request(m, fill(p), json={})
                assert r.status == 403, (m, p, r.status)
    asyncio.run(go())


@pytest.mark.parametrize("headers", [{"Origin": "https://example.com"}, {"Host": "evil.example.com"}, {"Host": "127.0.0.1.nip.io:8770"}])
def test_other_websites_and_names_are_refused(headers):
    async def go():
        async with TestClient(TestServer(App().build()), headers={}) as c:
            for m, p in (("GET", "/api/state"), ("GET", "/api/about"), ("PUT", "/api/settings"), ("GET", "/")):
                r = await c.request(m, p, headers={**headers, "X-App": "1"}, json={} if m == "PUT" else None)
                assert r.status == 403, (m, p, headers, r.status)
    asyncio.run(go())


def test_this_computers_own_page_is_served():
    async def go():
        async with TestClient(TestServer(App().build()), headers={}) as c:
            assert (await c.get("/api/state")).status == 200
            assert (await c.get("/api/state", headers={"Origin": "http://127.0.0.1:8770"})).status == 200
            assert (await c.put("/api/settings", json={"annotator": "HJ"}, headers={"X-App": "1"})).status == 200
    asyncio.run(go())


def test_listens_on_this_computer_only():
    """The program is started on 127.0.0.1 only."""
    from pathlib import Path
    src = (Path(__file__).parents[1] / "app" / "__main__.py").read_text()
    assert 'host="127.0.0.1"' in src and "0.0.0.0" not in src
