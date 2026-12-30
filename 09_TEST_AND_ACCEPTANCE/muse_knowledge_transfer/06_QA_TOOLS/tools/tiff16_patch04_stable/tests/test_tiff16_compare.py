#!/usr/bin/env python3
"""Synthetic tests for tiff16_compare Patch03. No client images.

Patch01 11 + Patch02 scenarios kept (fixture ICC is a structurally valid
sRGB profile with exact parametric sRGB TRCs on all channels), plus Patch03
additions: non-finite/out-of-range threshold rejection with strict JSON,
boundary thresholds 0/65535, per-channel r/g/b TRC verification
(SRGB/NOT_SRGB/UNKNOWN), and separated measurement/pixel_threshold/gate/
overall verdicts. RAM-peak test is env-gated (TIFF16_RAM_TEST=1).
"""
import contextlib, hashlib, io, json, os, shutil, struct, subprocess, sys, tempfile, unittest
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import tiff16_compare as tc

# ------------------------------------------------------------- ICC builder --
def _xyz_tag(x, y, z):
    return b'XYZ ' + b'\x00' * 4 + b''.join(
        struct.pack('>i', round(v * 65536)) for v in (x, y, z))

def _desc_tag(text):
    raw = text.encode('ascii') + b'\x00'
    return b'desc' + b'\x00' * 4 + struct.pack('>I', len(raw)) + raw + b'\x00' * 67

def _curv_tag(gamma=2.2):
    return b'curv' + b'\x00' * 4 + struct.pack('>I', 1) + struct.pack('>H', round(gamma * 256))

def _para_srgb_tag():
    # parametricCurveType type 3 with exact sRGB parameters (g,a,b,c,d)
    params = (2.4, 1 / 1.055, 0.055 / 1.055, 1 / 12.92, 0.04045)
    return (b'para' + b'\x00' * 4 + struct.pack('>HH', 3, 0)
            + b''.join(struct.pack('>i', round(v * 65536)) for v in params))

def _sampled_srgb_tag(count=1024):
    x = [i / (count - 1) for i in range(count)]
    y = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in x]
    return (b'curv' + b'\x00' * 4 + struct.pack('>I', count)
            + b''.join(struct.pack('>H', round(v * 65535)) for v in y))

def _sampled_gamma_tag(gamma=2.2, count=1024):
    return (b'curv' + b'\x00' * 4 + struct.pack('>I', count)
            + b''.join(struct.pack('>H', round((i / (count - 1)) ** gamma * 65535))
                       for i in range(count)))

def make_icc(description='sRGB IEC61966-2.1',
             r=(0.43607, 0.22249, 0.01392), g=(0.38515, 0.71687, 0.09708),
             b=(0.14307, 0.06061, 0.71410), wt=(0.96420, 1.0, 0.82490),
             gamma=2.2, trc_r=None, trc_g=None, trc_b=None):
    tags = [(b'desc', _desc_tag(description)), (b'wtpt', _xyz_tag(*wt)),
            (b'rXYZ', _xyz_tag(*r)), (b'gXYZ', _xyz_tag(*g)), (b'bXYZ', _xyz_tag(*b)),
            (b'rTRC', trc_r if trc_r is not None else _para_srgb_tag()),
            (b'gTRC', trc_g if trc_g is not None else _para_srgb_tag()),
            (b'bTRC', trc_b if trc_b is not None else _para_srgb_tag()),
            (b'cprt', b'text' + b'\x00' * 4 + b'synthetic test profile\x00')]
    header = bytearray(128)
    struct.pack_into('>I', header, 4, 0x6c636d73)          # 'lcms'
    struct.pack_into('>I', header, 8, 0x02100000)          # v2.1
    header[12:16] = b'mntr'; header[16:20] = b'RGB '; header[20:24] = b'XYZ '
    header[36:40] = b'acsp'
    for i, v in enumerate(wt):
        struct.pack_into('>i', header, 68 + 4 * i, round(v * 65536))
    data_off = 128 + 4 + 12 * len(tags)
    table = struct.pack('>I', len(tags)); blobs = bytearray()
    for sig, blob in tags:
        if len(blobs) % 4:
            blobs += b'\x00' * (4 - len(blobs) % 4)
        table += sig + struct.pack('>II', data_off + len(blobs), len(blob))
        blobs += blob
    prof = bytes(header) + table + bytes(blobs)
    return struct.pack('>I', len(prof)) + prof[4:]

