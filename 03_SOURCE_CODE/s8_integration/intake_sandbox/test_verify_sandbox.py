#!/usr/bin/env python3
"""Sandbox item2 tests for intake_sandbox/verify_real_arw_jpg_pair.py.

Negative coverage (>=15 required; 30+ here):
- MakerNote unit: empty/None, all-0x00, all-0xFF, plain text,
  header+zero-count, header+garbage types, entry count huge,
  entry table truncated, type 0, type 13, tag id 0, duplicate
  tag, offset value beyond blob, offset into entry table,
  count*typesize overflow, mixed offset bases, broken Sony
  header padding, all-entries count-0, placeholder word inside
  an otherwise valid IFD, too-short blob.
- EXIF cross-IFD: Exif Make conflict, Exif Model conflict,
  Make only in Exif (absent IFD0), IFD1 Model conflict,
  duplicate Make tag in IFD0, duplicate APP1 EXIF segment,
  EXIF pointer beyond APP1 segment.
- Multi-SubIFD: second SubIFD strip out of bounds (hidden by
  the old single-"SubIFD" overwrite), duplicate SubIFD offset,
  SubIFD offset out of file.
- ICC: ColorSpace=2 with no ICC is WARN, garbage ICC FAIL,
  ICC part missing, icc_validate size/acsp/tag-bounds/desc.
Positive: raw-IFD and headered MakerNote, MakerNote-relative
offset base, two valid SubIFDs indexed, OOC ColorSpace=1 with
no ICC is INFO and verdict PASS, synthetic orientations 1..8.
Synthetic fixtures are NOT real ARW evidence. 0/18, NO-GO,
isp_sync_gate=0.
"""
import sys

sys.dont_write_bytecode = True
import io  # noqa: E402
import struct  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import verify_real_arw_jpg_pair as pair  # noqa: E402

MN_OFF = 1000  # pretend TIFF offset of the MakerNote blob


def valid_mn(headered=False, mn_off=MN_OFF):
    return bytearray(pair._sony_makernote(mn_off, headered))


def entry_pos(blob, i, headered=False):
    return (12 if headered else 0) + 2 + i * 12


def patch_entry(blob, i, headered=False, tag=None, typ=None,
                cnt=None, voff=None):
    e = entry_pos(blob, i, headered)
    if tag is not None:
        struct.pack_into("<H", blob, e, tag)
    if typ is not None:
        struct.pack_into("<H", blob, e + 2, typ)
    if cnt is not None:
        struct.pack_into("<I", blob, e + 4, cnt)
    if voff is not None:
        struct.pack_into("<I", blob, e + 8, voff)
    return blob


def mn_status(blob, mn_off=MN_OFF):
    return pair.validate_makernote(bytes(blob), mn_off, "<")


class TestMakerNotePositive(unittest.TestCase):
    def test_raw_ifd_ok(self):
        status, detail, info = mn_status(valid_mn())
        self.assertEqual(status, "ok", detail)
        self.assertEqual(info["form"], "raw-ifd")
        self.assertEqual(info["offset_base"], "tiff")
        self.assertEqual(set(info["types"]),
                         {str(i) for i in range(1, 13)})

    def test_headered_ok_with_count0_entry(self):
        status, detail, info = mn_status(valid_mn(headered=True))
        self.assertEqual(status, "ok", detail)
        self.assertEqual(info["form"], "headered")
        self.assertEqual(info["zero_count_entries"], 1)

    def test_makernote_relative_base_ok(self):
        blob = pair._sony_makernote(0, headered=False)
        status, detail, info = pair.validate_makernote(
            blob, mn_tiff_offset=5000, endian="<")
        self.assertEqual(status, "ok", detail)
        self.assertEqual(info["offset_base"], "makernote")


