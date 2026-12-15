import numpy as np

from animanga.panels import detect_bubbles, detect_panels, order_panels
from animanga.sample import make_page


def _close(a, b, tol=12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def test_detects_all_panels_in_rtl_order():
    img, expected, _ = make_page(seed=3)
    got = order_panels(detect_panels(img), "rtl")
    assert len(got) == len(expected)
    for g, e in zip(got, expected):
        assert _close(g, e), (g, e)


def test_ltr_order_flips_rows():
    img, expected, _ = make_page()
    got = order_panels(detect_panels(img), "ltr")
    # En ltr la primera viñeta es la de arriba a la izquierda.
    assert _close(got[0], expected[1]) and _close(got[1], expected[0])
    assert _close(got[2], expected[2])


def test_black_gutters():
    img, expected, _ = make_page(bubbles=False)
    inverted = 255 - img
    got = order_panels(detect_panels(inverted), "rtl")
    assert len(got) == len(expected)


def test_blank_page_is_one_panel():
    img = np.full((800, 600, 3), 255, np.uint8)
    assert detect_panels(img) == [(0, 0, 600, 800)]


def test_bubbles_detected_and_faces_ignored():
    img, panels, bubbles = make_page()
    found = 0
    for i, (x, y, w, h) in enumerate(panels):
        res = detect_bubbles(img[y:y + h, x:x + w])
        if i % 2 == 0:
            assert len(res) == 1
            bx, by, bw, bh = res[0]["box"]
            ex, ey, ew, eh = bubbles[found]
            assert _close((x + bx, y + by), (ex, ey), tol=15)
            assert res[0]["mask"].shape == (bh, bw)
            found += 1
        else:
            assert res == []  # la cabeza del personaje no cuenta como globo


def test_order_single_column_rtl():
    boxes = [(0, 0, 100, 100), (0, 200, 100, 100)]
    assert order_panels(boxes[::-1], "rtl") == boxes

