"""Servidor web local (aiohttp) con la UI y una API JSON."""

from __future__ import annotations

import asyncio
import re
import shutil
import traceback
import uuid
from pathlib import Path

from aiohttp import web

from . import importer
from .check import run_checks
from .clients import make_comfy, make_ollama
from .config import workspace_dir
from .engines import EngineManager
from .pipeline import Renderer
from .project import Project, list_projects

WEB_DIR = Path(__file__).with_name("web")
MAX_UPLOAD = 1500 * 1024 * 1024
ALLOWED_UPLOAD = importer.IMAGE_EXTS | importer.ARCHIVE_EXTS


class App:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.ws = workspace_dir(cfg)
        self.projects_dir = self.ws / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)
        self.comfy = make_comfy(cfg)
        self.ollama = make_ollama(cfg)
        self.engines = EngineManager(self.comfy)
        self.jobs: dict[str, dict] = {}
        self.gpu_lock = asyncio.Lock()   # un trabajo de GPU a la vez

    def project(self, slug: str) -> Project:
        try:
            return Project.load(self.projects_dir, slug)
        except (FileNotFoundError, ValueError) as exc:
            raise web.HTTPNotFound(text=str(exc)) from exc


STATE = web.AppKey("state", App)


@web.middleware
async def local_only(request: web.Request, handler):
    """Protección básica para un servidor local: evita DNS rebinding y CSRF."""
    cfg = request.app[STATE].cfg
    host = cfg["server"]["host"]
    if host in ("127.0.0.1", "localhost", "::1"):
        req_host = (request.host or "").rsplit(":", 1)[0].strip("[]")
        if req_host not in ("127.0.0.1", "localhost", "::1"):
            raise web.HTTPForbidden(text="Host no permitido")
    origin = request.headers.get("Origin")
    if origin and request.method not in ("GET", "HEAD"):
        if origin.split("//", 1)[-1] != request.host:
            raise web.HTTPForbidden(text="Origen no permitido")
    return await handler(request)


def json_error(msg: str, status: int = 400) -> web.Response:
    return web.json_response({"error": msg}, status=status)


routes = web.RouteTableDef()


@routes.get("/")
async def index(_):
    return web.FileResponse(WEB_DIR / "index.html")


@routes.get("/api/status")
async def status(request):
    s: App = request.app[STATE]
    return web.json_response({
        "comfyui": await s.comfy.ping(),
        "ollama": await s.ollama.ping(),
        "fake": bool(s.cfg["comfyui"].get("fake")),
        "profile": s.cfg["video"]["profile"],
        "preset": s.cfg["video"]["preset"],
        "direction": s.cfg["reading"]["direction"],
    })


@routes.get("/api/check")
async def check(request):
    s: App = request.app[STATE]
    items = await run_checks(s.cfg, s.comfy, s.ollama)
    return web.json_response([i.__dict__ for i in items])


@routes.get("/api/projects")
async def projects(request):
    s: App = request.app[STATE]
    return web.json_response(list_projects(s.projects_dir))


@routes.post("/api/projects")
async def create_project(request):
    s: App = request.app[STATE]
    tmp = s.ws / "uploads" / uuid.uuid4().hex
    tmp.mkdir(parents=True)
    name, files, total = "manga", [], 0
    try:
        reader = await request.multipart()
        while (part := await reader.next()) is not None:
            if part.name == "name":
                name = (await part.text()).strip()[:80] or "manga"
            elif part.name == "files" and part.filename:
                fname = Path(part.filename).name
                ext = Path(fname).suffix.lower()
                if ext not in ALLOWED_UPLOAD:
                    return json_error(f"Formato no soportado: {fname}")
                safe = re.sub(r"[^\w.\-]", "_", fname)[:120]
                dest = tmp / f"{len(files):04d}_{safe}"
                with open(dest, "wb") as fh:
                    while chunk := await part.read_chunk(1 << 20):
                        total += len(chunk)
                        if total > MAX_UPLOAD:
                            return json_error("La subida es demasiado grande", 413)
                        fh.write(chunk)
                files.append(dest)
        if not files:
            return json_error("No se recibió ningún archivo")
        files.sort(key=lambda p: importer.natural_key(p.name.split("_", 1)[1]))
        proj = await asyncio.to_thread(Project.create, s.projects_dir, name, files, s.cfg)
        return web.json_response(proj.data)
    except importer.ImportErrorAnimanga as exc:
        return json_error(str(exc))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@routes.get("/api/projects/{slug}")