class TestMakerNoteNegatives(unittest.TestCase):
    def assertBroken(self, blob, mn_off=MN_OFF):
        status, detail, _info = mn_status(blob, mn_off)
        self.assertNotEqual(status, "ok", detail)
        return detail

    def test_empty_and_none(self):
        self.assertEqual(mn_status(b"")[0], "missing")
        self.assertEqual(
            pair.validate_makernote(None)[0], "missing")

    def test_all_zero(self):
        self.assertIn("0x00", self.assertBroken(bytes(512)))

    def test_all_ff(self):
        self.assertIn("0xFF", self.assertBroken(b"\xff" * 512))

    def test_plain_text(self):
        self.assertBroken(b"this is not a makernote at all. " * 20)

    def test_header_plus_zero_count(self):
        blob = pair.SONY_MAKERNOTE_HEADERS[0] + bytes(256)
        self.assertIn("count 0", self.assertBroken(blob))

    def test_header_plus_garbage_types(self):
        blob = bytearray(pair.SONY_MAKERNOTE_HEADERS[0]
                         + struct.pack("<H", 16) + b"\xff" * 300)
        self.assertBroken(blob)

    def test_entry_count_huge(self):
        blob = valid_mn()
        struct.pack_into("<H", blob, 0, 0xFFFF)
        self.assertIn("implausible", self.assertBroken(blob))

    def test_entry_table_truncated(self):
        blob = valid_mn()
        struct.pack_into("<H", blob, 0, 100)
        self.assertIn("truncated", self.assertBroken(blob))

    def test_type_zero(self):
        self.assertIn("outside 1..12",
                      self.assertBroken(
                          patch_entry(valid_mn(), 0, typ=0)))

    def test_type_thirteen(self):
        self.assertIn("outside 1..12",
                      self.assertBroken(
                          patch_entry(valid_mn(), 0, typ=13)))

    def test_tag_id_zero(self):
        self.assertIn("tag id 0",
                      self.assertBroken(
                          patch_entry(valid_mn(), 0, tag=0)))

    def test_duplicate_tag(self):
        blob = valid_mn()
        first = struct.unpack_from("<H", blob, 2)[0]
        self.assertIn("duplicate",
                      self.assertBroken(
                          patch_entry(blob, 1, tag=first)))

    def test_offset_value_beyond_blob(self):
        blob = valid_mn()
        self.assertBroken(patch_entry(
            blob, 0, voff=MN_OFF + len(blob) + 100))

    def test_offset_value_into_entry_table(self):
        self.assertBroken(patch_entry(valid_mn(), 0,
                                      voff=MN_OFF + 10))

    def test_count_size_overflow(self):
        blob = patch_entry(valid_mn(), 0, typ=12,
                           cnt=0xFFFFFFFF)
        self.assertBroken(blob)

    def test_mixed_offset_bases(self):
        # Built MakerNote-relative; move one offset value to
        # TIFF-relative: no single base fits all values.
        blob = bytearray(pair._sony_makernote(0, headered=False))
        voff = struct.unpack_from(
            "<I", blob, entry_pos(blob, 0) + 8)[0]
        patch_entry(blob, 0, voff=voff + MN_OFF)
        self.assertBroken(blob)

    def test_broken_sony_header_padding(self):
        blob = valid_mn(headered=True)
        blob[:12] = b"SONY DSC \x01\x02\x03"
        self.assertIn("header", self.assertBroken(blob))

    def test_all_entries_count_zero(self):
        blob = valid_mn()
        count = struct.unpack_from("<H", blob, 0)[0]
        for i in range(count):
            patch_entry(blob, i, cnt=0)
        self.assertIn("count 0", self.assertBroken(blob))

    def test_placeholder_inside_valid_ifd(self):
        blob = valid_mn()
        idx = bytes(blob).index(b"SONY-A7C-SYNTH")
        blob[idx:idx + 4] = b"FAKE"
        self.assertEqual(mn_status(blob)[0], "fabricated_suspect")

    def test_too_short(self):
        blob = pair.SONY_MAKERNOTE_HEADERS[0] + b"\x01\x00" + bytes(20)
        self.assertBroken(blob)

    def test_header_only_no_ifd(self):
        blob = pair.SONY_MAKERNOTE_HEADERS[0] + bytes(range(200))
        self.assertBroken(blob)


