"""Línea de tiempo y exportación final con ffmpeg.

Cada clip se normaliza al lienzo final (tamaño, fps, relleno) y luego se unen
con corte seco, fundido o destello.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import ffmpeg

TRANSITIONS = {"cut": None, "fade": "fade", "flash": "fadewhite"}


@dataclass
class Segment:
    path: Path
    transition: str = "cut"   # transición hacia el siguiente segmento


def normalize(src: Path, dest: Path, width: int, height: int, fps: int,
              background: str = "#000000", crf: int = 18) -> Path:
    color = background.replace("#", "0x")
    vf = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:flags=lanczos,"
          f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={color},"
          f"fps={fps},setsar=1,format=yuv420p")
    ffmpeg.run(["-i", src, "-an", "-vf", vf, *ffmpeg.h264_args(crf), dest])
    return dest


def export(segments: list[Segment], out: Path, work_dir: Path, width: int, height: int,
           fps: int, background: str = "#000000", transition_s: float = 0.4,
           crf: int = 20) -> Path:
    if not segments:
        raise ValueError("No hay clips para exportar")
    for s in segments:
        if s.transition not in TRANSITIONS:
            raise ValueError(f"Transición desconocida: {s.transition}")
    work_dir.mkdir(parents=True, exist_ok=True)
    norm = []
    for i, seg in enumerate(segments):
        dest = work_dir / f"seg_{i:04d}.mp4"
        normalize(seg.path, dest, width, height, fps, background)
        norm.append(dest)

    if all(s.transition == "cut" for s in segments[:-1]):
        listing = work_dir / "concat.txt"
        lines = []
        for p in norm:
            safe = p.resolve().as_posix().replace("'", "'\\''")
            lines.append(f"file '{safe}'\n")
        listing.write_text("".join(lines), encoding="utf-8")
        ffmpeg.run(["-f", "concat", "-safe", "0", "-i", listing, "-c", "copy",
                    "-movflags", "+faststart", out])
        return out

    durations = [ffmpeg.probe(p)["duration"] for p in norm]
    inputs: list[str] = []
    for p in norm:
        inputs += ["-i", str(p)]
    parts = [f"[{i}:v]settb=AVTB,setpts=PTS-STARTPTS[v{i}]" for i in range(len(norm))]
    cur, total = "v0", durations[0]
    for i in range(1, len(norm)):
        kind = TRANSITIONS[segments[i - 1].transition]
        label = f"c{i}"
        if kind is None:
            parts.append(f"[{cur}][v{i}]concat=n=2:v=1:a=0[{label}]")
            total += durations[i]
        else:
            d = max(0.05, min(transition_s, total / 2, durations[i] / 2))
            parts.append(f"[{cur}][v{i}]xfade=transition={kind}:duration={d:.3f}:"
                         f"offset={total - d:.3f}[{label}]")
            total += durations[i] - d
        cur = label
    ffmpeg.run([*inputs, "-filter_complex", ";".join(parts), "-map", f"[{cur}]",
                *ffmpeg.h264_args(crf), out])
    return out
