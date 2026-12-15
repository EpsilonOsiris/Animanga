"""Constructores de grafos de la API de ComfyUI para Wan 2.2.

Los grafos usan el formato "API" de ComfyUI: {id: {"class_type": ..., "inputs": {...}}},
donde una conexión es [id_nodo, índice_salida].

Perfiles:
  - wan22_14b_gguf: Wan 2.2 I2V A14B (dos expertos high/low noise) en GGUF + LoRAs LightX2V.
    Soporta animar una viñeta (WanImageToVideo) y transiciones A→B (WanFirstLastFrameToVideo).
  - wan22_5b: Wan 2.2 TI2V 5B, un solo modelo, más ligero. Sin transición A→B nativa.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

OUTPUT_NODE = "46"

# Presets calibrados en una RTX de 16 GB (los tiempos varían según la GPU).
PRESETS_14B = {
    "fast":     {"lora": True,  "steps": 4,  "split": 2,  "cfg": 1.0, "shift": 5.0},
    "balanced": {"lora": True,  "steps": 8,  "split": 4,  "cfg": 1.0, "shift": 5.0},
    "quality":  {"lora": False, "steps": 20, "split": 10, "cfg": 3.5, "shift": 8.0},
}

RESOLUTION_AREA = {"480p": 832 * 480, "720p": 1280 * 720}


@dataclass(frozen=True)
class ProfileSpec:
    fps: int
    multiple: int        # ancho y alto deben ser múltiplos de esto
    max_frames: int
    supports_first_last: bool


PROFILES = {
    "wan22_14b_gguf": ProfileSpec(fps=16, multiple=16, max_frames=81, supports_first_last=True),
    "wan22_5b": ProfileSpec(fps=24, multiple=32, max_frames=121, supports_first_last=False),
}

REQUIRED_NODES = {
    "common": ["CLIPLoader", "VAELoader", "LoadImage", "CLIPTextEncode", "ModelSamplingSD3",
               "VAEDecode", "SaveWEBM"],
    "wan22_14b_gguf": ["UnetLoaderGGUF", "LoraLoaderModelOnly", "KSamplerAdvanced",
                       "WanImageToVideo", "WanFirstLastFrameToVideo"],
    "wan22_5b": ["UNETLoader", "KSampler", "Wan22ImageToVideoLatent"],
}

# Qué archivo de config.models se valida contra qué entrada de qué nodo.
MODEL_INPUTS = {
    "wan22_14b_gguf": {
        "unet_high": ("UnetLoaderGGUF", "unet_name"),
        "unet_low": ("UnetLoaderGGUF", "unet_name"),
        "lora_high": ("LoraLoaderModelOnly", "lora_name"),
        "lora_low": ("LoraLoaderModelOnly", "lora_name"),
        "text_encoder": ("CLIPLoader", "clip_name"),
        "vae": ("VAELoader", "vae_name"),
    },
    "wan22_5b": {
        "unet": ("UNETLoader", "unet_name"),
        "text_encoder": ("CLIPLoader", "clip_name"),
        "vae": ("VAELoader", "vae_name"),
    },
}


def required_nodes(profile: str) -> list[str]:
    return REQUIRED_NODES["common"] + REQUIRED_NODES[profile]


def wan_dims(width: int, height: int, resolution: str = "480p", multiple: int = 16) -> tuple[int, int]:
    """Ancho y alto con el aspecto de la viñeta, el área objetivo y múltiplos válidos."""
    if width <= 0 or height <= 0:
        raise ValueError("dimensiones inválidas")
    area = RESOLUTION_AREA[resolution]
    aspect = width / height
    # Wan se comporta mal con aspectos extremos; se recorta a 1:2.4 como mucho.
    aspect = max(1 / 2.4, min(2.4, aspect))
    w = int(round(math.sqrt(area * aspect) / multiple)) * multiple
    h = int(round(math.sqrt(area / aspect) / multiple)) * multiple
    floor = 256
    return max(floor, w), max(floor, h)


def wan_length(seconds: float, fps: int = 16, max_frames: int = 81) -> int:
    """Número de cuadros con la forma 4k+1 (requisito de Wan)."""
    frames = max(5, int(round(seconds * fps)))
    k = max(1, round((frames - 1) / 4))
    length = 4 * k + 1
    while length > max_frames:
        length -= 4
    return length


def _text_and_loaders(models: dict, prompt: str, negative: str) -> dict:
    return {
        "12": {"class_type": "CLIPLoader",
               "inputs": {"clip_name": models["text_encoder"], "type": "wan"}},
        "13": {"class_type": "VAELoader", "inputs": {"vae_name": models["vae"]}},
        "14": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["12", 0]}},
        "15": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["12", 0]}},
    }


def _output(prefix: str, fps: int) -> dict:
    return {
        "44": {"class_type": "VAEDecode", "inputs": {"samples": ["43", 0], "vae": ["13", 0]}},
        OUTPUT_NODE: {"class_type": "SaveWEBM",
                      "inputs": {"images": ["44", 0], "filename_prefix": prefix,
                                 "codec": "vp9", "fps": float(fps), "crf": 25.0}},
    }


def build_wan14b(models: dict, preset: str, prompt: str, negative: str, start_image: str,
                 width: int, height: int, length: int, seed: int,
                 end_image: str | None = None, prefix: str = "animanga/clip") -> dict:
    """Wan 2.2 I2V A14B. Con end_image usa WanFirstLastFrameToVideo (transición A→B)."""
    if preset not in PRESETS_14B:
        raise ValueError(f"preset desconocido: {preset}")
    p = PRESETS_14B[preset]
    _check_dims(width, height, length, multiple=16)
    g: dict = {
        "10": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": models["unet_high"]}},
        "11": {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": models["unet_low"]}},
    }
    g.update(_text_and_loaders(models, prompt, negative))
    high, low = ["10", 0], ["11", 0]
    if p["lora"]:
        g["30"] = {"class_type": "LoraLoaderModelOnly",
                   "inputs": {"model": high, "lora_name": models["lora_high"], "strength_model": 1.0}}
        g["31"] = {"class_type": "LoraLoaderModelOnly",
                   "inputs": {"model": low, "lora_name": models["lora_low"], "strength_model": 1.0}}
        high, low = ["30", 0], ["31", 0]
    g["40"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": high, "shift": p["shift"]}}
    g["41"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": low, "shift": p["shift"]}}
    g["16"] = {"class_type": "LoadImage", "inputs": {"image": start_image}}
    cond = {"positive": ["14", 0], "negative": ["15", 0], "vae": ["13", 0],
            "width": width, "height": height, "length": length, "batch_size": 1}
    if end_image:
        g["17"] = {"class_type": "LoadImage", "inputs": {"image": end_image}}
        g["20"] = {"class_type": "WanFirstLastFrameToVideo",
                   "inputs": {**cond, "start_image": ["16", 0], "end_image": ["17", 0]}}
    else:
        g["20"] = {"class_type": "WanImageToVideo", "inputs": {**cond, "start_image": ["16", 0]}}
    common = {"noise_seed": int(seed), "steps": p["steps"], "cfg": p["cfg"],
              "sampler_name": "euler", "scheduler": "simple",
              "positive": ["20", 0], "negative": ["20", 1]}
    g["42"] = {"class_type": "KSamplerAdvanced",
               "inputs": {**common, "model": ["40", 0], "latent_image": ["20", 2],
                          "add_noise": "enable", "start_at_step": 0, "end_at_step": p["split"],
                          "return_with_leftover_noise": "enable"}}
    g["43"] = {"class_type": "KSamplerAdvanced",
               "inputs": {**common, "model": ["41", 0], "latent_image": ["42", 0],
                          "add_noise": "disable", "start_at_step": p["split"],
                          "end_at_step": 10000, "return_with_leftover_noise": "disable"}}
    g.update(_output(prefix, PROFILES["wan22_14b_gguf"].fps))
    return g


def build_wan5b(models: dict, prompt: str, negative: str, start_image: str,
                width: int, height: int, length: int, seed: int,
                prefix: str = "animanga/clip", steps: int = 20, cfg: float = 5.0) -> dict:
    """Wan 2.2 TI2V 5B (imagen a video)."""
    _check_dims(width, height, length, multiple=32)
    g: dict = {"10": {"class_type": "UNETLoader",
                      "inputs": {"unet_name": models["unet"], "weight_dtype": "default"}}}
    g.update(_text_and_loaders(models, prompt, negative))
    g["40"] = {"class_type": "ModelSamplingSD3", "inputs": {"model": ["10", 0], "shift": 8.0}}
    g["16"] = {"class_type": "LoadImage", "inputs": {"image": start_image}}
    g["20"] = {"class_type": "Wan22ImageToVideoLatent",
               "inputs": {"vae": ["13", 0], "width": width, "height": height, "length": length,
                          "batch_size": 1, "start_image": ["16", 0]}}
    g["43"] = {"class_type": "KSampler",
               "inputs": {"model": ["40", 0], "seed": int(seed), "steps": steps, "cfg": cfg,
                          "sampler_name": "uni_pc", "scheduler": "simple",
                          "positive": ["14", 0], "negative": ["15", 0],
                          "latent_image": ["20", 0], "denoise": 1.0}}
    g.update(_output(prefix, PROFILES["wan22_5b"].fps))
    return g


def _check_dims(width: int, height: int, length: int, multiple: int) -> None:
    if width % multiple or height % multiple:
        raise ValueError(f"ancho y alto deben ser múltiplos de {multiple} (recibido {width}x{height})")
    if (length - 1) % 4:
        raise ValueError(f"length debe ser 4k+1 (recibido {length})")


def validate_graph(graph: dict) -> None:
    """Revisa que cada conexión apunte a un nodo existente."""
    for nid, node in graph.items():
        if "class_type" not in node or "inputs" not in node:
            raise ValueError(f"nodo {nid} mal formado")
        for name, value in node["inputs"].items():
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int):
                if str(value[0]) not in graph:
                    raise ValueError(f"nodo {nid}.{name} apunta a {value[0]}, que no existe")