# -- custom ARW builder (multi-SubIFD / cross-IFD shapes) -------
def _encode_ifd(entries, base_off, next_off=0):
    """entries: [(tag, type, raw_bytes)] -> (table, overflow)."""
    overflow = b""
    body = struct.pack("<H", len(entries))
    data_off = base_off + 2 + len(entries) * 12 + 4
    for tag, typ, raw in entries:
        cnt = len(raw) // pair.TYPE_SIZES[typ]
        if len(raw) <= 4:
            field = raw.ljust(4, b"\x00")
        else:
            field = struct.pack("<I", data_off + len(overflow))
            overflow += raw + (b"\x00" if len(raw) % 2 else b"")
        body += struct.pack("<HHI", tag, typ, cnt) + field
    body += struct.pack("<I", next_off)
    return body, overflow


def _ascii(s):
    return s.encode() + b"\x00"


def build_arw(path, *, ifd0_make="SONY", ifd0_model="ILCE-7C",
              exif_make=None, exif_model=None, ifd1_model=None,
              subifds=2, bad_second_strip=False,
              duplicate_subifd=False, subifd_oob=False,
              duplicate_make=False):
    """Synthetic ARW-like TIFF with indexed SubIFDs. NOT real."""
    strip = bytes(131072)
    guess = {"exif": 0, "sub": [0] * subifds, "ifd1": 0,
             "mn": 0, "strip": [0] * subifds}
    data = b""
    for _round in range(5):
        sub_offs = list(guess["sub"])
        if duplicate_subifd and subifds >= 2:
            sub_offs[1] = sub_offs[0]
        if subifd_oob:
            sub_offs[-1] = 50_000_000
        ifd0 = []
        if ifd0_make:
            ifd0.append((271, 2, _ascii(ifd0_make)))
            if duplicate_make:
                ifd0.append((271, 2, _ascii("CANON")))
        if ifd0_model:
            ifd0.append((272, 2, _ascii(ifd0_model)))
        ifd0 += [(274, 3, struct.pack("<H", 1)),
                 (306, 2, _ascii("2026:12:29 10:00:00")),
                 (330, 4, b"".join(struct.pack("<I", o)
                                   for o in sub_offs)),
                 (34665, 4, struct.pack("<I", guess["exif"]))]
        mn = pair._sony_makernote(guess["mn"], headered=False)
        exif = [(33434, 5, struct.pack("<II", 1, 125)),
                (33437, 5, struct.pack("<II", 28, 10)),
                (34855, 3, struct.pack("<H", 100)),
                (36867, 2, _ascii("2026:12:29 10:00:00")),
                (37386, 5, struct.pack("<II", 35, 1)),
                (40961, 3, struct.pack("<H", 1)),
                (41987, 3, struct.pack("<H", 0)),
                (40962, 4, struct.pack("<I", 6000)),
                (40963, 4, struct.pack("<I", 4000))]
        if exif_make:
            exif.append((271, 2, _ascii(exif_make)))
        if exif_model:
            exif.append((272, 2, _ascii(exif_model)))
        exif.append((37500, 7, mn))
        # Layout: header, IFD0, Exif, SubIFD[i]..., IFD1, strips.
        # Lengths are guess-independent; iterate offsets to fixpoint.
        b0, o0 = _encode_ifd(ifd0, 8, next_off=guess["ifd1"])
        exif_off = 8 + len(b0) + len(o0)
        b1, o1 = _encode_ifd(exif, exif_off)
        pos = exif_off + len(b1) + len(o1)
        sub_blobs, sub_actual = [], []
        for i in range(subifds):
            w, h = (6048, 4024) if i == 0 else (3000, 2000)
            soff = guess["strip"][i]
            if bad_second_strip and i == subifds - 1:
                soff = 60_000_000
            entries = [(256, 3, struct.pack("<H", w)),
                       (257, 3, struct.pack("<H", h)),
                       (273, 4, struct.pack("<I", soff)),
                       (279, 4, struct.pack("<I", len(strip)))]
            sb, so = _encode_ifd(entries, pos)
            sub_blobs.append(sb + so)
            sub_actual.append(pos)
            pos += len(sb) + len(so)
        ifd1_blob, ifd1_actual = b"", 0
        if ifd1_model:
            entries = [(271, 2, _ascii("SONY")),
                       (272, 2, _ascii(ifd1_model)),
                       (274, 3, struct.pack("<H", 1))]
            ib, io_ = _encode_ifd(entries, pos)
            ifd1_blob, ifd1_actual = ib + io_, pos
            pos += len(ifd1_blob)
        strip_actual = []
        for _i in range(subifds):
            strip_actual.append(pos)
            pos += len(strip)
        data = (b"II*\x00" + struct.pack("<I", 8) + b0 + o0
                + b1 + o1 + b"".join(sub_blobs) + ifd1_blob
                + strip * subifds)
        new_guess = {"exif": exif_off, "sub": sub_actual,
                     "ifd1": ifd1_actual,
                     "mn": data.find(mn), "strip": strip_actual}
        if new_guess == guess:
            break
        guess = new_guess
    Path(path).write_bytes(data)
    return Path(path)


