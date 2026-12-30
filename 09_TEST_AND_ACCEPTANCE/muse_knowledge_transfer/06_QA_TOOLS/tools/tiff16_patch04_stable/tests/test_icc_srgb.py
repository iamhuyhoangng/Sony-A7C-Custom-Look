#!/usr/bin/env python3
"""Regression tests for the candidate ICC sRGB identification fix.

Synthetic ICC profiles only (no client/laptop data). Run:
    python3 -m unittest test_icc_srgb -v
from this directory.
"""
import importlib.util
import os
import struct
import tempfile
import unittest

import numpy as np

_HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "tiff16_compare_candidate", os.path.join(_HERE, "..", "tools", "tiff16_compare.py"))
cand = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cand)

# D50-adapted sRGB colorants (identical in Patch03 reference, the classic
# HP/Microsoft profile embedded by Adobe, and ~LittleCMS).
SRGB_PRIMARIES = {
    b"rXYZ": (0.43607, 0.22249, 0.01392),
    b"gXYZ": (0.38515, 0.71687, 0.09708),
    b"bXYZ": (0.14307, 0.06061, 0.71410),
}
WTPT_D65 = (0.95045, 1.0, 1.08905)   # HP/Microsoft sRGB IEC61966-2.1 wtpt
WTPT_D50 = (0.96420, 1.0, 0.82490)   # LittleCMS sRGB wtpt


def _s15(v):
    return struct.pack(">i", round(v * 65536))


def _xyz_tag(xyz):
    return b"XYZ " + b"\x00" * 4 + b"".join(_s15(v) for v in xyz)


def _desc_tag(text):
    raw = text.encode("ascii") + b"\x00"
    return b"desc" + b"\x00" * 4 + struct.pack(">I", len(raw)) + raw


def _curv_srgb(n=1024):
    x = np.linspace(0.0, 1.0, n)
    y = np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
    vals = np.round(y * 65535).astype(">u2")
    return b"curv" + b"\x00" * 4 + struct.pack(">I", n) + vals.tobytes()


def _curv_gamma(gamma):
    return b"curv" + b"\x00" * 4 + struct.pack(">I", 1) + struct.pack(
        ">H", round(gamma * 256))


def build_icc(desc="sRGB IEC61966-2.1", primaries=None, wtpt=WTPT_D65,
              trc=None):
    primaries = SRGB_PRIMARIES if primaries is None else primaries
    trc = _curv_srgb() if trc is None else trc
    tags = [(b"desc", _desc_tag(desc)), (b"wtpt", _xyz_tag(wtpt))]
    tags += [(sig, _xyz_tag(primaries[sig]))
             for sig in (b"rXYZ", b"gXYZ", b"bXYZ")]
    tags += [(sig, trc) for sig in (b"rTRC", b"gTRC", b"bTRC")]
    header = bytearray(128)
    struct.pack_into(">I", header, 8, 0x02100000)      # version 2.1
    header[12:16] = b"mntr"
    header[16:20] = b"RGB "
    header[20:24] = b"XYZ "
    header[36:40] = b"acsp"
    for i, v in enumerate(WTPT_D50):                   # PCS illuminant
        struct.pack_into(">i", header, 68 + 4 * i, round(v * 65536))
    offset = 128 + 4 + 12 * len(tags)
    entries, blobs, seen = [], [], {}
    for sig, data in tags:
        if data not in seen:                           # shared TRC block
            pad = (-offset) % 4
            blobs.append(b"\x00" * pad + data)
            offset += pad
            seen[data] = (offset, len(data))
            offset += len(data)
        off, size = seen[data]
        entries.append(sig + struct.pack(">II", off, size))
    profile = (bytes(header) + struct.pack(">I", len(tags))
               + b"".join(entries) + b"".join(blobs))
    return struct.pack(">I", len(profile)) + profile[4:]


def srgb_status(profile_bytes):
    info = cand.parse_icc(profile_bytes, True)
    assert info["status"] == "ICC_VALID", info
    return info


