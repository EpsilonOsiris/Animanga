"""Gestión de VRAM entre motores.

Regla: nunca mezclar SDXL, Wan y Ollama con visión en la GPU al mismo tiempo.
Al cambiar de un motor de GPU a otro se llama a /free de ComfyUI. Entre dos
clips seguidos del mismo motor NO se libera (recargar Wan cuesta ~15-20 s).
Ollama solo-texto corre en CPU y no cuenta.
"""

from __future__ import annotations

GPU_ENGINES = {"wan22_14b_gguf", "wan22_5b", "sdxl", "ollama_vision"}


class EngineManager:
    def __init__(self, comfy):
        self.comfy = comfy
        self.current: str | None = None
        self.frees = 0

    async def use(self, engine: str) -> None:
        if engine not in GPU_ENGINES:
            return  # motores en CPU (ollama_text, ffmpeg) no tocan la VRAM
        if self.current is not None and self.current != engine:
            await self.comfy.free()
            self.frees += 1
        self.current = engine

    async def release(self) -> None:
        if self.current is not None:
            await self.comfy.free()
            self.frees += 1
            self.current = None
