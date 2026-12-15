"""Cliente de Ollama y análisis de viñetas (fase 2, experimental).

- Texto (guion, traducir prompts): CPU, num_gpu=0, keep_alive=10m. No usa VRAM.
- Visión (leer viñetas): GPU con keep_alive=0 para soltar la VRAM al terminar.
  Antes de llamarlo, el pipeline libera ComfyUI con EngineManager.use("ollama_vision").
"""

from __future__ import annotations

import base64
import json
from pathlib import Path

import aiohttp

MOTION_PROMPT = (
    "You are looking at one manga panel. Write ONE short English sentence describing subtle, "
    "natural motion for an image-to-video model (for example breathing, hair moving, blinking, "
    "slow camera push in). Do not describe text or speech bubbles. "
    'Answer only JSON: {"prompt": "..."}'
)


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, url: str, vision_model: str, text_model: str):
        self.url = url.rstrip("/")
        self.vision_model = vision_model
        self.text_model = text_model

    async def ping(self) -> bool:
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as s:
                async with s.get(f"{self.url}/api/tags") as r:
                    return r.status == 200
        except Exception:
            return False

    async def list_models(self) -> list[str]:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(f"{self.url}/api/tags") as r:
                data = await r.json()
        return [m.get("name", "") for m in data.get("models", [])]

    async def generate(self, prompt: str, images: list[Path] | None = None,
                       want_json: bool = True) -> str:
        vision = bool(images)
        body = {
            "model": self.vision_model if vision else self.text_model,
            "prompt": prompt,
            "stream": False,
            "options": ({"num_gpu": 99, "num_ctx": 4096} if vision else {"num_gpu": 0}),
            "keep_alive": 0 if vision else "10m",
        }
        if want_json:
            body["format"] = "json"
        if images:
            body["images"] = [base64.b64encode(p.read_bytes()).decode() for p in images]
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=300)) as s:
            async with s.post(f"{self.url}/api/generate", json=body) as r:
                if r.status != 200:
                    raise OllamaError(f"Ollama respondió {r.status}: {await r.text()}")
                data = await r.json()
        return data.get("response", "")

    async def suggest_motion_prompt(self, panel: Path) -> str:
        raw = await self.generate(MOTION_PROMPT, images=[panel])
        try:
            prompt = json.loads(raw).get("prompt", "").strip()
        except (json.JSONDecodeError, AttributeError) as exc:
            raise OllamaError(f"Respuesta no es JSON válido: {raw[:200]}") from exc
        if not prompt:
            raise OllamaError("El modelo no devolvió un prompt")
        return prompt

    async def read_dialogue(self, panel: Path) -> list[dict]:
        """Transcribe los globos de una viñeta (fase 2: subtítulos y narración)."""
        raise NotImplementedError("Lectura de diálogos: pendiente (ver roadmap en README)")


class FakeOllamaClient:
    """Respuestas fijas para pruebas."""

    def __init__(self, *_, **__):
        self.calls = 0

    async def ping(self) -> bool:
        return True

    async def list_models(self) -> list[str]:
        return ["qwen3-vl:8b-instruct", "qwen3:8b"]

    async def suggest_motion_prompt(self, panel: Path) -> str:
        self.calls += 1
        return "the character breathes gently while the camera slowly pushes in"

    async def read_dialogue(self, panel: Path) -> list[dict]:
        raise NotImplementedError
