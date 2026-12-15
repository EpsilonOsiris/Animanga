import pytest

from animanga.comfy import workflows as wf
from animanga.config import load_config

MODELS = load_config()["models"]


@pytest.mark.parametrize("w,h", [(400, 600), (900, 380), (1000, 1000), (200, 2000)])
def test_dims_are_multiples_and_near_area(w, h):
    for res, area in wf.RESOLUTION_AREA.items():
        for mult in (16, 32):
            W, H = wf.wan_dims(w, h, res, mult)
            assert W % mult == 0 and H % mult == 0
            assert 0.75 * area <= W * H <= 1.25 * area


@pytest.mark.parametrize("seconds,expected", [(2, 33), (3, 49), (5, 81), (10, 81), (0.1, 5)])
def test_length_is_4k_plus_1(seconds, expected):
    n = wf.wan_length(seconds, 16, 81)
    assert (n - 1) % 4 == 0
    assert n == expected


def test_i2v_graph_balanced():
    g = wf.build_wan14b(MODELS["wan22_14b_gguf"], "balanced", "p", "n", "a.png", 480, 704, 49, 1)
    wf.validate_graph(g)
    assert g["20"]["class_type"] == "WanImageToVideo"
    assert g["42"]["inputs"]["end_at_step"] == 4 and g["43"]["inputs"]["start_at_step"] == 4
    assert g["42"]["inputs"]["model"] == ["40", 0]
    assert g["40"]["inputs"]["model"] == ["30", 0]  # pasa por la LoRA LightX2V
    assert g["43"]["inputs"]["add_noise"] == "disable"
    assert g[wf.OUTPUT_NODE]["class_type"] == "SaveWEBM"


def test_first_last_graph():
    g = wf.build_wan14b(MODELS["wan22_14b_gguf"], "fast", "p", "n", "a.png", 480, 704, 33, 1,
                        end_image="b.png")
    wf.validate_graph(g)
    assert g["20"]["class_type"] == "WanFirstLastFrameToVideo"
    assert g["20"]["inputs"]["end_image"] == ["17", 0]


def test_quality_preset_skips_lora():
    g = wf.build_wan14b(MODELS["wan22_14b_gguf"], "quality", "p", "n", "a.png", 480, 704, 49, 1)
    assert "30" not in g and g["40"]["inputs"]["model"] == ["10", 0]
    assert g["42"]["inputs"]["cfg"] == 3.5


def test_5b_graph():
    g = wf.build_wan5b(MODELS["wan22_5b"], "p", "n", "a.png", 704, 1280, 121, 1)
    wf.validate_graph(g)
    assert g["20"]["class_type"] == "Wan22ImageToVideoLatent"


def test_rejects_bad_dims():
    with pytest.raises(ValueError):
        wf.build_wan14b(MODELS["wan22_14b_gguf"], "balanced", "p", "n", "a", 481, 704, 49, 1)
    with pytest.raises(ValueError):
        wf.build_wan14b(MODELS["wan22_14b_gguf"], "balanced", "p", "n", "a", 480, 704, 50, 1)


def test_validate_graph_catches_broken_link():
    with pytest.raises(ValueError):
        wf.validate_graph({"1": {"class_type": "X", "inputs": {"a": ["9", 0]}}})
