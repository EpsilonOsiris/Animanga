"""Proyectos: páginas importadas, viñetas detectadas y ajustes por viñeta.

Estructura en disco (dentro de workspace/projects/<slug>/):
  project.json   estado editable (viñetas, orden, modo, prompt, transición)
  pages/         páginas normalizadas a PNG
  panels/        recortes de cada viñeta
  clips/         un clip por viñeta (y transiciones con IA)
  render/        archivos intermedios de la exportación
  output/        video final
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path
from typing import Any

import cv2

from . import importer, panels as panels_mod

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MODES = ("kenburns", "wan", "static")
PANEL_TRANSITIONS = ("cut", "fade", "flash", "wan")


def slugify(name: str) -> str:
    norm = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")[:48]
    return slug or f"proyecto-{int(time.time())}"


class Project:
    def __init__(self, root: Path, data: dict[str, Any]):
        self.root = root
        self.data = data

    # ---- rutas -------------------------------------------------------------
    @property
    def slug(self) -> str:
        return self.data["slug"]

    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    @property
    def panels(self) -> list[dict]:
        return self.data["panels"]

    # ---- persistencia --------------------------------------------------------
    def save(self) -> None:
        tmp = self.path("project.json.tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path("project.json"))

    @classmethod
    def load(cls, projects_dir: Path, slug: str) -> "Project":
        if not SLUG_RE.match(slug):
            raise ValueError("Nombre de proyecto inválido")
        root = projects_dir / slug
        f = root / "project.json"
        if not f.is_file():
            raise FileNotFoundError(f"No existe el proyecto {slug}")
        return cls(root, json.loads(f.read_text(encoding="utf-8-sig")))

    @classmethod
    def create(cls, projects_dir: Path, name: str, files: list[Path], cfg: dict) -> "Project":
        base = slugify(name)
        slug, n = base, 2
        while (projects_dir / slug).exists():
            slug, n = f"{base}-{n}", n + 1
        root = projects_dir / slug
        for sub in ("pages", "panels", "clips", "render", "output"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        try:
            pages = importer.import_pages(files, root / "pages")
        except Exception:
            import shutil
            shutil.rmtree(root, ignore_errors=True)
            raise
        data = {
            "version": 1,
            "name": name,
            "slug": slug,
            "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "direction": cfg["reading"]["direction"],
            "pages": pages,
            "panels": [],
            "output": None,
        }
        proj = cls(root, data)
        proj.detect(cfg)
        return proj

    # ---- viñetas -------------------------------------------------------------
    def detect(self, cfg: dict, direction: str | None = None) -> None:
        direction = direction or self.data.get("direction") or cfg["reading"]["direction"]
        self.data["direction"] = direction
        params = panels_mod.DetectParams(min_area_ratio=float(cfg["reading"]["min_panel_area"]))
        out = []
        for page in self.data["pages"]:
            img = cv2.imread(str(self.path("pages", page["file"])))
            boxes = panels_mod.order_panels(panels_mod.detect_panels(img, params), direction)
            for box in boxes:
                out.append(self._new_panel(len(out), page["index"], box, img, cfg))
        self.data["panels"] = out
        self.save()

    def _new_panel(self, idx: int, page: int, box, page_img, cfg: dict) -> dict:
        x, y, w, h = map(int, box)
        bubbles = []
        if cfg["reading"].get("detect_bubbles", True):
            crop = page_img[y:y + h, x:x + w]
            bubbles = [list(map(int, b["box"])) for b in panels_mod.detect_bubbles(crop)]
        return {
            "id": f"p{idx + 1:03d}",
            "page": page,
            "box": [x, y, w, h],
            "mode": cfg["video"]["default_mode"],
            "effect": cfg["video"]["kenburns_effect"],
            "seconds": float(cfg["video"]["default_seconds"]),
            "prompt": "",
            "bubbles": bubbles,
            "overlay_bubbles": True,
            "transition": cfg["output"]["default_transition"],
        }

    def update_panels(self, new_panels: list[dict], cfg: dict) -> None:
        """Reemplaza la lista de viñetas validando cada campo (viene de la UI)."""
        pages = {p["index"]: p for p in self.data["pages"]}
        clean = []
        for i, p in enumerate(new_panels):
            page = int(p["page"])
            if page not in pages:
                raise ValueError(f"Página inválida en la viñeta {i + 1}")
            pw, ph = pages[page]["width"], pages[page]["height"]
            x, y, w, h = (int(v) for v in p["box"])
            x, y = max(0, min(x, pw - 1)), max(0, min(y, ph - 1))
            w, h = max(8, min(w, pw - x)), max(8, min(h, ph - y))
            mode = p.get("mode", cfg["video"]["default_mode"])
            if mode not in MODES:
                raise ValueError(f"Modo inválido: {mode}")
            transition = p.get("transition", "cut")
            if transition not in PANEL_TRANSITIONS:
                raise ValueError(f"Transición inválida: {transition}")
            seconds = float(p.get("seconds", cfg["video"]["default_seconds"]))
            if not 0.5 <= seconds <= 20:
                raise ValueError("La duración debe estar entre 0.5 y 20 segundos")
            bubbles = []
            for b in p.get("bubbles", []):
                bx, by, bw, bh = (int(v) for v in b)
                if bw > 2 and bh > 2:
                    bubbles.append([max(0, bx), max(0, by), min(bw, w), min(bh, h)])
            clean.append({
                "id": f"p{i + 1:03d}",
                "page": page,
                "box": [x, y, w, h],
                "mode": mode,
                "effect": str(p.get("effect", "auto"))[:32],
                "seconds": seconds,
                "prompt": str(p.get("prompt", ""))[:2000],
                "bubbles": bubbles,
                "overlay_bubbles": bool(p.get("overlay_bubbles", True)),
                "transition": transition,
            })
        self.data["panels"] = clean
        self.save()

    def panel_image(self, panel: dict) -> Path:
        """Recorta la viñeta de su página (con caché por caja)."""
        x, y, w, h = panel["box"]
        dest = self.path("panels", f"{panel['id']}_{x}_{y}_{w}_{h}.png")
        if not dest.exists():
            page = self.data["pages"][panel["page"]]
            img = cv2.imread(str(self.path("pages", page["file"])))
            cv2.imwrite(str(dest), img[y:y + h, x:x + w])
        return dest


def list_projects(projects_dir: Path) -> list[dict]:
    out = []
    if not projects_dir.exists():
        return out
    for d in sorted(projects_dir.iterdir()):
        f = d / "project.json"
        if f.is_file() and SLUG_RE.match(d.name):
            try:
                data = json.loads(f.read_text(encoding="utf-8-sig"))
            except json.JSONDecodeError:
                continue
            out.append({"slug": data["slug"], "name": data["name"],
                        "pages": len(data["pages"]), "panels": len(data["panels"]),
                        "output": data.get("output")})
    return out
