import shutil
from pathlib import Path

import pytest

from animanga.config import load_config

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg no instalado")


@pytest.fixture
def cfg(tmp_path: Path) -> dict:
    return load_config(None, {
        "workspace": str(tmp_path / "ws"),
        "comfyui": {"fake": True},
        "ollama": {"fake": True},
        "output": {"width": 320, "height": 180, "fps": 12},
        "video": {"default_seconds": 1.0},
    })


@pytest.fixture
def sample_pages(tmp_path: Path) -> list[Path]:
    from animanga.sample import write_sample_pages
    return write_sample_pages(tmp_path / "samples", 2)