def failed_checks(result):
    return {c["check"] for c in result["checks"]
            if c["status"] == "FAIL"}


class TestMultiSubIfdAndCrossIfd(unittest.TestCase):
    def pair_with(self, td, **kw):
        _arw, jpg = pair.make_synthetic_pair(Path(td) / "synth")
        arw = build_arw(Path(td) / "custom.ARW", **kw)
        return pair.verify_pair(arw, jpg)

    def test_two_subifds_indexed_pass(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td)
            self.assertEqual(result["verdict"], "PASS",
                             [c for c in result["checks"]
                              if c["status"] not in
                              ("PASS", "INFO")])
            self.assertEqual(
                [s["name"] for s in result["meta"]["arw_subifds"]],
                ["SubIFD[0]", "SubIFD[1]"])
            strip_checks = [c for c in result["checks"]
                            if c["check"] == "arw_strip_bounds"]
            self.assertEqual(len(strip_checks), 2)
            self.assertTrue(all(c["status"] == "PASS"
                                for c in strip_checks))

    def test_second_subifd_bad_strip_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, bad_second_strip=True)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_strip_bounds", failed_checks(result))
            bad = [c for c in result["checks"]
                   if c["check"] == "arw_strip_bounds"
                   and c["status"] == "FAIL"]
            self.assertIn("SubIFD[1]", bad[0]["detail"])

    def test_duplicate_subifd_offset_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, duplicate_subifd=True)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_tiff_parse", failed_checks(result))

    def test_subifd_offset_oob_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, subifd_oob=True)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_tiff_parse", failed_checks(result))

    def test_exif_make_conflict_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, exif_make="CANON")
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_make_model_cross_ifd",
                          failed_checks(result))

    def test_exif_model_conflict_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, exif_model="ILCE-7CR")
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_make_model_cross_ifd",
                          failed_checks(result))

    def test_make_only_in_exif_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, ifd0_make=None,
                                    exif_make="SONY")
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_make_model_cross_ifd",
                          failed_checks(result))
            self.assertIn("core_Make", failed_checks(result))

    def test_ifd1_model_conflict_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, ifd1_model="ILCE-7CR")
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_make_model_cross_ifd",
                          failed_checks(result))

    def test_duplicate_make_tag_fails(self):
        with tempfile.TemporaryDirectory() as td:
            result = self.pair_with(td, duplicate_make=True)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_duplicate_tags",
                          failed_checks(result))


