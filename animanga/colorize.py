"""Coloreado de viñetas en blanco y negro (fase 2, pendiente).

Plan: SDXL anime + ControlNet Union en modo lineart/canny para respetar cada
línea del dibujo, más IP-Adapter con una hoja de colores por personaje para
mantener la paleta entre viñetas, con semilla fija por escena. Usa el motor
"sdxl" de EngineManager para liberar Wan antes de cargar SDXL.

La interfaz queda definida para que la UI y el pipeline puedan engancharse.
"""

from __future__ import annotations

from pathlib import Path


async def colorize_panel(comfy, panel: Path, out: Path, *, prompt: str = "",
                         reference: Path | None = None, seed: int = 0) -> Path:
    raise NotImplementedError("Coloreado: pendiente (ver roadmap en README)")
