"""Animación barata sin IA: Ken Burns (zoom/paneo) y temblor con ffmpeg.

Es el modo por defecto: corre en cualquier máquina y no deforma el texto.
"""

from __future__ import annotations

from pathlib import Path

from . import ffmpeg

EFFECTS = ("zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "shake", "static")
MAX_SIDE = 1920


def even_size(w: int, h: int, max_side: int = MAX_SIDE) -> tuple[int, int]:
    scale = min(1.0, max_side / max(w, h))
    return max(2, int(w * scale) // 2 * 2), max(2, int(h * scale) // 2 * 2)


def auto_effect(width: int, height: int, index: int = 0, direction: str = "rtl") -> str:
    """Elige un efecto razonable según la forma de la viñeta."""
    aspect = width / height
    if aspect >= 1.6:
        # Viñeta ancha: el paneo sigue la dirección de lectura.
        return "pan_left" if direction == "rtl" else "pan_right"
    if aspect <= 0.62:
        return "pan_down"
    return "zoom_in" if index % 2 == 0 else "zoom_out"


def zoompan_expr(effect: str, frames: int) -> tuple[str, str, str]:
    """Expresiones (z, x, y) de zoompan para cada efecto."""
    t = f"(on/{max(1, frames - 1)})"
    cx, cy = "(iw-iw/zoom)/2", "(ih-ih/zoom)/2"
    if effect == "zoom_in":
        return f"1+0.12*{t}", cx, cy
    if effect == "zoom_out":
        return f"1.12-0.12*{t}", cx, cy
    if effect == "pan_left":
        return "1.15", f"(iw-iw/zoom)*(1-{t})", cy
    if effect == "pan_right":
        return "1.15", f"(iw-iw/zoom)*{t}", cy
    if effect == "pan_down":
        return "1.15", cx, f"(ih-ih/zoom)*{t}"
    if effect == "pan_up":
        return "1.15", cx, f"(ih-ih/zoom)*(1-{t})"
    if effect == "shake":
        return ("1.06", f"{cx}*(1+0.6*sin(on*1.7))", f"{cy}*(1+0.6*cos(on*2.3))")
    if effect == "static":
        return "1", "0", "0"
    raise ValueError(f"Efecto desconocido: {effect}")


def render_kenburns(image: Path, out: Path, seconds: float, fps: int, effect: str,
                    crf: int = 20) -> Path:
    from PIL import Image

    with Image.open(image) as im:
        w0, h0 = im.size
    w, h = even_size(w0, h0)
    frames = max(2, int(round(seconds * fps)))
    z, x, y = zoompan_expr(effect, frames)
    # Escalar antes de zoompan evita el temblor por redondeo a píxeles enteros.
    up = max(1.0, min(4.0, 4000 / max(w, h)))
    uw, uh = int(w * up) // 2 * 2, int(h * up) // 2 * 2
    vf = (f"scale={uw}:{uh}:flags=lanczos,"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps},"
          f"format=yuv420p")
    ffmpeg.run(["-loop", "1", "-i", image, "-vf", vf, "-frames:v", frames,
                *ffmpeg.h264_args(crf), out])
    return out