def strip_jpeg_icc(data):
    """Remove APP2 ICC_PROFILE segments from JPEG bytes."""
    out, pos = bytearray(data[:2]), 2
    while pos + 4 <= len(data):
        marker = data[pos + 1]
        if marker == 0xDA:
            out += data[pos:]
            return bytes(out)
        length = struct.unpack_from(">H", data, pos + 2)[0]
        seg = data[pos:pos + 2 + length]
        if not (marker == 0xE2
                and seg[4:16] == b"ICC_PROFILE\x00"):
            out += seg
        pos += 2 + length
    return bytes(out)


def patch_tiff_short(data, base, tag, value):
    """Patch a SHORT tag value in IFD0/Exif of a TIFF at base."""
    data = bytearray(data)
    offsets = [struct.unpack_from("<I", data, base + 4)[0]]
    for off in offsets:
        count = struct.unpack_from("<H", data, base + off)[0]
        for i in range(count):
            e = base + off + 2 + i * 12
            t, typ = struct.unpack_from("<HH", data, e)
            if t == 34665:
                offsets.append(
                    struct.unpack_from("<I", data, e + 8)[0])
            if t == tag and typ == 3:
                struct.pack_into("<H", data, e + 8, value)
                return bytes(data)
    raise AssertionError(f"tag {tag} not found")


class TestIccAndJpegSegments(unittest.TestCase):
    def test_ooc_colorspace1_no_icc_is_info_pass(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            jpg.write_bytes(strip_jpeg_icc(jpg.read_bytes()))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "PASS",
                             result["checks"])
            icc = [c for c in result["checks"]
                   if c["check"] == "jpg_icc_present"][0]
            self.assertEqual(icc["status"], "INFO")

    def test_colorspace2_no_icc_is_warn(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            arw.write_bytes(patch_tiff_short(
                arw.read_bytes(), 0, 40961, 2))
            data = strip_jpeg_icc(jpg.read_bytes())
            base = data.index(b"Exif\x00\x00") + 6
            jpg.write_bytes(patch_tiff_short(data, base, 40961, 2))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "WARN")
            icc = [c for c in result["checks"]
                   if c["check"] == "jpg_icc_present"][0]
            self.assertEqual(icc["status"], "WARN")

    def test_garbage_icc_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            from PIL import Image
            import numpy as np
            buf = io.BytesIO()
            Image.fromarray(np.zeros((800, 1200, 3), np.uint8)).save(
                buf, "JPEG", quality=90)
            plain = buf.getvalue()
            data = jpg.read_bytes()
            ln = struct.unpack_from(">H", data, 4)[0]
            app1 = data[2:2 + 2 + ln]
            icc = b"GARBAGEICC" * 20
            app2 = (b"\xff\xe2" + struct.pack(">H", len(icc) + 16)
                    + b"ICC_PROFILE\x00\x01\x01" + icc)
            jpg.write_bytes(plain[:2] + app1 + app2 + plain[2:])
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("jpg_icc_present", failed_checks(result))

    def test_icc_part_missing_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            data = strip_jpeg_icc(jpg.read_bytes())
            icc = bytes(200)
            app2 = (b"\xff\xe2" + struct.pack(">H", len(icc) + 16)
                    + b"ICC_PROFILE\x00\x01\x02" + icc)
            jpg.write_bytes(data[:2] + app2 + data[2:])
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("jpg_segment_parse",
                          failed_checks(result))

    def test_icc_validate_negatives(self):
        def icc(size=200, cls=b"mntr", magic=b"acsp",
                tags=((b"desc", 144, 20),), desc=b"desc"):
            buf = bytearray(size)
            struct.pack_into(">I", buf, 0, size)
            buf[12:16] = cls
            buf[36:40] = magic
            struct.pack_into(">I", buf, 128, len(tags))
            for i, (sig, off, sz) in enumerate(tags):
                buf[132 + i * 12:136 + i * 12] = sig
                struct.pack_into(">II", buf, 136 + i * 12, off, sz)
            if desc is not None and size >= 164:
                buf[144:148] = desc
                struct.pack_into(">I", buf, 152, 5)
                buf[156:160] = b"test"
            return bytes(buf)
        self.assertTrue(pair.icc_validate(icc())[0])
        self.assertFalse(pair.icc_validate(icc(size=199)[:150])[0])
        self.assertFalse(pair.icc_validate(icc(magic=b"xxxx"))[0])
        self.assertFalse(pair.icc_validate(icc(cls=b"zzzz"))[0])
        self.assertFalse(pair.icc_validate(
            icc(tags=((b"desc", 190, 50),)))[0])  # tag OOB
        self.assertFalse(pair.icc_validate(
            icc(tags=((b"wtpt", 144, 20),), desc=None))[0])
        self.assertFalse(pair.icc_validate(icc(tags=()))[0])

    def test_duplicate_app1_exif_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            data = jpg.read_bytes()
            ln = struct.unpack_from(">H", data, 4)[0]
            app1 = data[2:2 + 2 + ln]
            jpg.write_bytes(data[:2] + app1 + data[2:])
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("jpg_segment_parse",
                          failed_checks(result))

    def test_exif_pointer_beyond_app1_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            data = bytearray(jpg.read_bytes())
            base = bytes(data).index(b"Exif\x00\x00") + 6
            ifd0 = struct.unpack_from("<I", data, base + 4)[0]
            count = struct.unpack_from("<H", data, base + ifd0)[0]
            for i in range(count):
                e = base + ifd0 + 2 + i * 12
                if struct.unpack_from("<H", data, e)[0] == 34665:
                    # Inside the file, far beyond the APP1 segment.
                    struct.pack_into("<I", data, e + 8, 500_000)
            jpg.write_bytes(bytes(data))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("jpg_exif_present",
                          failed_checks(result))