SRGB_ICC = make_icc()
ADOBE_ICC = make_icc('Adobe RGB (1998)', r=(0.57667, 0.29734, 0.02703),
                     g=(0.18556, 0.62736, 0.07069), b=(0.18823, 0.07529, 0.99134))

# ------------------------------------------------------------ TIFF writer --
def write_tiff(path, img, endian='<', orientation=1, icc=SRGB_ICC, bits=16, compression=1):
    """icc=None -> tag absent; icc=b'' -> tag present but empty."""
    h, w, spp = img.shape
    bo = b'II' if endian == '<' else b'MM'
    pix = img.astype(np.dtype(endian + 'u2')).tobytes() if bits == 16 else img.astype(np.uint8).tobytes()
    if compression == 32773:
        out = bytearray()
        for i in range(0, len(pix), 128):
            chunk = pix[i:i+128]; out.append(len(chunk) - 1); out += chunk
        pix_blob = bytes(out)
    else:
        pix_blob = pix
    pix_off = 8
    icc_off = pix_off + len(pix_blob)
    ifd_off = icc_off + (len(icc) if icc else 0)
    entries = []
    def e(tag, typ, vals): entries.append((tag, typ, vals))
    e(256, 4, [w]); e(257, 4, [h]); e(258, 3, [bits] * spp); e(259, 3, [compression])
    e(262, 3, [2]); e(273, 4, [pix_off]); e(274, 3, [orientation]); e(277, 3, [spp])
    e(278, 4, [h]); e(279, 4, [len(pix_blob)]); e(284, 3, [1])
    if spp == 4: e(338, 3, [2])
    if icc is not None: e(34675, 7, icc)
    entries.sort()
    ext_off = ifd_off + 2 + 12 * len(entries) + 4
    ext = bytearray(); ifd = bytearray(struct.pack(endian + 'H', len(entries)))
    for tag, typ, vals in entries:
        if typ == 7:
            count, blob, force_off = len(vals), vals, icc_off
        else:
            fmt = {3: 'H', 4: 'I'}[typ]; count = len(vals)
            blob = struct.pack(endian + fmt * count, *vals); force_off = None
        if force_off is not None:
            field = struct.pack(endian + 'I', force_off)
        elif len(blob) <= 4:
            field = blob.ljust(4, b'\x00')
        else:
            field = struct.pack(endian + 'I', ext_off + len(ext)); ext += blob
            if len(ext) % 2: ext += b'\x00'
        ifd += struct.pack(endian + 'HHI', tag, typ, count) + field
    ifd += struct.pack(endian + 'I', 0)
    with open(path, 'wb') as f:
        f.write(bo + struct.pack(endian + 'HI', 42, ifd_off))
        f.write(pix_blob)
        if icc: f.write(icc)
        f.write(ifd); f.write(ext)