async def get_project(request):
    return web.json_response(request.app[STATE].project(request.match_info["slug"]).data)


@routes.put("/api/projects/{slug}")
async def put_project(request):
    s: App = request.app[STATE]
    proj = s.project(request.match_info["slug"])
    if request.content_type != "application/json":
        return json_error("Se esperaba JSON", 415)
    body = await request.json()
    try:
        if "panels" in body:
            proj.update_panels(body["panels"], s.cfg)
    except (ValueError, KeyError, TypeError) as exc:
        return json_error(f"Datos inválidos: {exc}")
    return web.json_response(proj.data)


@routes.post("/api/projects/{slug}/detect")
async def redetect(request):
    s: App = request.app[STATE]
    proj = s.project(request.match_info["slug"])
    body = await request.json() if request.can_read_body else {}
    direction = body.get("direction")
    if direction not in (None, "rtl", "ltr"):
        return json_error("direction debe ser rtl o ltr")
    await asyncio.to_thread(proj.detect, s.cfg, direction)
    return web.json_response(proj.data)


@routes.get("/api/projects/{slug}/pages/{index}")
async def page_image(request):
    proj = request.app[STATE].project(request.match_info["slug"])
    try:
        page = proj.data["pages"][int(request.match_info["index"])]
    except (ValueError, IndexError) as exc:
        raise web.HTTPNotFound() from exc
    return web.FileResponse(proj.path("pages", page["file"]))


@routes.get("/api/projects/{slug}/output")
async def output_video(request):
    proj = request.app[STATE].project(request.match_info["slug"])
    if not proj.data.get("output"):
        raise web.HTTPNotFound(text="Todavía no hay video")
    return web.FileResponse(proj.path("output", proj.data["output"]))


@routes.post("/api/projects/{slug}/render")
async def render(request):
    s: App = request.app[STATE]
    proj = s.project(request.match_info["slug"])
    if any(j["status"] == "running" for j in s.jobs.values()):
        return json_error("Ya hay un render en curso", 409)
    job_id = uuid.uuid4().hex[:12]
    job = {"id": job_id, "project": proj.slug, "status": "running",
           "done": 0, "total": len(proj.panels) + 1, "message": "En cola", "error": None}
    s.jobs[job_id] = job

    async def progress(done, total, msg):
        job.update(done=done, total=total, message=msg)

    async def run():
        try:
            async with s.gpu_lock:
                await Renderer(s.cfg, s.comfy, s.engines).render(proj, progress)
            job["status"] = "done"
        except Exception as exc:  # se reporta a la UI
            job.update(status="error", error=str(exc))
            traceback.print_exc()

    asyncio.create_task(run())
    return web.json_response(job)


@routes.get("/api/jobs/{job_id}")
async def get_job(request):
    job = request.app[STATE].jobs.get(request.match_info["job_id"])
    if not job:
        raise web.HTTPNotFound()
    return web.json_response(job)


@routes.post("/api/projects/{slug}/panels/{panel_id}/suggest")
async def suggest(request):
    """Experimental: sugiere un prompt de movimiento leyendo la viñeta con Ollama."""
    s: App = request.app[STATE]
    proj = s.project(request.match_info["slug"])
    panel = next((p for p in proj.panels if p["id"] == request.match_info["panel_id"]), None)
    if not panel:
        raise web.HTTPNotFound()
    try:
        async with s.gpu_lock:
            await s.engines.use("ollama_vision")
            prompt = await s.ollama.suggest_motion_prompt(proj.panel_image(panel))
    except Exception as exc:
        return json_error(f"No se pudo sugerir: {exc}", 502)
    return web.json_response({"prompt": prompt})


def build_app(cfg: dict) -> web.Application:
    app = web.Application(middlewares=[local_only], client_max_size=MAX_UPLOAD)
    state = App(cfg)
    app[STATE] = state
    app.add_routes(routes)
    app.router.add_static("/static/", WEB_DIR)

    async def on_cleanup(_):
        await state.comfy.close()

    app.on_cleanup.append(on_cleanup)
    return app


def serve(cfg: dict) -> None:
    host, port = cfg["server"]["host"], int(cfg["server"]["port"])
    print(f"Animanga en http://{host}:{port}  (config: {cfg.get('_source')})")
    if cfg["comfyui"].get("fake"):
        print("Modo falso: no se usa ComfyUI real, los clips de IA son simulados.")
    web.run_app(build_app(cfg), host=host, port=port, print=None)
