"""Cliente falso de ComfyUI: sin GPU, para CI y para probar la UI.

Valida los grafos igual que lo haría ComfyUI con los nodos conocidos y genera un
video de prueba (un zoom suave sobre la imagen de entrada) con el ancho, alto,
número de cuadros y fps que pide el grafo. Así el pipeline completo corre de
punta a punta sin modelos.
"""

from __future__ import annotations

import shutil
import tempfile
import uuid
from pathlib import Path

from .. import ffmpeg
from .client import ComfyError
from .workflows import MODEL_INPUTS, OUTPUT_NODE, REQUIRED_NODES, validate_graph


class FakeComfyClient:
    def __init__(self, models: dict | None = None, missing_nodes: set[str] | None = None,
                 missing_models: set[str] | None = None):
        self.dir = Path(tempfile.mkdtemp(prefix="animanga-fake-comfy-"))
        (self.dir / "input").mkdir()
        (self.dir / "output").mkdir()
        self.models = models or {}
        self.missing_nodes = missing_nodes or set()
        self.missing_models = missing_models or set()
        self.history: dict[str, dict] = {}
        self.queued: list[dict] = []
        self.free_calls = 0

    # ---- información -------------------------------------------------------
    async def ping(self) -> bool:
        return True

    def _known_nodes(self) -> set[str]:
        nodes = set()
        for names in REQUIRED_NODES.values():
            nodes.update(names)
        return nodes - self.missing_nodes

    async def object_info(self, node: str | None = None) -> dict:
        info: dict = {}
        files_by_input: dict[tuple[str, str], set[str]] = {}
        for profile, mapping in MODEL_INPUTS.items():
            for key, (cls, inp) in mapping.items():
                fname = self.models.get(profile, {}).get(key)
                if fname and fname not in self.missing_models:
                    files_by_input.setdefault((cls, inp), set()).add(fname)
        for cls in self._known_nodes():
            required = {}
            for (c, inp), files in files_by_input.items():
                if c == cls:
                    required[inp] = [sorted(files)]
            info[cls] = {"input": {"required": required}, "name": cls}
        if node:
            return {node: info[node]} if node in info else {}
        return info

    # ---- ejecución ---------------------------------------------------------
    async def upload_image(self, path: Path, name: str | None = None) -> str:
        name = name or path.name
        shutil.copy(path, self.dir / "input" / name)
        return name

    async def queue(self, graph: dict) -> str:
        validate_graph(graph)
        known = self._known_nodes()
        for nid, node in graph.items():
            if node["class_type"] not in known:
                raise ComfyError(f"Nodo desconocido en el grafo: {node['class_type']} (id {nid})")
        pid = uuid.uuid4().hex
        self.queued.append(graph)
        self.history[pid] = self._render(graph)
        return pid

    def _render(self, graph: dict) -> dict:
        cond = next(n for n in graph.values()
                    if n["class_type"] in ("WanImageToVideo", "WanFirstLastFrameToVideo",
                                           "Wan22ImageToVideoLatent"))["inputs"]
        save = graph[OUTPUT_NODE]["inputs"]
        start_ref = cond["start_image"][0]
        image = graph[start_ref]["inputs"]["image"].split("/")[-1]
        src = self.dir / "input" / image
        if not src.exists():
            raise ComfyError(f"La imagen {image} no se subió")
        w, h, n, fps = cond["width"], cond["height"], cond["length"], save["fps"]
        fname = f"{uuid.uuid4().hex[:8]}.webm"
        out = self.dir / "output" / fname
        ffmpeg.run([
            "-loop", "1", "-i", src,
            "-vf", f"scale={w * 2}:{h * 2},zoompan=z='1+0.05*on/{max(1, n - 1)}':"
                   f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s={w}x{h}:fps={fps}",
            "-frames:v", n, "-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8",
            "-b:v", "0", "-crf", "40", out,
        ])
        return {"status": {"status_str": "success", "completed": True},
                "outputs": {OUTPUT_NODE: {"images": [
                    {"filename": fname, "subfolder": "", "type": "output"}]}}}

    async def wait(self, prompt_id: str, timeout: float = 900) -> dict:
        if prompt_id not in self.history:
            raise ComfyError("prompt desconocido")
        return self.history[prompt_id]

    async def download(self, file_info: dict, dest: Path) -> Path:
        shutil.copy(self.dir / "output" / file_info["filename"], dest)
        return dest

    async def free(self) -> None:
        self.free_calls += 1

    async def close(self) -> None:
        shutil.rmtree(self.dir, ignore_errors=True)
