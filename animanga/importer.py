"""Importa páginas desde imágenes sueltas o archivos .cbz/.zip.

Todas las páginas se normalizan a PNG RGB numeradas (page_001.png, ...),
en orden natural de nombre de archivo, para que el resto del pipeline no
tenga que preocuparse por formatos.
"""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Iterable

from PIL import Image

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
ARCHIVE_EXTS = {".cbz", ".zip"}

# Límites contra archivos corruptos o maliciosos (zip bombs, imágenes gigantes).
MAX_PAGES = 2000
MAX_MEMBER_BYTES = 80 * 1024 * 1024
MAX_TOTAL_BYTES = 1500 * 1024 * 1024
MAX_PIXELS = 60_000_000

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


class ImportErrorAnimanga(ValueError):
    pass


def natural_key(name: str) -> list:
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _to_png(data: bytes, dest: Path) -> tuple[int, int]:
    try:
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            if im.width * im.height > MAX_PIXELS:
                raise ImportErrorAnimanga("Imagen demasiado grande")
            if im.mode in ("RGBA", "LA", "P"):
                rgba = im.convert("RGBA")
                bg = Image.new("RGB", rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                rgb = bg
            else:
                rgb = im.convert("RGB")
    except ImportErrorAnimanga:
        raise
    except Exception as exc:  # PIL lanza tipos muy variados
        raise ImportErrorAnimanga(f"No se pudo leer la imagen: {exc}") from exc
    rgb.save(dest, "PNG")
    return rgb.size


def _iter_archive(path: Path) -> Iterable[tuple[str, bytes]]:
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise ImportErrorAnimanga(f"{path.name} no es un .zip/.cbz válido") from exc
    with zf:
        members = [
            m for m in zf.infolist()
            if not m.is_dir()
            and PurePosixPath(m.filename).suffix.lower() in IMAGE_EXTS
            and not PurePosixPath(m.filename).name.startswith(".")
            and "__MACOSX" not in m.filename
        ]
        if len(members) > MAX_PAGES:
            raise ImportErrorAnimanga(f"Demasiadas páginas en {path.name} (máx. {MAX_PAGES})")
        total = sum(m.file_size for m in members)
        if total > MAX_TOTAL_BYTES:
            raise ImportErrorAnimanga(f"{path.name} es demasiado grande al descomprimir")
        members.sort(key=lambda m: natural_key(m.filename))
        for m in members:
            if m.file_size > MAX_MEMBER_BYTES:
                raise ImportErrorAnimanga(f"Página demasiado grande: {m.filename}")
            # Nunca se escribe con el nombre del zip: solo se leen bytes en memoria.
            with zf.open(m) as fh:
                data = fh.read(MAX_MEMBER_BYTES + 1)
            if len(data) > MAX_MEMBER_BYTES:
                raise ImportErrorAnimanga(f"Página demasiado grande: {m.filename}")
            yield m.filename, data


def collect_sources(paths: Iterable[Path]) -> list[tuple[str, bytes]]:
    """Devuelve (nombre, bytes) de cada página en orden de lectura."""
    loose: list[tuple[str, bytes]] = []
    archived: list[tuple[str, bytes]] = []
    for p in paths:
        p = Path(p)
        ext = p.suffix.lower()
        if ext in ARCHIVE_EXTS:
            archived.extend(_iter_archive(p))
        elif ext in IMAGE_EXTS:
            if p.stat().st_size > MAX_MEMBER_BYTES:
                raise ImportErrorAnimanga(f"Página demasiado grande: {p.name}")
            loose.append((p.name, p.read_bytes()))
        elif ext == ".pdf":
            raise ImportErrorAnimanga("PDF todavía no está soportado; conviértelo a imágenes o .cbz")
        else:
            raise ImportErrorAnimanga(f"Formato no soportado: {p.name}")
    loose.sort(key=lambda t: natural_key(t[0]))
    return archived + loose


def import_pages(paths: Iterable[Path], dest_dir: Path) -> list[dict]:
    """Importa y normaliza páginas en dest_dir. Devuelve la lista de páginas."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    sources = collect_sources(paths)
    if not sources:
        raise ImportErrorAnimanga("No se encontraron imágenes")
    if len(sources) > MAX_PAGES:
        raise ImportErrorAnimanga(f"Demasiadas páginas (máx. {MAX_PAGES})")
    pages = []
    for i, (name, data) in enumerate(sources, start=1):
        fname = f"page_{i:03d}.png"
        w, h = _to_png(data, dest_dir / fname)
        pages.append({"index": i - 1, "file": fname, "source": PurePosixPath(name).name,
                      "width": w, "height": h})
    return pages