def sha256(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def load_json(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)

def run_main(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = tc.main(argv)
    return code, out.getvalue(), err.getvalue()

class Tiff16Tests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        rng = np.random.default_rng(7)
        self.img = rng.integers(0, 65536, size=(9, 13, 3), dtype=np.uint16)
    def p(self, name): return os.path.join(self.dir, name)
    def pair(self, icc_a=SRGB_ICC, icc_b=SRGB_ICC, img_b=None):
        write_tiff(self.p('a.tif'), self.img, icc=icc_a)
        write_tiff(self.p('b.tif'), self.img if img_b is None else img_b, icc=icc_b)
        return self.p('a.tif'), self.p('b.tif')

    # ---- original Patch01 11 scenarios ----
    def test_identical_exact(self):
        a, b = self.pair()
        r = tc.compare(a, b)
        self.assertTrue(r['exact_pixel_match']); self.assertEqual(r['rgb']['mae'], 0.0)
        self.assertTrue(r['icc_match']); self.assertEqual(r['icc_status'], 'ICC_MATCH')

    def test_one_16bit_level_detected(self):
        b_img = self.img.copy(); b_img[0, 0, 0] = np.uint16(int(b_img[0, 0, 0]) ^ 1)
        a, b = self.pair(img_b=b_img)
        r = tc.compare(a, b)
        self.assertFalse(r['exact_pixel_match'])
        self.assertEqual(r['rgb']['max_abs'], 1)
        self.assertAlmostEqual(r['rgb']['mae'], 1.0 / (9 * 13 * 3), places=12)
        self.assertAlmostEqual(r['changed_pixel_ratio'], 1.0 / (9 * 13), places=12)
        self.assertLess(r['rgb']['mae'], 1.0 / 257)

    def test_full_range_not_clipped(self):
        a = np.zeros((2, 2, 3), np.uint16); b = np.full((2, 2, 3), 65535, np.uint16)
        write_tiff(self.p('a.tif'), a); write_tiff(self.p('b.tif'), b)
        r = tc.compare(self.p('a.tif'), self.p('b.tif'))
        self.assertEqual(r['rgb']['max_abs'], 65535); self.assertEqual(r['rgb']['mae'], 65535.0)

    def test_big_endian_same_pixels(self):
        write_tiff(self.p('a.tif'), self.img, endian='<')
        write_tiff(self.p('b.tif'), self.img, endian='>')
        r = tc.compare(self.p('a.tif'), self.p('b.tif'))
        self.assertTrue(r['exact_pixel_match'])
        self.assertEqual(r['a']['endian'], 'little'); self.assertEqual(r['b']['endian'], 'big')

    def test_orientation_mismatch_flagged(self):
        write_tiff(self.p('a.tif'), self.img, orientation=1)
        write_tiff(self.p('b.tif'), self.img, orientation=6)
        r = tc.compare(self.p('a.tif'), self.p('b.tif'))
        self.assertFalse(r['orientation_match'])
        code, _, err = run_main([self.p('a.tif'), self.p('b.tif')])
        self.assertEqual(code, 2); self.assertIn('ORIENTATION_MISMATCH', err)

    def test_alpha_separate_from_rgb(self):
        a = np.dstack([self.img, np.full((9, 13), 65535, np.uint16)])
        b = a.copy(); b[..., 3] = 0
        write_tiff(self.p('a.tif'), a); write_tiff(self.p('b.tif'), b)
        r = tc.compare(self.p('a.tif'), self.p('b.tif'))
        self.assertEqual(r['rgb']['mae'], 0.0); self.assertEqual(r['alpha']['max_abs'], 65535)
        self.assertFalse(r['exact_pixel_match'])

    def test_8bit_rejected(self):
        write_tiff(self.p('a.tif'), (self.img // 257).astype(np.uint16), bits=8)
        with self.assertRaises(tc.TiffError):
            tc.read_tiff16(self.p('a.tif'))

    def test_icc_mismatch(self):
        a, b = self.pair(icc_b=ADOBE_ICC)
        r = tc.compare(a, b)
        self.assertFalse(r['icc_match']); self.assertEqual(r['icc_status'], 'ICC_MISMATCH')
        self.assertFalse(r['icc_hash_match'])
        code, out, err = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 2); self.assertIn('ICC_MISMATCH', err)
        self.assertEqual(json.loads(out)['exit_code'], 2)

    def test_dimension_mismatch(self):
        write_tiff(self.p('a.tif'), self.img); write_tiff(self.p('b.tif'), self.img[:5])
        with self.assertRaises(tc.TiffError):
            tc.compare(self.p('a.tif'), self.p('b.tif'))

    def test_packbits(self):
        write_tiff(self.p('a.tif'), self.img, compression=32773)
        write_tiff(self.p('b.tif'), self.img)
        self.assertTrue(tc.compare(self.p('a.tif'), self.p('b.tif'))['exact_pixel_match'])

    def test_no_exposure_normalization(self):
        b_img = np.clip(self.img.astype(np.int32) + 1000, 0, 65535).astype(np.uint16)
        a, b = self.pair(img_b=b_img)
        r = tc.compare(a, b)
        self.assertGreater(r['rgb']['mae'], 900)

    # ---- Patch02 ICC additions ----
    def test_both_no_icc_is_missing_not_match(self):  # Astra P0-01 reproduction
        a, b = self.pair(icc_a=None, icc_b=None)
        r = tc.compare(a, b)
        self.assertEqual(r['icc_status'], 'ICC_MISSING')
        self.assertFalse(r['icc_match']); self.assertFalse(r['icc_hash_match'])
        self.assertIsNone(r['a']['icc_sha256'])
        code, out, err = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertEqual(payload['icc_status'], 'ICC_MISSING')
        self.assertEqual(payload['exit_code'], 2)
        self.assertIn('ICC_MISSING', err)

    def test_one_no_icc_is_missing(self):
        a, b = self.pair(icc_b=None)
        r = tc.compare(a, b)
        self.assertEqual(r['icc_status'], 'ICC_MISSING'); self.assertFalse(r['icc_match'])
        code, _, _ = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 2)

    def test_empty_icc_is_invalid(self):
        a, b = self.pair(icc_a=b'', icc_b=b'')
        r = tc.compare(a, b)
        self.assertTrue(r['a']['icc_present']); self.assertEqual(r['a']['icc_bytes'], 0)
        self.assertEqual(r['icc_status'], 'ICC_INVALID'); self.assertFalse(r['icc_match'])
        code, _, err = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 2); self.assertIn('ICC_INVALID', err)

    def test_corrupt_icc_same_hash_still_invalid(self):
        corrupt = b'FAKEICC-sRGB-test' * 4
        a, b = self.pair(icc_a=corrupt, icc_b=corrupt)
        r = tc.compare(a, b)
        self.assertTrue(r['icc_hash_match'])       # hash equality is a fact...
        self.assertEqual(r['icc_status'], 'ICC_INVALID')  # ...not validity/match
        self.assertFalse(r['icc_match']); self.assertFalse(r['a']['icc_valid'])
        code, _, _ = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 2)

    def test_truncated_srgb_icc_invalid(self):
        a, b = self.pair(icc_a=SRGB_ICC[:200], icc_b=SRGB_ICC[:200])
        r = tc.compare(a, b)
        self.assertEqual(r['icc_status'], 'ICC_INVALID'); self.assertFalse(r['icc_match'])

    def test_valid_same_srgb_match_and_perceptual(self):
        b_img = np.clip(self.img.astype(np.int32) + 257, 0, 65535).astype(np.uint16)
        a, b = self.pair(img_b=b_img)
        code, out, _ = run_main([a, b, '--require-icc-match', '--perceptual-srgb'])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['icc_status'], 'ICC_MATCH')
        self.assertTrue(payload['a']['icc_is_srgb'])
        self.assertEqual(payload['perceptual']['status'], 'COMPUTED')
        self.assertGreater(payload['perceptual']['mean'], 0)

    def test_valid_non_srgb_match_but_perceptual_refused(self):
        a, b = self.pair(icc_a=ADOBE_ICC, icc_b=ADOBE_ICC)
        r = tc.compare(a, b, perceptual_srgb=True)
        self.assertEqual(r['icc_status'], 'ICC_MATCH')   # identical valid profiles
        self.assertFalse(r['a']['icc_is_srgb'])
        self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')
        self.assertNotIn('mean', r['perceptual'])
        code, out, err = run_main([a, b, '--perceptual-srgb'])
        self.assertEqual(code, 2); self.assertIn('PERCEPTUAL_SRGB_REFUSED', err)
        self.assertEqual(json.loads(out)['exit_code'], 2)

    def test_perceptual_refused_when_icc_missing(self):
        a, b = self.pair(icc_a=None, icc_b=None)
        code, out, err = run_main([a, b, '--perceptual-srgb'])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')

    def test_srgb_name_but_wrong_primaries_not_srgb(self):
        fake = make_icc('sRGB IEC61966-2.1', r=(0.57667, 0.29734, 0.02703),
                        g=(0.18556, 0.62736, 0.07069), b=(0.18823, 0.07529, 0.99134))
        a, b = self.pair(icc_a=fake, icc_b=fake)
        r = tc.compare(a, b, perceptual_srgb=True)
        self.assertTrue(r['a']['icc_valid']); self.assertFalse(r['a']['icc_is_srgb'])
        self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')

    # ---- Patch02 output-safety additions ----
    def test_json_output_same_as_input_a_refused(self):  # Astra P0-02
        a, b = self.pair(); ha, hb = sha256(a), sha256(b)
        code, out, err = run_main([a, b, '--json', a])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)['failures'][0]['code'], 'OUTPUT_ALIASES_INPUT')
        self.assertIn('OUTPUT_ALIASES_INPUT', err)
        self.assertEqual((sha256(a), sha256(b)), (ha, hb))

    def test_json_output_same_as_input_b_refused(self):
        a, b = self.pair(); ha, hb = sha256(a), sha256(b)
        code, _, _ = run_main([a, b, '--json', b])
        self.assertEqual(code, 3)
        self.assertEqual((sha256(a), sha256(b)), (ha, hb))

    def test_json_output_dotdot_alias_refused(self):
        a, b = self.pair(); ha = sha256(a)
        alias = os.path.join(self.dir, 'sub', '..', 'a.tif')
        os.makedirs(os.path.join(self.dir, 'sub'))
        code, _, _ = run_main([a, b, '--json', alias])
        self.assertEqual(code, 3); self.assertEqual(sha256(a), ha)

    def test_json_output_symlink_to_input_refused(self):
        a, b = self.pair(); ha = sha256(a)
        link = self.p('link.json'); os.symlink(a, link)
        code, out, _ = run_main([a, b, '--json', link])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)['failures'][0]['code'], 'OUTPUT_ALIASES_INPUT')
        self.assertEqual(sha256(a), ha); self.assertTrue(os.path.islink(link))

    def test_json_output_hardlink_to_input_refused(self):
        a, b = self.pair(); ha = sha256(a)
        link = self.p('hard.json')
        try:
            os.link(a, link)
        except OSError:
            self.skipTest('hardlinks unsupported on this filesystem')
        code, out, _ = run_main([a, b, '--json', link])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)['failures'][0]['code'], 'OUTPUT_ALIASES_INPUT')
        self.assertEqual(sha256(a), ha); self.assertEqual(sha256(link), ha)

    def test_json_output_existing_file_refused_unchanged(self):
        a, b = self.pair()
        out_path = self.p('report.json')
        with open(out_path, 'w') as f: f.write('PRE-EXISTING')
        code, out, err = run_main([a, b, '--json', out_path])
        self.assertEqual(code, 3)
        self.assertEqual(json.loads(out)['failures'][0]['code'], 'OUTPUT_EXISTS')
        self.assertEqual(open(out_path, encoding='utf-8').read(), 'PRE-EXISTING')

    def test_json_output_broken_symlink_refused(self):
        a, b = self.pair()
        link = self.p('broken.json'); os.symlink(self.p('nope.json'), link)
        code, _, _ = run_main([a, b, '--json', link])
        self.assertEqual(code, 3); self.assertTrue(os.path.islink(link))
        self.assertFalse(os.path.exists(self.p('nope.json')))

    def test_json_written_new_file_and_sources_unchanged(self):
        a, b = self.pair(); ha, hb = sha256(a), sha256(b)
        out_path = self.p('report.json')
        code, out, err = run_main([a, b, '--json', out_path, '--require-icc-match'])
        self.assertEqual(code, 0)
        self.assertEqual(load_json(out_path), json.loads(out))
        self.assertEqual((sha256(a), sha256(b)), (ha, hb))
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith('.tmp')], [])

    def test_json_written_on_gate_failure_consistent(self):
        a, b = self.pair(icc_a=None, icc_b=None)
        out_path = self.p('report.json')
        code, out, err = run_main([a, b, '--json', out_path, '--require-icc-match'])
        self.assertEqual(code, 2)
        payload = load_json(out_path)
        self.assertEqual(payload, json.loads(out))
        self.assertEqual(payload['exit_code'], 2)
        self.assertEqual(payload['gate_status'], 'FAIL')
        self.assertIn(payload['failures'][0]['code'], err)

    def test_no_partial_json_on_measurement_error(self):
        write_tiff(self.p('a.tif'), self.img)
        with open(self.p('b.tif'), 'wb') as f: f.write(b'not a tiff at all')
        out_path = self.p('report.json')
        code, out, err = run_main([self.p('a.tif'), self.p('b.tif'), '--json', out_path])
        self.assertEqual(code, 3)
        payload = load_json(out_path)  # complete error JSON, not a partial file
        self.assertEqual(payload['measurement_status'], 'ERROR')
        self.assertEqual(payload['exit_code'], 3)
        self.assertIn('MEASUREMENT_ERROR', err)
        self.assertEqual([n for n in os.listdir(self.dir) if n.endswith('.tmp')], [])

    # ---- equivalence semantics ----
    def test_exit0_without_threshold_is_not_equivalence(self):
        b_img = np.clip(self.img.astype(np.int32) + 5000, 0, 65535).astype(np.uint16)
        a, b = self.pair(img_b=b_img)
        code, out, err = run_main([a, b])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['measurement_status'], 'MEASURED')
        self.assertEqual(payload['equivalence_status'], 'NOT_EVALUATED')
        self.assertFalse(payload['exact_pixel_match'])
        self.assertIn('NOT_EVALUATED', err)
        self.assertIn('does not mean', err)

    def test_threshold_pass_and_fail(self):
        b_img = self.img.copy(); b_img[0, 0, 0] = np.uint16(int(b_img[0, 0, 0]) ^ 1)
        a, b = self.pair(img_b=b_img)
        code, out, _ = run_main([a, b, '--max-abs', '1'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['equivalence_status'], 'PASS')
        code, out, err = run_main([a, b, '--max-abs', '0'])
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertEqual(payload['equivalence_status'], 'FAIL')
        self.assertEqual(payload['failures'][0]['code'], 'MAX_ABS_ABOVE_THRESHOLD')
        self.assertIn('MAX_ABS_ABOVE_THRESHOLD', err)

    # ---- Patch03 threshold validation (Astra P0) ----
    def _black_white(self):
        write_tiff(self.p('a.tif'), np.zeros((2, 2, 3), np.uint16))
        write_tiff(self.p('b.tif'), np.full((2, 2, 3), 65535, np.uint16))
        return self.p('a.tif'), self.p('b.tif')

    def _strict_loads(self, text):
        def reject(const):
            raise ValueError(f'non-strict JSON constant {const}')
        return json.loads(text, parse_constant=reject)

    def test_nonfinite_mae_threshold_rejected_not_pass(self):  # Astra reproduction
        a, b = self._black_white()
        for bad in ('nan', 'NaN', 'inf', '-inf', 'Infinity', '-Infinity', '1e999'):
            with self.subTest(bad=bad):
                code, out, err = run_main([a, b, '--max-mae', bad])
                self.assertNotEqual(code, 0)
                payload = self._strict_loads(out)  # strict JSON, no NaN/Infinity
                self.assertEqual(payload['failures'][0]['code'], 'INVALID_THRESHOLD')
                self.assertEqual(payload['pixel_threshold_status'], 'INVALID')
                self.assertEqual(payload['overall_status'], 'FAIL')
                self.assertNotEqual(payload['equivalence_status'], 'PASS')
                self.assertIn('INVALID_THRESHOLD', err)

    def test_out_of_range_and_fractional_thresholds_rejected(self):
        a, b = self._black_white()
        for argv in (['--max-mae', '-1'], ['--max-mae', '65536'],
                     ['--max-mae', '-0.5'], ['--max-abs', '-1'],
                     ['--max-abs', '65536'], ['--max-abs', '1.5'],
                     ['--max-abs', 'nan'], ['--max-mae', 'abc']):
            with self.subTest(argv=argv):
                code, out, _ = run_main([a, b] + argv)
                self.assertNotEqual(code, 0)
                payload = self._strict_loads(out)
                self.assertEqual(payload['failures'][0]['code'], 'INVALID_THRESHOLD')
                self.assertEqual(payload['overall_status'], 'FAIL')

    def test_invalid_threshold_json_file_strict_and_sources_unchanged(self):
        a, b = self._black_white(); ha, hb = sha256(a), sha256(b)
        out_path = self.p('report.json')
        code, out, _ = run_main([a, b, '--max-mae', 'nan', '--json', out_path])
        self.assertNotEqual(code, 0)
        with open(out_path, encoding='utf-8') as f:
            text = f.read()
        self.assertEqual(self._strict_loads(text), self._strict_loads(out))
        self.assertNotIn('NaN', text); self.assertNotIn('Infinity', text)
        self.assertEqual((sha256(a), sha256(b)), (ha, hb))

    def test_threshold_boundaries_zero_and_65535(self):
        a, b = self.pair()  # identical
        for argv in (['--max-mae', '0'], ['--max-abs', '0'],
                     ['--max-mae', '65535'], ['--max-abs', '65535']):
            with self.subTest(argv=argv):
                code, out, _ = run_main([a, b] + argv)
                self.assertEqual(code, 0)
                payload = json.loads(out)
                self.assertEqual(payload['pixel_threshold_status'], 'PASS')
                self.assertEqual(payload['overall_status'], 'PASS')
        a, b = self._black_white()  # MAE and max both exactly 65535
        code, out, _ = run_main([a, b, '--max-mae', '65535', '--max-abs', '65535'])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['rgb']['mae'], 65535.0)
        self.assertEqual(payload['pixel_threshold_status'], 'PASS')
        self.assertFalse(payload['exact_pixel_match'])
        code, out, _ = run_main([a, b, '--max-mae', '0'])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)['pixel_threshold_status'], 'FAIL')
        self.assertEqual(json.loads(out)['overall_status'], 'FAIL')

    # ---- Patch03 per-channel TRC verification (Astra P1) ----
    def test_each_channel_gamma1_trc_not_srgb(self):  # Astra reproduction: g/b
        for kw in ('trc_r', 'trc_g', 'trc_b'):
            with self.subTest(channel=kw):
                icc = make_icc(**{kw: _curv_tag(1.0)})
                a, b = self.pair(icc_a=icc, icc_b=icc)
                r = tc.compare(a, b, perceptual_srgb=True)
                self.assertTrue(r['a']['icc_valid'])
                self.assertFalse(r['a']['icc_is_srgb'])
                self.assertEqual(r['a']['icc_srgb_status'], 'NOT_SRGB')
                self.assertEqual(r['a']['icc_trc_status'][kw[-1] + 'TRC'], 'NOT_SRGB')
                self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')
                code, out, err = run_main([a, b, '--perceptual-srgb'])
                self.assertEqual(code, 2)
                self.assertEqual(json.loads(out)['overall_status'], 'FAIL')
                self.assertIn('PERCEPTUAL_SRGB_REFUSED', err)

    def test_gamma22_approximation_is_unknown_not_assumed_srgb(self):
        icc = make_icc(trc_r=_curv_tag(2.2), trc_g=_curv_tag(2.2), trc_b=_curv_tag(2.2))
        a, b = self.pair(icc_a=icc, icc_b=icc)
        r = tc.compare(a, b, perceptual_srgb=True)
        self.assertEqual(r['a']['icc_srgb_status'], 'UNKNOWN')
        self.assertFalse(r['a']['icc_is_srgb'])
        self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')

    def test_sampled_exact_srgb_trc_proven(self):
        tag = _sampled_srgb_tag()
        icc = make_icc(trc_r=tag, trc_g=tag, trc_b=tag)
        a, b = self.pair(icc_a=icc, icc_b=icc)
        code, out, _ = run_main([a, b, '--perceptual-srgb', '--require-icc-match'])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['a']['icc_srgb_status'], 'SRGB')
        self.assertEqual(payload['perceptual']['status'], 'COMPUTED')

    def test_sampled_gamma_curve_unknown_refused(self):
        tag = _sampled_gamma_tag(2.2)
        icc = make_icc(trc_r=tag, trc_g=tag, trc_b=tag)
        a, b = self.pair(icc_a=icc, icc_b=icc)
        r = tc.compare(a, b, perceptual_srgb=True)
        self.assertEqual(r['a']['icc_srgb_status'], 'UNKNOWN')
        self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')

    def test_malformed_trc_length_invalid_unknown_refused(self):
        bad_curv = b'curv' + b'\x00' * 4 + struct.pack('>I', 1024) + b'\x00\x01' * 4
        bad_para = b'para' + b'\x00' * 4 + struct.pack('>HH', 3, 0) + b'\x00' * 4
        for bad in (bad_curv, bad_para):
            with self.subTest(sig=bad[:4]):
                icc = make_icc(trc_g=bad)
                a, b = self.pair(icc_a=icc, icc_b=icc)
                r = tc.compare(a, b, perceptual_srgb=True)
                self.assertEqual(r['icc_status'], 'ICC_INVALID')
                self.assertEqual(r['a']['icc_srgb_status'], 'UNKNOWN')
                self.assertFalse(r['a']['icc_is_srgb'])
                self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')
                code, _, _ = run_main([a, b, '--perceptual-srgb'])
                self.assertEqual(code, 2)

    def test_para_non_srgb_not_assumed(self):
        para_gamma1 = (b'para' + b'\x00' * 4 + struct.pack('>HH', 0, 0)
                       + struct.pack('>i', 65536))
        icc = make_icc(trc_r=para_gamma1, trc_g=para_gamma1, trc_b=para_gamma1)
        a, b = self.pair(icc_a=icc, icc_b=icc)
        r = tc.compare(a, b, perceptual_srgb=True)
        self.assertEqual(r['a']['icc_srgb_status'], 'NOT_SRGB')
        self.assertEqual(r['perceptual']['status'], 'NOT_COMPUTED_ICC_NOT_SRGB')

    # ---- Patch03 verdict consistency ----
    def test_pixel_pass_but_icc_gate_fail_overall_fail(self):
        a, b = self.pair(icc_a=None, icc_b=None)  # identical pixels, no ICC
        code, out, err = run_main([a, b, '--max-abs', '0', '--require-icc-match'])
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertEqual(payload['measurement_status'], 'MEASURED')
        self.assertEqual(payload['pixel_threshold_status'], 'PASS')
        self.assertEqual(payload['gate_status'], 'FAIL')
        self.assertEqual(payload['overall_status'], 'FAIL')
        self.assertIn('overall_status=FAIL', err)

    def test_pixel_pass_but_orientation_gate_fail_overall_fail(self):
        write_tiff(self.p('a.tif'), self.img, orientation=1)
        write_tiff(self.p('b.tif'), self.img, orientation=6)
        code, out, err = run_main([self.p('a.tif'), self.p('b.tif'), '--max-abs', '0'])
        self.assertEqual(code, 2)
        payload = json.loads(out)
        self.assertEqual(payload['pixel_threshold_status'], 'PASS')
        self.assertEqual(payload['gate_status'], 'FAIL')
        self.assertEqual(payload['overall_status'], 'FAIL')
        self.assertIn('overall_status=FAIL', err)

    def test_no_threshold_overall_not_evaluated(self):
        a, b = self.pair()
        code, out, err = run_main([a, b, '--require-icc-match'])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload['measurement_status'], 'MEASURED')
        self.assertEqual(payload['pixel_threshold_status'], 'NOT_EVALUATED')
        self.assertEqual(payload['gate_status'], 'PASS')
        self.assertEqual(payload['overall_status'], 'NOT_EVALUATED')
        self.assertIn('overall_status=NOT_EVALUATED', err)

    # ---- RAM peak, env-gated (6048x4024 RGB16 synthetic) ----
    @unittest.skipUnless(os.environ.get('TIFF16_RAM_TEST') == '1',
                         'set TIFF16_RAM_TEST=1 to run 6048x4024 RAM test')
    def test_ram_peak_6048x4024(self):
        import resource
        w, h = 6048, 4024
        # Big files go on the workspace disk, not a small tmpfs /tmp.
        bigdir = tempfile.mkdtemp(prefix='.ramtest_', dir=os.getcwd())
        self.addCleanup(shutil.rmtree, bigdir, True)
        for name, tweak in (('big_a.tif', False), ('big_b.tif', True)):
            rng = np.random.default_rng(1)  # same seed: identical base image
            img = rng.integers(0, 65536, size=(h, w, 3), dtype=np.uint16)
            if tweak:
                img[0, 0, 0] ^= 1
            write_tiff(os.path.join(bigdir, name), img)
            del img
        tool = os.path.join(os.path.dirname(__file__), '..', 'tools', 'tiff16_compare.py')
        proc = subprocess.run([sys.executable, tool, os.path.join(bigdir, 'big_a.tif'),
                               os.path.join(bigdir, 'big_b.tif'),
                               '--require-icc-match', '--max-abs', '1'],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload['rgb']['max_abs'], 1)
        peak_kb = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        print(f'RAM_PEAK_CHILD_KB={peak_kb}')
        self.assertLess(peak_kb, 1024 * 1024)  # < 1 GiB for 24MP RGB16 pair

if __name__ == '__main__':
    unittest.main(verbosity=2)