class TestSrgbIdentification(unittest.TestCase):
    def test_adobe_like_d65_wtpt_is_srgb(self):
        # The Gate B false NOT_SRGB: desc/TRC/primaries exactly sRGB,
        # wtpt stored as unadapted D65 media white.
        info = srgb_status(build_icc(wtpt=WTPT_D65))
        self.assertEqual(info["srgb_status"], "SRGB")
        self.assertTrue(info["is_srgb"])
        self.assertEqual(set(info["trc_status"].values()), {"SRGB"})

    def test_d50_wtpt_is_srgb(self):
        info = srgb_status(build_icc(wtpt=WTPT_D50))
        self.assertEqual(info["srgb_status"], "SRGB")

    def test_lcms_srgb_is_srgb(self):
        try:
            from PIL import ImageCms
        except ImportError:
            self.skipTest("Pillow ImageCms not available")
        profile = ImageCms.ImageCmsProfile(
            ImageCms.createProfile("sRGB")).tobytes()
        info = srgb_status(profile)
        self.assertEqual(info["srgb_status"], "SRGB")

    def test_fake_name_wrong_primaries_not_srgb(self):
        # Adobe RGB (1998)-like D50-adapted primaries under an sRGB name.
        wrong = {b"rXYZ": (0.60974, 0.31111, 0.01947),
                 b"gXYZ": (0.20528, 0.62567, 0.06087),
                 b"bXYZ": (0.14919, 0.06322, 0.74457)}
        info = srgb_status(build_icc(primaries=wrong, wtpt=WTPT_D50))
        self.assertEqual(info["srgb_status"], "NOT_SRGB")
        self.assertFalse(info["is_srgb"])

    def test_fake_name_wrong_trc_not_srgb(self):
        info = srgb_status(build_icc(trc=_curv_gamma(1.8)))
        self.assertEqual(info["srgb_status"], "NOT_SRGB")
        self.assertEqual(set(info["trc_status"].values()), {"NOT_SRGB"})

    def test_gamma_1_0_not_srgb(self):
        info = srgb_status(build_icc(trc=_curv_gamma(1.0)))
        self.assertEqual(info["srgb_status"], "NOT_SRGB")
        self.assertEqual(set(info["trc_status"].values()), {"NOT_SRGB"})

    def test_wrong_white_point_still_not_srgb(self):
        # wtpt is still checked, not dropped: a D55-like white fails
        # against both accepted whites (D50 and D65).
        info = srgb_status(build_icc(wtpt=(0.9568, 1.0, 0.9215)))
        self.assertEqual(info["srgb_status"], "NOT_SRGB")

    def test_non_srgb_description_not_srgb(self):
        info = srgb_status(build_icc(desc="Adobe RGB (1998)"))
        self.assertEqual(info["srgb_status"], "NOT_SRGB")


def _write_tiff16(path, pixels, icc):
    """Minimal little-endian uncompressed RGB uint16 TIFF with ICC tag."""
    h, w, _ = pixels.shape
    raw = pixels.astype("<u2").tobytes()
    entries = []  # (tag, type, count, value-or-bytes)

    def add(tag, typ, values):
        entries.append((tag, typ, values))

    add(256, 4, [w]); add(257, 4, [h]); add(258, 3, [16, 16, 16])
    add(259, 3, [1]); add(262, 3, [2]); add(273, 4, [0])  # strip offset TBD
    add(277, 3, [3]); add(278, 4, [h]); add(279, 4, [len(raw)])
    add(284, 3, [1]); add(34675, 7, icc)
    entries.sort(key=lambda e: e[0])
    fmt = {3: "H", 4: "I"}
    size = {3: 2, 4: 4, 7: 1}
    ifd_size = 2 + 12 * len(entries) + 4
    data_off = 8 + ifd_size
    extra = bytearray()
    encoded = []
    for tag, typ, values in entries:
        if typ == 7:
            blob = bytes(values)
            count = len(blob)
        else:
            blob = struct.pack("<" + fmt[typ] * len(values), *values)
            count = len(values)
        if len(blob) <= 4:
            field = blob.ljust(4, b"\x00")
        else:
            field = struct.pack("<I", data_off + len(extra))
            extra += blob + b"\x00" * ((-len(blob)) % 2)
        encoded.append([tag, typ, count, field])
    strip_off = data_off + len(extra)
    for e in encoded:
        if e[0] == 273:
            e[3] = struct.pack("<I", strip_off)
    out = bytearray(b"II*\x00" + struct.pack("<I", 8))
    out += struct.pack("<H", len(encoded))
    for tag, typ, count, field in encoded:
        out += struct.pack("<HHI", tag, typ, count) + field
    out += struct.pack("<I", 0) + extra + raw
    with open(path, "wb") as f:
        f.write(bytes(out))


class TestPixelResultsPreserved(unittest.TestCase):
    def test_compare_adobe_like_icc_pixel_stats_and_perceptual(self):
        icc = build_icc(wtpt=WTPT_D65)
        a = np.zeros((2, 2, 3), dtype=np.uint16)
        b = a.copy()
        b[0, 0, 0] = 1200  # one sample differs by 1200
        with tempfile.TemporaryDirectory() as td:
            pa, pb = os.path.join(td, "a.tif"), os.path.join(td, "b.tif")
            _write_tiff16(pa, a, icc)
            _write_tiff16(pb, b, icc)
            r = cand.compare(pa, pb, perceptual_srgb=True)
        self.assertEqual(r["icc_status"], "ICC_MATCH")
        self.assertTrue(r["a"]["icc_is_srgb"] and r["b"]["icc_is_srgb"])
        self.assertEqual(r["rgb"]["max_abs"], 1200)
        self.assertAlmostEqual(r["rgb"]["mae"], 1200 / 12)
        self.assertFalse(r["exact_pixel_match"])
        # Perceptual sRGB dE is now computed instead of refused.
        self.assertEqual(r["perceptual"]["status"], "COMPUTED")


if __name__ == "__main__":
    unittest.main()
