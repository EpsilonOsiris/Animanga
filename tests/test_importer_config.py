import zipfile
from pathlib import Path

import pytest
import yaml

from animanga import importer
from animanga.config import DEFAULTS_PATH, load_config

ROOT = Path(__file__).resolve().parents[1]


def test_example_config_matches_packaged_defaults():
    example = yaml.safe_load((ROOT / "config.example.yaml").read_text(encoding="utf-8"))
    defaults = yaml.safe_load(DEFAULTS_PATH.read_text(encoding="utf-8"))
    assert example == defaults


def test_user_config_overrides_and_bom(tmp_path, monkeypatch):
    f = tmp_path / "config.yaml"
    f.write_bytes("﻿server:\n  port: 9999\n".encode("utf-8"))
    cfg = load_config(f)
    assert cfg["server"]["port"] == 9999
    assert cfg["comfyui"]["url"].startswith("http://127.0.0.1")  # el resto viene de defaults


def test_invalid_direction(tmp_path):
    with pytest.raises(ValueError):
        load_config(None, {"reading": {"direction": "up"}})


def test_import_images_natural_order(tmp_path, sample_pages):
    a = tmp_path / "p10.png"
    b = tmp_path / "p2.png"
    a.write_bytes(sample_pages[0].read_bytes())
    b.write_bytes(sample_pages[1].read_bytes())
    pages = importer.import_pages([a, b], tmp_path / "out")
    assert [p["source"] for p in pages] == ["p2.png", "p10.png"]
    assert (tmp_path / "out" / "page_001.png").exists()


def test_import_cbz_ignores_junk_and_paths(tmp_path, sample_pages):
    cbz = tmp_path / "cap.cbz"
    with zipfile.ZipFile(cbz, "w") as zf:
        zf.writestr("../../evil/002.png", sample_pages[1].read_bytes())
        zf.writestr("cap/001.png", sample_pages[0].read_bytes())
        zf.writestr("__MACOSX/._001.png", b"junk")
        zf.writestr("readme.txt", b"hola")
    out = tmp_path / "out"
    pages = importer.import_pages([cbz], out)
    assert len(pages) == 2
    assert sorted(x.name for x in out.iterdir()) == ["page_001.png", "page_002.png"]
    assert not (tmp_path / "evil").exists()


def test_rejects_unsupported(tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF")
    with pytest.raises(importer.ImportErrorAnimanga):
        importer.import_pages([f], tmp_path / "out")


def test_rejects_corrupt_image(tmp_path):
    f = tmp_path / "x.png"
    f.write_bytes(b"not an image")
    with pytest.raises(importer.ImportErrorAnimanga):
        importer.import_pages([f], tmp_path / "out")
