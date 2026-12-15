"""Línea de comandos de Animanga."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from .config import load_config, workspace_dir


def _cfg(args) -> dict:
    overrides: dict = {}
    if getattr(args, "fake", False):
        overrides = {"comfyui": {"fake": True}, "ollama": {"fake": True}}
    if getattr(args, "port", None):
        overrides.setdefault("server", {})["port"] = args.port
    return load_config(args.config, overrides)


def cmd_serve(args) -> int:
    from .server import serve
    serve(_cfg(args))
    return 0


def cmd_check(args) -> int:
    from .check import run_checks
    from .clients import make_comfy, make_ollama

    cfg = _cfg(args)

    async def go():
        comfy, ollama = make_comfy(cfg), make_ollama(cfg)
        try:
            return await run_checks(cfg, comfy, ollama)
        finally:
            await comfy.close()

    items = asyncio.run(go())
    marks = {"ok": "OK  ", "warn": "AVISO", "error": "FALTA"}
    print(f"Config: {cfg['_source']}  ·  perfil de video: {cfg['video']['profile']}")
    for it in items:
        print(f"[{marks[it.level]}] {it.text}")
    errors = [i for i in items if i.level == "error"]
    if errors:
        print(f"\n{len(errors)} problema(s). El modo Ken Burns funciona sin ComfyUI; "
              "el modo 'wan' necesita lo marcado como FALTA.")
        return 1
    print("\nTodo listo.")
    return 0


def cmd_quick(args) -> int:
    """Importa, detecta, anima y exporta en un solo paso."""
    from .clients import make_comfy
    from .pipeline import Renderer
    from .project import Project

    overrides = {"video": {}, "reading": {}}
    if args.mode:
        overrides["video"]["default_mode"] = args.mode
    if args.direction:
        overrides["reading"]["direction"] = args.direction
    cfg = load_config(args.config, overrides)
    if args.fake:
        cfg["comfyui"]["fake"] = True
    projects = workspace_dir(cfg) / "projects"
    projects.mkdir(parents=True, exist_ok=True)
    files = [Path(f) for f in args.inputs]
    proj = Project.create(projects, args.name or files[0].stem, files, cfg)
    print(f"Proyecto {proj.slug}: {len(proj.data['pages'])} página(s), {len(proj.panels)} viñeta(s)")

    async def go():
        comfy = make_comfy(cfg)
        try:
            def progress(done, total, msg):
                print(f"  [{done}/{total}] {msg}")
            return await Renderer(cfg, comfy).render(proj, progress)
        finally:
            await comfy.close()

    out = asyncio.run(go())
    if args.output:
        dest = Path(args.output)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(out.read_bytes())
        out = dest
    print(f"Video: {out}")
    return 0


def cmd_sample(args) -> int:
    from .sample import write_sample_pages
    paths = write_sample_pages(Path(args.dest), args.count)
    for p in paths:
        print(p)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="animanga", description="Animador de manga local")
    ap.add_argument("--config", help="ruta a config.yaml (por defecto ./config.yaml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="abre la UI web local")
    s.add_argument("--fake", action="store_true", help="usa ComfyUI/Ollama falsos (sin GPU)")
    s.add_argument("--port", type=int)
    s.set_defaults(func=cmd_serve)

    c = sub.add_parser("check", help="revisa ffmpeg, ComfyUI, modelos y Ollama")
    c.add_argument("--fake", action="store_true")
    c.set_defaults(func=cmd_check)

    q = sub.add_parser("quick", help="anima páginas o un .cbz de una vez")
    q.add_argument("inputs", nargs="+", help="imágenes, .cbz o .zip")
    q.add_argument("-o", "--output", help="ruta del .mp4 final")
    q.add_argument("--name")
    q.add_argument("--mode", choices=["kenburns", "wan", "static"])
    q.add_argument("--direction", choices=["rtl", "ltr"])
    q.add_argument("--fake", action="store_true")
    q.set_defaults(func=cmd_quick)

    m = sub.add_parser("sample", help="genera páginas de prueba sintéticas")
    m.add_argument("dest", nargs="?", default="samples")
    m.add_argument("--count", type=int, default=2)
    m.set_defaults(func=cmd_sample)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
