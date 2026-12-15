"""Pipeline: viñetas → clips → video final."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Awaitable, Callable

import cv2
import numpy as np

from . import ffmpeg, kenburns, timeline
from .comfy import workflows
from .comfy.client import ComfyError, output_files
from .engines import EngineManager
from .panels import detect_bubbles
from .project import Project

Progress = Callable[[int, int, str], Awaitable[None] | None]


async def _report(cb: Progress | None, done: int, total: int, msg: str) -> None:
    if cb is None:
        return
    res = cb(done, total, msg)
    if hasattr(res, "__await__"):
        await res


def _key(*parts) -> str:
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _cached(clip: Path, key: str) -> bool:
    meta = clip.with_suffix(".json")
    return clip.exists() and meta.exists() and json.loads(meta.read_text()).get("key") == key


def _mark(clip: Path, key: str) -> None:
    clip.with_suffix(".json").write_text(json.dumps({"key": key}))


# ---- preparación de imágenes para Wan ---------------------------------------

def letterbox(img: np.ndarray, width: int, height: int, color=(255, 255, 255)):
    """Ajusta la imagen a width x height sin deformarla. Devuelve (imagen, escala, dx, dy)."""
    h, w = img.shape[:2]
    scale = min(width / w, height / h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    resized = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LANCZOS4)
    canvas = np.full((height, width, 3), color, np.uint8)
    dx, dy = (width - nw) // 2, (height - nh) // 2
    canvas[dy:dy + nh, dx:dx + nw] = resized
    return canvas, scale, dx, dy


def bubble_overlay(panel_img: np.ndarray, bubbles: list[list[int]], width: int, height: int) -> np.ndarray:
    """PNG RGBA del tamaño del clip con solo los globos originales visibles.

    Se usa la máscara exacta del globo cuando la detección automática lo
    reconoce; para cajas dibujadas a mano se usa una elipse inscrita.
    """
    boxed, scale, dx, dy = letterbox(panel_img, width, height)
    alpha_src = np.zeros(panel_img.shape[:2], np.uint8)
    detected = detect_bubbles(panel_img)
    for bx, by, bw, bh in bubbles:
        match = None
        for d in detected:
            x, y, w, h = d["box"]
            ix = max(0, min(bx + bw, x + w) - max(bx, x))
            iy = max(0, min(by + bh, y + h) - max(by, y))
            if ix * iy >= 0.5 * min(bw * bh, w * h):
                match = d
                break
        if match is not None:
            x, y, w, h = match["box"]
            alpha_src[y:y + h, x:x + w] = np.maximum(alpha_src[y:y + h, x:x + w], match["mask"])
        else:
            cv2.ellipse(alpha_src, (bx + bw // 2, by + bh // 2), (bw // 2, bh // 2),
                        0, 0, 360, 255, -1)
    alpha, _, _, _ = letterbox(cv2.cvtColor(alpha_src, cv2.COLOR_GRAY2BGR), width, height, (0, 0, 0))
    rgba = cv2.cvtColor(boxed, cv2.COLOR_BGR2BGRA)
    rgba[:, :, 3] = alpha[:, :, 0]
    return rgba


# ---- render ----------------------------------------------------------------

class Renderer:
    def __init__(self, cfg: dict, comfy, engines: EngineManager | None = None):
        self.cfg = cfg
        self.comfy = comfy
        self.engines = engines or EngineManager(comfy)
        self.profile = cfg["video"]["profile"]
        self.spec = workflows.PROFILES[self.profile]
        self.models = cfg["models"][self.profile]

    def _wan_size(self, panel: dict) -> tuple[int, int]:
        _, _, w, h = panel["box"]
        return workflows.wan_dims(w, h, self.cfg["video"]["resolution"], self.spec.multiple)

    def _graph(self, start: str, end: str | None, w: int, h: int, length: int, prompt: str,
               prefix: str) -> dict:
        v = self.cfg["video"]
        neg = v["negative_prompt"]
        if self.profile == "wan22_14b_gguf":
            return workflows.build_wan14b(self.models, v["preset"], prompt, neg, start, w, h,
                                          length, v["seed"], end_image=end, prefix=prefix)
        if end is not None:
            raise ValueError("Este perfil no soporta transiciones A→B")
        return workflows.build_wan5b(self.models, prompt, neg, start, w, h, length, v["seed"],
                                     prefix=prefix)

    async def _run_wan(self, proj: Project, name: str, images: list[np.ndarray], w: int, h: int,
                       seconds: float, prompt: str) -> Path:
        await self.engines.use(self.profile)
        uploaded = []
        for i, img in enumerate(images):
            p = proj.path("render", f"{name}_in{i}.png")
            cv2.imwrite(str(p), img)
            uploaded.append(await self.comfy.upload_image(p, f"animanga_{proj.slug}_{p.name}"))
        length = workflows.wan_length(seconds, self.spec.fps, self.spec.max_frames)
        graph = self._graph(uploaded[0], uploaded[1] if len(uploaded) > 1 else None, w, h,
                            length, prompt, f"animanga/{proj.slug}_{name}")
        pid = await self.comfy.queue(graph)
        entry = await self.comfy.wait(pid, float(self.cfg["comfyui"]["timeout_s"]))
        files = output_files(entry, workflows.OUTPUT_NODE)
        if not files:
            raise ComfyError("ComfyUI terminó sin devolver el video")
        raw = proj.path("render", f"{name}_raw{Path(files[0]['filename']).suffix or '.webm'}")
        await self.comfy.download(files[0], raw)
        return raw

    async def render_panel(self, proj: Project, panel: dict, index: int) -> Path:
        out_cfg, v = self.cfg["output"], self.cfg["video"]
        clip = proj.path("clips", f"{panel['id']}.mp4")
        img_path = proj.panel_image(panel)
        mode = panel["mode"]
        if mode in ("kenburns", "static"):
            effect = "static" if mode == "static" else panel.get("effect", "auto")
            if effect == "auto":
                effect = kenburns.auto_effect(panel["box"][2], panel["box"][3], index,
                                              proj.data["direction"])
            key = _key("kb", panel["box"], effect, panel["seconds"], out_cfg["fps"])
            if not _cached(clip, key):
                kenburns.render_kenburns(img_path, clip, panel["seconds"], out_cfg["fps"],
                                         effect, out_cfg["crf"])
                _mark(clip, key)
            return clip

        # modo wan
        w, h = self._wan_size(panel)
        prompt = panel.get("prompt") or v["prompt"]
        overlay = panel.get("overlay_bubbles", True) and panel.get("bubbles")
        key = _key("wan", self.profile, v["preset"], v["resolution"], v["seed"], panel["box"],
                   panel["seconds"], prompt, v["negative_prompt"], self.models,
                   panel.get("bubbles") if overlay else None)
        if _cached(clip, key):
            return clip
        img = cv2.imread(str(img_path))
        boxed, _, _, _ = letterbox(img, w, h)
        raw = await self._run_wan(proj, panel["id"], [boxed], w, h, panel["seconds"], prompt)
        if overlay:
            png = proj.path("render", f"{panel['id']}_bubbles.png")
            cv2.imwrite(str(png), bubble_overlay(img, panel["bubbles"], w, h))
            ffmpeg.run(["-i", raw, "-i", png, "-filter_complex",
                        "[0:v][1:v]overlay=0:0:format=auto,format=yuv420p",
                        *ffmpeg.h264_args(out_cfg["crf"]), clip])
        else:
            ffmpeg.run(["-i", raw, *ffmpeg.h264_args(out_cfg["crf"]), clip])
        _mark(clip, key)
        return clip

    async def render_transition(self, proj: Project, a: dict, b: dict) -> Path | None:
        """Transición generada con IA entre dos viñetas (WanFirstLastFrameToVideo)."""
        if not self.spec.supports_first_last:
            return None
        v = self.cfg["video"]
        clip = proj.path("clips", f"{a['id']}_to_{b['id']}.mp4")
        w, h = self._wan_size(a)
        prompt = ("smooth cinematic transition between two manga panels, "
                  "consistent anime style, gentle camera movement")
        key = _key("flf", self.profile, v["preset"], v["resolution"], v["seed"], a["box"], b["box"])
        if _cached(clip, key):
            return clip
        img_a, _, _, _ = letterbox(cv2.imread(str(proj.panel_image(a))), w, h)
        img_b, _, _, _ = letterbox(cv2.imread(str(proj.panel_image(b))), w, h)
        raw = await self._run_wan(proj, f"{a['id']}_to_{b['id']}", [img_a, img_b], w, h, 2.0, prompt)
        ffmpeg.run(["-i", raw, *ffmpeg.h264_args(self.cfg["output"]["crf"]), clip])
        _mark(clip, key)
        return clip

    async def render(self, proj: Project, progress: Progress | None = None) -> Path:
        ffmpeg.ensure_available()
        panels = proj.panels
        if not panels:
            raise ValueError("El proyecto no tiene viñetas")
        segments: list[timeline.Segment] = []
        wan_trans = sum(1 for p in panels[:-1] if p["transition"] == "wan")
        total = len(panels) + wan_trans + 1
        done = 0
        for i, panel in enumerate(panels):
            await _report(progress, done, total, f"Viñeta {i + 1} de {len(panels)} ({panel['mode']})")
            clip = await self.render_panel(proj, panel, i)
            done += 1
            trans = panel["transition"]
            if trans == "wan" and i + 1 < len(panels):
                await _report(progress, done, total, f"Transición {i + 1}→{i + 2} con IA")
                tclip = await self.render_transition(proj, panel, panels[i + 1])
                done += 1
                if tclip is None:  # el perfil no lo soporta: fundido normal
                    segments.append(timeline.Segment(clip, "fade"))
                else:
                    segments.append(timeline.Segment(clip, "cut"))
                    segments.append(timeline.Segment(tclip, "cut"))
                continue
            segments.append(timeline.Segment(clip, "cut" if trans == "wan" else trans))
        await _report(progress, done, total, "Exportando video final")
        o = self.cfg["output"]
        out = proj.path("output", f"{proj.slug}.mp4")
        timeline.export(segments, out, proj.path("render", "timeline"), int(o["width"]),
                        int(o["height"]), int(o["fps"]), o["background"],
                        float(o["transition_s"]), int(o["crf"]))
        proj.data["output"] = out.name
        proj.save()
        await _report(progress, total, total, "Listo")
        return out
