"""Genera páginas de manga sintéticas para pruebas y demos.

Todo se dibuja con código: no hay arte con derechos de autor en el repo.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

# Layout clásico de manga (coordenadas en una página de 1000x1400, orden rtl esperado).
DEFAULT_LAYOUT = [
    (530, 40, 430, 420),   # 1: arriba derecha
    (40, 40, 450, 420),    # 2: arriba izquierda
    (40, 500, 920, 380),   # 3: fila completa
    (530, 920, 430, 440),  # 4: abajo derecha
    (40, 920, 450, 440),   # 5: abajo izquierda
]


def _draw_character(img: np.ndarray, box, rng: np.random.Generator) -> None:
    x, y, w, h = box
    cx, cy = x + w // 2 + int(rng.integers(-w // 6, w // 6)), y + int(h * 0.55)
    r = max(20, min(w, h) // 6)
    cv2.circle(img, (cx, cy - r), r, (40, 40, 40), 3)                     # cabeza
    cv2.line(img, (cx - r // 2, cy - r - 5), (cx - r // 4, cy - r - 5), (20, 20, 20), 4)
    cv2.line(img, (cx + r // 4, cy - r - 5), (cx + r // 2, cy - r - 5), (20, 20, 20), 4)
    cv2.ellipse(img, (cx, cy + int(1.6 * r)), (r, int(1.4 * r)), 0, 180, 360, (40, 40, 40), 3)
    for _ in range(6):  # líneas de fondo tipo acción
        x1 = int(rng.integers(x + 50, x + w - 50))
        x2 = int(np.clip(x1 + rng.integers(-40, 40), x + 8, x + w - 8))
        cv2.line(img, (x1, y + 8), (x2, y + h // 4), (120, 120, 120), 1)


def _draw_bubble(img: np.ndarray, box, text: str) -> tuple[int, int, int, int]:
    x, y, w, h = box
    bw, bh = int(w * 0.36), int(h * 0.22)
    cx, cy = x + int(w * 0.24), y + int(h * 0.2)
    cv2.ellipse(img, (cx, cy), (bw // 2, bh // 2), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(img, (cx, cy), (bw // 2, bh // 2), 0, 0, 360, (0, 0, 0), 2)
    scale = max(0.4, bh / 140)
    for i, word in enumerate(text.split()[:3]):
        (tw, th), _ = cv2.getTextSize(word, cv2.FONT_HERSHEY_SIMPLEX, scale, 2)
        ty = cy - bh // 4 + i * int(th * 1.5) + th // 2
        cv2.putText(img, word, (cx - tw // 2, ty), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 2)
    return (cx - bw // 2, cy - bh // 2, bw, bh)


def make_page(layout=None, seed: int = 0, bubbles: bool = True,
              size: tuple[int, int] = (1000, 1400)) -> tuple[np.ndarray, list, list]:
    """Devuelve (imagen BGR, cajas de viñetas en orden rtl, cajas de globos)."""
    rng = np.random.default_rng(seed)
    w, h = size
    sx, sy = w / 1000, h / 1400
    layout = layout or DEFAULT_LAYOUT
    img = np.full((h, w, 3), 255, np.uint8)
    panels, bubble_boxes = [], []
    for i, (x, y, bw, bh) in enumerate(layout):
        box = (int(x * sx), int(y * sy), int(bw * sx), int(bh * sy))
        bx, by, bww, bhh = box
        cv2.rectangle(img, (bx, by), (bx + bww - 1, by + bhh - 1), (0, 0, 0), 4)
        _draw_character(img, box, rng)
        if bubbles and i % 2 == 0:
            bubble_boxes.append(_draw_bubble(img, box, "HOLA MUNDO"))
        panels.append(box)
    return img, panels, bubble_boxes


def write_sample_pages(dest: Path, count: int = 2) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        img, _, _ = make_page(seed=i)
        p = dest / f"sample_{i + 1:02d}.png"
        cv2.imwrite(str(p), img)
        paths.append(p)
    return paths
