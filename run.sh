#!/usr/bin/env bash
# Lanzador para Linux y macOS. Crea un venv la primera vez y abre la UI.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  echo "Creando entorno virtual en .venv ..."
  "$PY" -m venv .venv
  .venv/bin/pip install --upgrade pip >/dev/null
  .venv/bin/pip install -e .
fi
if [ ! -f config.yaml ]; then
  cp config.example.yaml config.yaml
  echo "Se creó config.yaml a partir de config.example.yaml; ajústalo a tu máquina."
fi
exec .venv/bin/python -m animanga serve "$@"
