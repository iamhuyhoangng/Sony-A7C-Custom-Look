#!/usr/bin/env python3
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import color_roi_auditor as cra


def checker():
    """Synthetic frame: neutral, skin, sky, grass and pink-shirt distractors."""
    img = np.zeros((80, 120, 3), dtype=np.uint8)
    img[:, :] = (70, 145, 220)          # blue sky everywhere else
    img[45:, :] = (55, 150, 70)         # green grass
    img[5:25, 5:35] = (205, 190, 170)   # warm neutral paper/shirt
    img[5:25, 50:80] = (205, 150, 125)  # synthetic skin
    img[5:25, 90:115] = (245, 130, 180) # pink shirt distractor
    return img


class ColorRoiAuditorTests(unittest.TestCase):
    neutral = (5, 5, 35, 25)
    skin = (50, 5, 80, 25)

    def test_known_lab_white_black(self):
        lab = cra.srgb_to_lab(np.array([[255, 255, 255], [0, 0, 0]], dtype=np.uint8))
        np.testing.assert_allclose(lab[0], [100, 0, 0], atol=0.02)
        np.testing.assert_allclose(lab[1], [0, 0, 0], atol=1e-9)

    def test_delta_e00_known_pair(self):
        # Published CIEDE2000 test pair (Sharma et al.), expected 2.0425.
        got = cra.delta_e_00((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485))
        self.assertAlmostEqual(got, 2.0425, places=4)
        self.assertAlmostEqual(cra.delta_e_76((0, 0, 0), (3, 4, 0)), 5.0)

    def test_wb_anchor_neutralizes_warm_patch(self):
        img = checker()
        anchored, gains = cra.anchor_white_balance(img, self.neutral)
        lab = cra.roi_lab_median(anchored, self.neutral)
        self.assertLess(abs(lab[1]), 0.6)
        self.assertLess(abs(lab[2]), 0.6)
        self.assertGreater(gains[2], gains[0])  # warm patch needs blue gain

    def test_roi_isolated_from_sky_grass_pink(self):
        img = checker()
        changed = img.copy()
        changed[:, :] = (20, 220, 40)
        changed[5:25, 5:35] = img[5:25, 5:35]
        changed[5:25, 50:80] = img[5:25, 50:80]
        a = cra.compare_images(img, {"same-roi": changed}, self.neutral, self.skin)
        skin = a["variants"]["same-roi"]["rois"]["skin"]
        self.assertAlmostEqual(skin["delta_e_00"], 0.0, places=9)
        self.assertAlmostEqual(skin["delta_a_pink_green"], 0.0, places=9)

    def test_exact_skin_shift_and_signs(self):
        img = checker()
        variant = img.copy()
        variant[5:25, 50:80] = (220, 145, 120)  # brighter/redder, slightly less yellow
        report = cra.compare_images(img, {"CLEAR 100%": variant}, self.neutral, self.skin)
        got = report["variants"]["CLEAR 100%"]["rois"]["skin"]
        gains = cra.neutral_wb_gains(img, self.neutral)
        expected = (cra.roi_lab_median(cra.apply_wb_gains(variant, gains), self.skin)
                    - cra.roi_lab_median(cra.apply_wb_gains(img, gains), self.skin))
        self.assertAlmostEqual(got["delta_L"], expected[0], places=9)
        self.assertAlmostEqual(got["delta_a_pink_green"], expected[1], places=9)
        self.assertAlmostEqual(got["delta_b_blue_yellow"], expected[2], places=9)
        self.assertGreater(got["delta_L"], 0)
        self.assertGreater(got["delta_a_pink_green"], 0)
        self.assertGreater(got["delta_e_00"], 0)

    def test_multiple_named_variants_and_percentiles(self):
        img = checker()
        clear75 = img.copy(); clear75[5:25, 50:80] = (212, 148, 123)
        clear100 = img.copy(); clear100[5:25, 50:80] = (220, 145, 120)
        fl = img.copy(); fl[5:25, 50:80] = (198, 142, 118)
        report = cra.compare_images(
            img, {"CLEAR 75%": clear75, "CLEAR 100%": clear100, "FL": fl},
            self.neutral, self.skin)
        self.assertEqual(list(report["variants"]), ["CLEAR 75%", "CLEAR 100%", "FL"])
        for entry in report["variants"].values():
            self.assertLessEqual(entry["shadow_p01_L"], entry["shadow_p05_L"])
            self.assertGreater(entry["contrast_p95_minus_p05_L"], 0)
        md = cra.format_markdown(report)
        for label in ("CLEAR 75%", "CLEAR 100%", "FL", "Δa*", "ΔE00"):
            self.assertIn(label, md)

    def test_source_array_and_file_unchanged(self):
        img = checker(); before = img.copy()
        cra.compare_images(img, {"FL": img.copy()}, self.neutral, self.skin)
        np.testing.assert_array_equal(img, before)
        with tempfile.TemporaryDirectory() as td:
            ref, var, out = Path(td)/"ref.png", Path(td)/"var.png", Path(td)/"report.md"
            Image.fromarray(img).save(ref); Image.fromarray(img).save(var)
            hashes = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ref, var)}
            rc = cra.main(["--reference", str(ref), "--variant", f"CLEAR 75%={var}",
                           "--neutral-roi", "5", "5", "35", "25",
                           "--skin-roi", "50", "5", "80", "25", "--output", str(out)])
            self.assertEqual(rc, 0)
            self.assertTrue(out.read_text(encoding="utf-8"))
            for path, digest in hashes.items():
                self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

    def test_invalid_roi_black_neutral_and_shape_rejected(self):
        img = checker()
        with self.assertRaises(ValueError):
            cra.compare_images(img, {}, (0, 0, 999, 10), self.skin)
        black = img.copy(); black[5:25, 5:35] = 0
        with self.assertRaises(ValueError):
            cra.neutral_wb_gains(black, self.neutral)
        with self.assertRaises(ValueError):
            cra.compare_images(img, {"bad": img[:10]}, self.neutral, self.skin)

    def test_each_anchor_mode(self):
        img = checker(); variant = img.copy(); variant[5:25, 5:35] = (180, 190, 205)
        report = cra.compare_images(img, {"FL": variant}, self.neutral, self.skin,
                                    anchor_mode="each")
        lab = report["variants"]["FL"]["rois"]["neutral"]["lab_median"]
        self.assertLess(abs(lab[1]), 0.6)
        self.assertLess(abs(lab[2]), 0.6)


if __name__ == "__main__":
    unittest.main(verbosity=2)
