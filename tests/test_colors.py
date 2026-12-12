"""
Characterization tests for functions/colors.py.

Pure color math, zero imports in the target module — no fixtures/stubs needed.
These lock the *current* numeric behavior so the Phase-2 colors refactor
(clamp8 / gammaCorrect helpers) stays byte-identical.
"""
import colorsys
import sys
import unittest

sys.path.insert(0, "BridgeEmulator")

from functions.colors import (  # noqa: E402
    rgbBrightness,
    clampRGB,
    convert_rgb_xy,
    convert_xy,
    hsv_to_rgb,
)

import pytest  # noqa: E402


# --- clampRGB -------------------------------------------------------------

def test_clamprgb_clamps_both_ends():
    assert clampRGB([300, -5, 128]) == [255, 0, 128]


def test_clamprgb_truncates_floats():
    assert clampRGB([12.9, 250.1, 0.0]) == [12, 250, 0]


def test_clamprgb_passthrough_in_range():
    assert clampRGB([0, 127, 255]) == [0, 127, 255]


# --- rgbBrightness (scales by brightness/256, then clamps) ----------------

def test_rgbbrightness_full_white():
    # int(255*254) >> 8 == 253
    assert rgbBrightness([255, 255, 255], 254) == [253, 253, 253]


def test_rgbbrightness_zero_brightness():
    assert rgbBrightness([255, 128, 0], 0) == [0, 0, 0]


def test_rgbbrightness_clamps_high():
    # 255 * 1000 >> 8 = 996 -> clamped to 255
    assert rgbBrightness([255, 0, 0], 1000) == [255, 0, 0]


# --- convert_rgb_xy (Wide-RGB D65) ----------------------------------------

def test_convert_rgb_xy_pure_red():
    x, y = convert_rgb_xy(1.0, 0.0, 0.0)
    assert x == pytest.approx(0.70061, abs=1e-4)
    assert y == pytest.approx(0.29929, abs=1e-4)


def test_convert_rgb_xy_black_no_div_by_zero():
    # Below the 0.000001 guard -> returns [0, 0], must not raise.
    assert convert_rgb_xy(0.0, 0.0, 0.0) == [0, 0]


def test_convert_rgb_xy_returns_pair_in_unit_range():
    x, y = convert_rgb_xy(0.3, 0.6, 0.1)
    assert 0.0 <= x <= 1.0
    assert 0.0 <= y <= 1.0


# --- convert_xy (xy + brightness -> clamped RGB) --------------------------

def test_convert_xy_red_point_is_red_dominant():
    r, g, b = convert_xy(0.7006, 0.2993, 255)
    assert r == 255            # brightness scale + clamp -> full red channel
    assert r > g and r > b


def test_convert_xy_returns_three_ints_in_range():
    rgb = convert_xy(0.3127, 0.3290, 254)  # D65 white point
    assert len(rgb) == 3
    assert all(isinstance(c, int) and 0 <= c <= 255 for c in rgb)


# --- hsv_to_rgb -----------------------------------------------------------

def test_hsv_to_rgb_red_hue():
    assert hsv_to_rgb(0, 254, 254) == [255, 0, 0]


def test_hsv_to_rgb_green_sector():
    # hue in [10992, 21845): r=x, g=c, b=0 with full sat/val -> green dominant
    rgb = hsv_to_rgb(16000, 254, 254)
    assert rgb[1] == 255
    assert rgb[1] >= rgb[0] and rgb[1] >= rgb[2]


def test_hsv_to_rgb_wraps_high_hue():
    # else-branch (hue >= 54813): r=c, g=0, b=x -> valid clamped rgb
    rgb = hsv_to_rgb(60000, 254, 254)
    assert len(rgb) == 3
    assert all(0 <= c <= 255 for c in rgb)


def reference(h, s, v):
    return [round(c * 255) for c in colorsys.hsv_to_rgb((h % 65536) / 65536, s / 254, v / 254)]


class HsvToRgbTests(unittest.TestCase):
    def test_issue_examples_fade_to_white_not_black(self):
        self.assertEqual(hsv_to_rgb(0, 254, 254), [255, 0, 0])
        self.assertEqual(hsv_to_rgb(0, 127, 254), [255, 128, 128])
        self.assertEqual(hsv_to_rgb(0, 0, 254), [255, 255, 255])

    def test_primary_and_secondary_hues(self):
        self.assertEqual(hsv_to_rgb(21845, 254, 254), [0, 255, 0])   # 120 degrees
        self.assertEqual(hsv_to_rgb(43690, 254, 254), [0, 0, 255])   # 240 degrees
        self.assertEqual(hsv_to_rgb(10923, 254, 254), [255, 255, 0])  # 60 degrees
        self.assertEqual(hsv_to_rgb(32768, 254, 254), [0, 255, 255])  # 180 degrees
        self.assertEqual(hsv_to_rgb(54613, 254, 254), [255, 0, 255])  # 300 degrees

    def test_matches_colorsys_across_the_range(self):
        for h in range(0, 65536, 997):
            for s in (0, 50, 127, 200, 254):
                for v in (1, 64, 127, 254):
                    got, want = hsv_to_rgb(h, s, v), reference(h, s, v)
                    for a, b in zip(got, want):
                        self.assertLessEqual(abs(a - b), 1, (h, s, v, got, want))


if __name__ == "__main__":
    unittest.main()
