"""Crea los clientes reales o falsos según la configuración."""

from __future__ import annotations

from .comfy.client import ComfyClient
from .comfy.fake import FakeComfyClient
from .vision.ollama import FakeOllamaClient, OllamaClient


def make_comfy(cfg: dict):
    if cfg["comfyui"].get("fake"):
        return FakeComfyClient(models=cfg["models"])
    return ComfyClient(cfg["comfyui"]["url"])


def make_ollama(cfg: dict):
    o = cfg["ollama"]
    if o.get("fake"):
        return FakeOllamaClient()
    return OllamaClient(o["url"], o["vision_model"], o["text_model"])
