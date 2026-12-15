"""`animanga check`: revisa ffmpeg, ComfyUI (nodos y modelos) y Ollama."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from .comfy import workflows


@dataclass
class Item:
    level: str   # ok | warn | error
    text: str


def _options(info: dict, node: str, inp: str) -> list[str]:
    spec = info.get(node, {}).get("input", {})
    for group in ("required", "optional"):
        value = spec.get(group, {}).get(inp)
        if value and isinstance(value[0], list):
            return value[0]
    return []


async def run_checks(cfg: dict, comfy, ollama) -> list[Item]:
    items: list[Item] = []
    for tool in ("ffmpeg", "ffprobe"):
        items.append(Item("ok", f"{tool} encontrado") if shutil.which(tool)
                     else Item("error", f"{tool} no está en el PATH"))

    profile = cfg["video"]["profile"]
    if not await comfy.ping():
        items.append(Item("error", f"ComfyUI no responde en {cfg['comfyui']['url']}"))
    else:
        where = "simulado (modo falso)" if cfg["comfyui"].get("fake") else cfg["comfyui"]["url"]
        items.append(Item("ok", f"ComfyUI responde: {where}"))
        info = await comfy.object_info()
        missing = [n for n in workflows.required_nodes(profile) if n not in info]
        if missing:
            hint = " (instala ComfyUI-GGUF)" if "UnetLoaderGGUF" in missing else ""
            items.append(Item("error", f"Faltan nodos para {profile}: {', '.join(missing)}{hint}"))
        else:
            items.append(Item("ok", f"Nodos de {profile} disponibles"))
        for key, (node, inp) in workflows.MODEL_INPUTS[profile].items():
            fname = cfg["models"][profile][key]
            if node not in info:
                continue
            if fname in _options(info, node, inp):
                items.append(Item("ok", f"Modelo {key}: {fname}"))
            else:
                items.append(Item("error", f"Falta el modelo {key}: {fname} (ver docs/modelos.md)"))

    if not await ollama.ping():
        items.append(Item("warn", f"Ollama no responde en {cfg['ollama']['url']} "
                                  "(solo se usa en funciones experimentales)"))
    else:
        names = await ollama.list_models()
        vm = cfg["ollama"]["vision_model"]
        if vm in names:
            items.append(Item("ok", f"Ollama con {vm}"))
        else:
            items.append(Item("warn", f"Ollama responde pero falta {vm} (ollama pull {vm})"))
    return items
