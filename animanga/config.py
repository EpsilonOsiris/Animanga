"""Carga de configuración.

Orden de prioridad (el último gana):
  1. animanga/defaults.yaml (igual a config.example.yaml)
  2. el archivo indicado con --config, la variable ANIMANGA_CONFIG o ./config.yaml
  3. overrides pasados desde la CLI (por ejemplo --fake)
"""

from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import yaml

DEFAULTS_PATH = Path(__file__).with_name("defaults.yaml")


def _read_yaml(path: Path) -> dict[str, Any]:
    # utf-8-sig: tolera el BOM que agregan algunos editores en Windows.
    with open(path, encoding="utf-8-sig") as fh:
        data = yaml.safe_load(fh) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} no contiene un mapa YAML")
    return data


def deep_merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in (extra or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def find_user_config(explicit: str | os.PathLike | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        if not p.is_file():
            raise FileNotFoundError(f"No existe el archivo de configuración: {p}")
        return p
    env = os.environ.get("ANIMANGA_CONFIG")
    if env:
        p = Path(env)
        if not p.is_file():
            raise FileNotFoundError(f"ANIMANGA_CONFIG apunta a un archivo que no existe: {p}")
        return p
    local = Path.cwd() / "config.yaml"
    return local if local.is_file() else None


def load_config(
    path: str | os.PathLike | None = None,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = _read_yaml(DEFAULTS_PATH)
    user = find_user_config(path)
    if user:
        cfg = deep_merge(cfg, _read_yaml(user))
        cfg["_source"] = str(user)
    else:
        cfg["_source"] = "defaults"
    if overrides:
        cfg = deep_merge(cfg, overrides)
    validate(cfg)
    return cfg


def validate(cfg: dict[str, Any]) -> None:
    if cfg["reading"]["direction"] not in ("rtl", "ltr"):
        raise ValueError("reading.direction debe ser 'rtl' o 'ltr'")
    if cfg["video"]["default_mode"] not in ("kenburns", "wan", "static"):
        raise ValueError("video.default_mode debe ser kenburns, wan o static")
    if cfg["video"]["profile"] not in cfg["models"]:
        raise ValueError(f"video.profile '{cfg['video']['profile']}' no está en models")
    for k in ("width", "height"):
        if int(cfg["output"][k]) % 2:
            raise ValueError(f"output.{k} debe ser par (requisito de H.264)")


def workspace_dir(cfg: dict[str, Any]) -> Path:
    p = Path(cfg["workspace"]).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p.resolve()
