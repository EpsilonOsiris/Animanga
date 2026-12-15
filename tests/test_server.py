import asyncio

import aiohttp
from aiohttp.test_utils import TestClient, TestServer

from animanga.server import build_app

from .conftest import needs_ffmpeg


def _run(cfg, coro_fn):
    async def go():
        app = build_app(cfg)
        async with TestClient(TestServer(app, host="127.0.0.1")) as client:
            return await coro_fn(client)
    return asyncio.run(go())


def test_status_and_host_guard(cfg):
    async def go(client):
        r = await client.get("/api/status")
        assert r.status == 200 and (await r.json())["fake"] is True
        r = await client.get("/api/status", headers={"Host": "evil.example:8195"})
        assert r.status == 403
        r = await client.post("/api/projects", headers={"Origin": "http://evil.example"})
        assert r.status == 403
        r = await client.get("/api/projects/..%2F..%2Fetc")
        assert r.status == 404
    _run(cfg, go)


@needs_ffmpeg
def test_create_edit_render(cfg, sample_pages):
    async def go(client):
        form = aiohttp.FormData()
        form.add_field("name", "Mi capítulo")
        for p in sample_pages:
            form.add_field("files", p.read_bytes(), filename=p.name, content_type="image/png")
        r = await client.post("/api/projects", data=form)
        assert r.status == 200, await r.text()
        proj = await r.json()
        slug = proj["slug"]
        assert slug == "mi-capitulo" and len(proj["panels"]) == 10

        panels = proj["panels"][:3]
        panels[0]["mode"] = "wan"
        panels[1]["transition"] = "fade"
        r = await client.put(f"/api/projects/{slug}", json={"panels": panels})
        assert r.status == 200 and len((await r.json())["panels"]) == 3

        r = await client.put(f"/api/projects/{slug}", json={"panels": [{**panels[0], "mode": "x"}]})
        assert r.status == 400

        r = await client.post(f"/api/projects/{slug}/render")
        job = await r.json()
        for _ in range(240):
            await asyncio.sleep(0.25)
            job = await (await client.get(f"/api/jobs/{job['id']}")).json()
            if job["status"] != "running":
                break
        assert job["status"] == "done", job
        r = await client.get(f"/api/projects/{slug}/output")
        assert r.status == 200 and len(await r.read()) > 1000

        r = await client.post(f"/api/projects/{slug}/panels/p001/suggest")
        assert (await r.json())["prompt"]
    _run(cfg, go)
