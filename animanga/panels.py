"""Detección de viñetas y orden de lectura con OpenCV.

Estrategia:
  1. Se calcula una máscara de "contenido" (todo lo que no es el color de los
     márgenes de la página; funciona con medianiles blancos o negros).
  2. Corte recursivo X-Y por medianiles rectos (el caso más común en manga).
  3. Dentro de cada pedazo se buscan contornos externos, que separan viñetas
     con medianiles inclinados.
  4. El orden de lectura se calcula también con corte X-Y sobre las cajas:
     filas de arriba a abajo y, dentro de cada fila, derecha→izquierda (rtl)
     o izquierda→derecha (ltr).

No es perfecto con maquetaciones muy libres; la UI permite corregir cajas.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

Box = tuple[int, int, int, int]  # x, y, w, h


@dataclass
class DetectParams:
    min_area_ratio: float = 0.015
    min_side_ratio: float = 0.04
    gutter_ratio: float = 0.006      # grosor mínimo de un medianil (fracción del lado)
    empty_tolerance: float = 0.004   # fracción de píxeles de contenido tolerada en un medianil
    max_depth: int = 8


def page_background(gray: np.ndarray) -> int:
    """Color dominante en el borde de la página (blanco en casi todo el manga)."""
    h, w = gray.shape
    b = max(2, min(h, w) // 100)
    border = np.concatenate([gray[:b].ravel(), gray[-b:].ravel(),
                             gray[:, :b].ravel(), gray[:, -b:].ravel()])
    return int(np.median(border))


def content_mask(gray: np.ndarray) -> np.ndarray:
    bg = page_background(gray)
    if bg >= 128:
        mask = gray < max(bg - 25, 100)
    else:
        mask = gray > min(bg + 40, 160)
    return mask.astype(np.uint8)


def _runs(empty: np.ndarray, min_len: int) -> list[tuple[int, int]]:
    """Tramos consecutivos de True con largo >= min_len (inicio, fin exclusivo)."""
    runs = []
    start = None
    for i, v in enumerate(empty):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= min_len:
                runs.append((start, i))
            start = None
    if start is not None and len(empty) - start >= min_len:
        runs.append((start, len(empty)))
    return runs


def _trim(mask: np.ndarray, box: Box) -> Box | None:
    x, y, w, h = box
    sub = mask[y:y + h, x:x + w]
    ys, xs = np.nonzero(sub)
    if len(xs) == 0:
        return None
    return (x + int(xs.min()), y + int(ys.min()),
            int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1))


def _xy_cut(mask: np.ndarray, box: Box, p: DetectParams, page_hw: tuple[int, int],
            depth: int = 0) -> list[Box]:
    trimmed = _trim(mask, box)
    if trimmed is None:
        return []
    x, y, w, h = trimmed
    if depth >= p.max_depth:
        return [trimmed]
    sub = mask[y:y + h, x:x + w]
    H, W = page_hw
    for axis in (0, 1):  # 0: cortes horizontales (filas), 1: verticales (columnas)
        length = h if axis == 0 else w
        other = w if axis == 0 else h
        profile = sub.sum(axis=1 if axis == 0 else 0)
        empty = profile <= max(1, int(other * p.empty_tolerance))
        min_gutter = max(3, int((H if axis == 0 else W) * p.gutter_ratio))
        cuts = [r for r in _runs(empty, min_gutter) if r[0] > 0 and r[1] < length]
        if not cuts:
            continue
        pieces = []
        prev = 0
        for a, b in cuts:
            pieces.append((prev, a))
            prev = b
        pieces.append((prev, length))
        out: list[Box] = []
        for a, b in pieces:
            if b - a <= 0:
                continue
            child = (x, y + a, w, b - a) if axis == 0 else (x + a, y, b - a, h)
            out.extend(_xy_cut(mask, child, p, page_hw, depth + 1))
        return out
    return [trimmed]


def _contour_split(mask: np.ndarray, box: Box, min_area: float) -> list[Box]:
    x, y, w, h = box
    sub = (mask[y:y + h, x:x + w] * 255).astype(np.uint8)
    sub = cv2.morphologyEx(sub, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(sub, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        bx, by, bw, bh = cv2.boundingRect(c)
        if bw * bh >= min_area:
            boxes.append((x + bx, y + by, bw, bh))
    return boxes if len(boxes) >= 2 else [box]


def _inter(a: Box, b: Box) -> int:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2 = min(a[0] + a[2], b[0] + b[2])
    y2 = min(a[1] + a[3], b[1] + b[3])
    return max(0, x2 - x1) * max(0, y2 - y1)


def _dedupe(boxes: list[Box]) -> list[Box]:
    boxes = sorted(boxes, key=lambda b: b[2] * b[3], reverse=True)
    kept: list[Box] = []
    for b in boxes:
        area = b[2] * b[3]
        if any(_inter(b, k) >= 0.85 * area for k in kept):
            continue  # está casi por completo dentro de otra caja
        kept.append(b)
    return kept


def detect_panels(image_bgr: np.ndarray, params: DetectParams | None = None) -> list[Box]:
    p = params or DetectParams()
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY) if image_bgr.ndim == 3 else image_bgr
    H, W = gray.shape
    mask = content_mask(gray)
    min_area = p.min_area_ratio * H * W
    pieces = _xy_cut(mask, (0, 0, W, H), p, (H, W))
    boxes: list[Box] = []
    for piece in pieces:
        if piece[2] * piece[3] < min_area:
            continue
        boxes.extend(_contour_split(mask, piece, min_area))
    boxes = [b for b in boxes
             if b[2] * b[3] >= min_area
             and b[2] >= p.min_side_ratio * W and b[3] >= p.min_side_ratio * H]
    boxes = _dedupe(boxes)
    if not boxes:
        return [(0, 0, W, H)]
    return boxes


def order_panels(boxes: list[Box], direction: str = "rtl") -> list[Box]:
    """Ordena cajas en orden de lectura con corte X-Y recursivo."""
    if direction not in ("rtl", "ltr"):
        raise ValueError("direction debe ser 'rtl' o 'ltr'")
    if len(boxes) <= 1:
        return list(boxes)

    def groups(items: list[Box], axis: int) -> list[list[Box]]:
        start = (lambda b: b[1]) if axis == 0 else (lambda b: b[0])
        end = (lambda b: b[1] + b[3]) if axis == 0 else (lambda b: b[0] + b[2])
        size = (lambda b: b[3]) if axis == 0 else (lambda b: b[2])
        items = sorted(items, key=start)
        out = [[items[0]]]
        reach = end(items[0])
        for b in items[1:]:
            tol = 0.15 * min(size(b), min(size(o) for o in out[-1]))
            if start(b) >= reach - tol:
                out.append([b])
                reach = end(b)
            else:
                out[-1].append(b)
                reach = max(reach, end(b))
        return out

    rows = groups(boxes, 0)
    if len(rows) > 1:
        return [b for row in rows for b in order_panels(row, direction)]
    cols = groups(boxes, 1)
    if len(cols) > 1:
        if direction == "rtl":
            cols = cols[::-1]
        return [b for col in cols for b in order_panels(col, direction)]
    # No hay separación limpia: centro vertical y luego horizontal.
    sign = -1 if direction == "rtl" else 1
    return sorted(boxes, key=lambda b: (b[1] + b[3] / 2, sign * (b[0] + b[2] / 2)))


def detect_bubbles(panel_bgr: np.ndarray) -> list[dict]:
    """Detecta globos de diálogo (regiones blancas cerradas con texto oscuro dentro).

    Devuelve dicts con 'box' (x, y, w, h en coordenadas de la viñeta) y
    'mask' (np.uint8 0/255 del tamaño de la caja) para recortarlos con alfa.
    Heurística simple pensada para globos clásicos blancos con texto negro.
    """
    gray = cv2.cvtColor(panel_bgr, cv2.COLOR_BGR2GRAY) if panel_bgr.ndim == 3 else panel_bgr
    h, w = gray.shape
    area_panel = h * w
    white = (gray > 220).astype(np.uint8) * 255
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # RETR_CCOMP deja en el primer nivel el borde exterior de cada región blanca,
    # aunque esté anidada dentro de otra (un globo dentro del fondo blanco de la viñeta).
    contours, hierarchy = cv2.findContours(white, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    margin = 2
    if hierarchy is None:
        return out
    for c, hier in zip(contours, hierarchy[0]):
        if hier[3] != -1:
            continue  # es un hueco, no el borde exterior de una región
        x, y, bw, bh = cv2.boundingRect(c)
        if x <= margin or y <= margin or x + bw >= w - margin or y + bh >= h - margin:
            continue  # toca el borde: es fondo, no globo
        filled_area = cv2.contourArea(c)
        if not (0.004 * area_panel <= filled_area <= 0.35 * area_panel):
            continue
        hull_area = cv2.contourArea(cv2.convexHull(c))
        if hull_area <= 0 or filled_area / hull_area < 0.85:
            continue
        filled = np.zeros((h, w), np.uint8)
        cv2.drawContours(filled, [c], -1, 255, thickness=cv2.FILLED)
        inside = filled > 0
        dark = (gray < 110) & inside
        ratio = dark.sum() / max(1, inside.sum())
        if not (0.01 <= ratio <= 0.45):
            continue
        # El texto son muchos trazos pequeños; una cara tiene pocos y más grandes.
        _, _, stats, _ = cv2.connectedComponentsWithStats(dark.astype(np.uint8), connectivity=8)
        glyphs = [s for s in stats[1:]
                  if s[cv2.CC_STAT_HEIGHT] < 0.3 * bh and s[cv2.CC_STAT_AREA] >= 4]
        if len(glyphs) < 5:
            continue
        # Incluye el contorno negro del globo.
        grow = max(2, int(0.01 * min(h, w)))
        filled = cv2.dilate(filled, np.ones((2 * grow + 1, 2 * grow + 1), np.uint8))
        x0, y0 = max(0, x - grow), max(0, y - grow)
        x1, y1 = min(w, x + bw + grow), min(h, y + bh + grow)
        out.append({"box": (x0, y0, x1 - x0, y1 - y0), "mask": filled[y0:y1, x0:x1]})
    return out
