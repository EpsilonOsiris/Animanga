"""El cliente real contra un servidor que imita la API de ComfyUI."""

import asyncio

from aiohttp import web
from aiohttp.test_utils import TestServer

from animanga.comfy.client import ComfyClient, ComfyError, output_files


def _mock_comfy(state):
    app = web.Application()

    async def upload(request):
        data = await request.post()
        state["uploaded"] = data["image"].filename
        return web.json_response({"name": data["image"].filename, "subfolder": "", "type": "input"})

    async def prompt(request):
        body = await request.json()
        state["prompt"] = body
        if "bad" in str(body["prompt"]):
            return web.json_response({"error": "invalid", "node_errors": {}}, status=400)
        return web.json_response({"prompt_id": "abc", "number": 1})

    async def history(request):
        state["polls"] = state.get("polls", 0) + 1
        if state["polls"] < 2:
            return web.json_response({})
        return web.json_response({"abc": {
            "status": {"status_str": "success", "completed": True},
            "outputs": {"46": {"images": [{"filename": "x.webm", "subfolder": "", "type": "output"}],
                               "animated": [True]}}}})

    async def view(request):
        state["view"] = dict(request.query)
        return web.Response(body=b"VIDEO")

    async def free(request):
        state["free"] = await request.json()
        return web.json_response({})

    async def stats(_):
        return web.json_response({"system": {}})

    app.router.add_post("/upload/image", upload)
    app.router.add_post("/prompt", prompt)
    app.router.add_get("/history/{pid}", history)
    app.router.add_get("/view", view)
    app.router.add_post("/free", free)
    app.router.add_get("/system_stats", stats)
    return app


def test_real_client_round_trip(tmp_path):
    state: dict = {}
    img = tmp_path / "a.png"
    img.write_bytes(b"\x89PNG")

    async def go():
        async with TestServer(_mock_comfy(state), host="127.0.0.1") as server:
            c = ComfyClient(str(server.make_url("/")), poll_s=0.01)
            try:
                assert await c.ping()
                name = await c.upload_image(img, "animanga_x.png")
                assert name == "animanga_x.png"
                pid = await c.queue({"1": {"class_type": "X", "inputs": {}}})
                entry = await c.wait(pid, timeout=5)
                files = output_files(entry, "46")
                dest = await c.download(files[0], tmp_path / "out.webm")
                await c.free()
                try:
                    await c.queue({"1": {"class_type": "bad", "inputs": {}}})
                    raise AssertionError("debió fallar")
                except ComfyError:
                    pass
                return dest
            finally:
                await c.close()

    dest = asyncio.run(go())
    assert dest.read_bytes() == b"VIDEO"
    assert state["prompt"]["client_id"]
    assert state["view"]["filename"] == "x.webm" and state["view"]["type"] == "output"
    assert state["free"] == {"unload_models": True, "free_memory": True}
    assert state["polls"] >= 2


def test_ping_false_when_down():
    async def go():
        c = ComfyClient("http://127.0.0.1:9")
        try:
            return await c.ping()
        finally:
            await c.close()
    assert asyncio.run(go()) is False
