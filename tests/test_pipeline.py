import asyncio

from animanga import ffmpeg
from animanga.check import run_checks
from animanga.comfy.fake import FakeComfyClient
from animanga.engines import EngineManager
from animanga.pipeline import Renderer
from animanga.project import Project
from animanga.vision.ollama import FakeOllamaClient

from .conftest import needs_ffmpeg


def test_engine_manager_frees_only_on_switch():
    async def go():
        comfy = FakeComfyClient()
        em = EngineManager(comfy)
        await em.use("wan22_14b_gguf")
        await em.use("wan22_14b_gguf")
        await em.use("ollama_text")      # CPU: no libera
        assert comfy.free_calls == 0
        await em.use("ollama_vision")
        await em.use("wan22_14b_gguf")
        assert comfy.free_calls == 2
        await comfy.close()
    asyncio.run(go())


def test_check_reports_missing(cfg):
    async def go(comfy):
        try:
            return await run_checks(cfg, comfy, FakeOllamaClient())
        finally:
            await comfy.close()
    ok = asyncio.run(go(FakeComfyClient(models=cfg["models"])))
    assert not [i for i in ok if i.level == "error" and "ffmpeg" not in i.text]
    missing = asyncio.run(go(FakeComfyClient(
        models=cfg["models"], missing_nodes={"UnetLoaderGGUF"},
        missing_models={cfg["models"]["wan22_14b_gguf"]["lora_low"]})))
    texts = " ".join(i.text for i in missing if i.level == "error")
    assert "UnetLoaderGGUF" in texts and "lora_low" in texts


@needs_ffmpeg
def test_end_to_end_with_fake_comfy(cfg, sample_pages):
    proj = Project.create(cfg_projects(cfg), "Prueba e2e", [sample_pages[0]], cfg)
    assert len(proj.panels) == 5
    panels = proj.panels
    panels[0].update(mode="wan", transition="wan")   # IA + transición A→B con IA
    panels[1].update(mode="wan", transition="fade")
    panels[2].update(transition="flash")
    panels[3].update(mode="static")
    proj.update_panels(panels, cfg)

    async def go():
        comfy = FakeComfyClient(models=cfg["models"])
        try:
            r = Renderer(cfg, comfy)
            msgs = []
            out = await r.render(proj, lambda d, t, m: msgs.append(m))
            return out, comfy.queued, msgs
        finally:
            await comfy.close()

    out, queued, msgs = asyncio.run(go())
    kinds = [next(n["class_type"] for n in g.values() if n["class_type"].startswith("Wan"))
             for g in queued]
    assert kinds == ["WanImageToVideo", "WanFirstLastFrameToVideo", "WanImageToVideo"]
    info = ffmpeg.probe(out)
    assert (info["width"], info["height"]) == (320, 180)
    # 2 clips Wan de 1 s (17 cuadros a 16 fps) + transición de 2 s + 3 clips de 1 s - 2 transiciones
    assert 5.5 < info["duration"] < 7.5
    assert msgs[-1] == "Listo"
    assert proj.path("render", "p001_bubbles.png").exists()

    # Segundo render: todo sale de caché, no se vuelve a llamar a ComfyUI.
    async def again():
        comfy = FakeComfyClient(models=cfg["models"])
        try:
            await Renderer(cfg, comfy).render(proj)
            return comfy.queued
        finally:
            await comfy.close()
    assert asyncio.run(again()) == []


@needs_ffmpeg
def test_5b_profile_falls_back_to_fade(cfg, sample_pages):
    cfg["video"]["profile"] = "wan22_5b"
    proj = Project.create(cfg_projects(cfg), "cinco b", [sample_pages[1]], cfg)
    panels = proj.panels[:2]
    panels[0].update(mode="wan", transition="wan")
    proj.update_panels(panels, cfg)

    async def go():
        comfy = FakeComfyClient(models=cfg["models"])
        try:
            await Renderer(cfg, comfy).render(proj)
            return comfy.queued
        finally:
            await comfy.close()
    queued = asyncio.run(go())
    assert len(queued) == 1 and queued[0]["20"]["class_type"] == "Wan22ImageToVideoLatent"


def cfg_projects(cfg):
    from animanga.config import workspace_dir
    p = workspace_dir(cfg) / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p