class TestSyntheticPairShapes(unittest.TestCase):
    def test_all_orientations_pass(self):
        with tempfile.TemporaryDirectory() as td:
            for orient in range(1, 9):
                arw, jpg = pair.make_synthetic_pair(
                    Path(td) / f"o{orient}", orientation=orient)
                result = pair.verify_pair(arw, jpg)
                self.assertEqual(result["verdict"], "PASS",
                                 f"orient {orient}")
                self.assertEqual(
                    result["meta"]["arw_makernote_info"]["form"],
                    "raw-ifd")
                self.assertEqual(
                    result["meta"]["jpg_makernote_info"]["form"],
                    "headered")

    def test_missing_and_fabricated_makernote_fail(self):
        with tempfile.TemporaryDirectory() as td:
            for kind in ("missing", "fabricated"):
                arw, jpg = pair.make_synthetic_pair(
                    Path(td) / kind, makernote=kind)
                self.assertEqual(
                    pair.verify_pair(arw, jpg)["verdict"], "FAIL",
                    kind)

    def test_zero_filled_makernote_pair_fails(self):
        with tempfile.TemporaryDirectory() as td:
            arw, jpg = pair.make_synthetic_pair(td)
            tiff = pair.Tiff(arw.read_bytes())
            _ifd, raw, off = tiff.find_raw(pair.T_MAKERNOTE)
            data = bytearray(arw.read_bytes())
            data[off:off + len(raw)] = bytes(len(raw))
            arw.write_bytes(bytes(data))
            result = pair.verify_pair(arw, jpg)
            self.assertEqual(result["verdict"], "FAIL")
            self.assertIn("arw_makernote", failed_checks(result))


if __name__ == "__main__":
    unittest.main(verbosity=2)
