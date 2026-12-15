"""Cliente HTTP mínimo para la API de ComfyUI."""

from __future__ import annotations

import asyncio
import time
import uuid
from pathlib import Path
from typing import Protocol

import aiohttp


class ComfyError(RuntimeError):
    pass


class ComfyAPI(Protocol):
    async def ping(self) -> bool: ...
    async def object_info(self, node: str | None = None) -> dict: ...
    async def upload_image(self, path: Path, name: str | None = None) -> str: ...
    async def queue(self, graph: dict) -> str: ...
    async def wait(self, prompt_id: str, timeout: float) -> dict: ...
    async def download(self, file_info: dict, dest: Path) -> Path: ...
    async def free(self) -> None: ...
    async def close(self) -> None: ...


class ComfyClient:
    def __init__(self, url: str, poll_s: float = 1.0):
        self.url = url.rstrip("/")
        self.client_id = uuid.uuid4().hex
        self.poll_s = poll_s
        self._session: aiohttp.ClientSession | None = None

    async def _s(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=120))
        return self._session

    async def close(self) -> None:
        if self._session and not self._session.closed:
            await self._session.close()

    async def ping(self) -> bool:
        try:
            s = await self._s()
            async with s.get(f"{self.url}/system_stats", timeout=aiohttp.ClientTimeout(total=5)) as r:
                return r.status == 200
        except (aiohttp.ClientError, asyncio.TimeoutError):
            return False

    async def object_info(self, node: str | None = None) -> dict:
        s = await self._s()
        path = f"/object_info/{node}" if node else "/object_info"
        async with s.get(self.url + path) as r:
            if r.status != 200:
                raise ComfyError(f"object_info respondió {r.status}")
            return await r.json()

    async def upload_image(self, path: Path, name: str | None = None) -> str:
        """Sube una imagen a la carpeta input/ de ComfyUI y devuelve el nombre para LoadImage."""
        s = await self._s()
        form = aiohttp.FormData()
        form.add_field("image", path.read_bytes(), filename=name or path.name,
                       content_type="image/png")
        form.add_field("type", "input")
        form.add_field("overwrite", "true")
        async with s.post(f"{self.url}/upload/image", data=form) as r:
            if r.status != 200:
                raise ComfyError(f"upload/image respondió {r.status}: {await r.text()}")
            data = await r.json()
        sub = data.get("subfolder")
        return f"{sub}/{data['name']}" if sub else data["name"]

    async def queue(self, graph: dict) -> str:
        s = await self._s()
        async with s.post(f"{self.url}/prompt",
                          json={"prompt": graph, "client_id": self.client_id}) as r:
            data = await r.json(content_type=None)
            if r.status != 200 or "prompt_id" not in data:
                raise ComfyError(f"ComfyUI rechazó el grafo: {data}")
            return data["prompt_id"]

    async def wait(self, prompt_id: str, timeout: float = 900) -> dict:
        s = await self._s()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            async with s.get(f"{self.url}/history/{prompt_id}") as r:
                if r.status == 200:
                    data = await r.json()
                    entry = data.get(prompt_id)
                    if entry:
                        status = entry.get("status", {})
                        if status.get("status_str") == "error":
                            raise ComfyError(f"Error en ComfyUI: {status.get('messages')}")
                        if status.get("completed", True):
                            return entry
            await asyncio.sleep(self.poll_s)
        raise ComfyError(f"Tiempo agotado esperando el prompt {prompt_id}")

    async def download(self, file_info: dict, dest: Path) -> Path:
        s = await self._s()
        params = {"filename": file_info["filename"],
                  "subfolder": file_info.get("subfolder", ""),
                  "type": file_info.get("type", "output")}
        async with s.get(f"{self.url}/view", params=params,
                         timeout=aiohttp.ClientTimeout(total=600)) as r:
            if r.status != 200:
                raise ComfyError(f"view respondió {r.status}")
            dest.write_bytes(await r.read())
        return dest

    async def free(self) -> None:
        s = await self._s()
        async with s.post(f"{self.url}/free",
                          json={"unload_models": True, "free_memory": True}) as r:
            if r.status != 200:
                raise ComfyError(f"/free respondió {r.status}")


def output_files(history_entry: dict, node_id: str) -> list[dict]:
    """Archivos que produjo un nodo de salida (SaveWEBM los reporta en 'images')."""
    out = history_entry.get("outputs", {}).get(node_id, {})
    files = []
    for key in ("images", "gifs", "videos"):
        files.extend(out.get(key, []))
    return files
