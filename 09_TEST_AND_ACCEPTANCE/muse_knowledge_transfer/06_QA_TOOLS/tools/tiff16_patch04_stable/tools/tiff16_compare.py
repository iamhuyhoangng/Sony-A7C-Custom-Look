#!/usr/bin/env python3
"""Independent TIFF RGB uint16 pixel comparison (Patch03 final bounded fix).

Reads classic TIFF (little- or big-endian), chunky planar, uncompressed or
PackBits strips/tiles, SamplesPerPixel 3 (RGB) or 4 (RGB+alpha).
Fails closed on anything else (BigTIFF, LZW/ZIP/JPEG compression, planar=2,
non-16-bit, non-RGB photometric, float samples) instead of silently
downconverting. No exposure normalization is ever applied.

Patch02 fixes:
- ICC: two missing/empty/invalid profiles are NEVER an ICC match. States are
  ICC_MISSING / ICC_INVALID / ICC_MISMATCH / ICC_MATCH; hash equality is
  reported separately from profile validity. Perceptual sRGB dE is computed
  only when BOTH profiles are structurally valid AND identified as sRGB
  (description + D50-adapted primaries/white + TRC); otherwise it is refused
  rather than computed under a false sRGB assumption.
- --json output can never overwrite input A/B (normalized path, symlink and
  hardlink/inode checks) nor any existing file by default. The report is
  written to an exclusive temp file in the target directory, fsynced, then
  hard-linked into place (link fails if the target appeared meanwhile), so a
  failure leaves no partial output.

Patch03 fixes:
- Thresholds are validated before measurement: --max-mae must be finite
  (math.isfinite) within 0..65535 and --max-abs an integer within 0..65535;
  NaN/+/-Infinity/negative/out-of-range values are rejected, never a PASS.
  JSON is emitted with allow_nan=False (strict JSON).
- sRGB identification verifies ALL THREE TRCs (rTRC/gTRC/bTRC) against the
  sRGB piecewise curve. Parametric/sampled curves are not assumed sRGB:
  length/type/parameter validity is checked and each curve is classified
  SRGB / NOT_SRGB / UNKNOWN; UNKNOWN refuses perceptual sRGB.
- Verdicts are separated into measurement_status, pixel_threshold_status,
  gate_status and overall_status. A required ICC/orientation gate failure
  makes overall_status FAIL even if pixel thresholds pass; with no threshold
  pixel_threshold_status and overall_status are NOT_EVALUATED.

Exit codes: 0 = measurement succeeded and every requested gate passed.
Exit 0 does NOT mean the images are equivalent/identical unless thresholds
(--max-mae/--max-abs) were supplied and passed, or exact_pixel_match is true;
see equivalence_status in the JSON. 2 = a requested gate failed (JSON still
emitted). 3 = measurement/output error (JSON error object emitted).
"""
import argparse, hashlib, json, math, mmap, os, re, struct, sys, tempfile
import numpy as np

TYPE_SIZE = {1:1,2:1,3:2,4:4,5:8,6:1,7:1,8:2,9:4,10:8,11:4,12:8}
TYPE_FMT = {1:'B',3:'H',4:'I',6:'b',8:'h',9:'i',11:'f',12:'d'}

class TiffError(Exception):
    pass

# ---------------------------------------------------------------- ICC ----
# D50-adapted sRGB colorants as stored in ICC matrix profiles.
_SRGB_XYZ = {
    b'rXYZ': (0.43607, 0.22249, 0.01392),
    b'gXYZ': (0.38515, 0.71687, 0.09708),
    b'bXYZ': (0.14307, 0.06061, 0.71410),
}
# Media white point: genuine sRGB profiles store wtpt under two
# conventions -- D50 PCS-adapted (e.g. LittleCMS sRGB) or the unadapted
# D65 media white (e.g. the classic HP/Microsoft "sRGB IEC61966-2.1"
# profile embedded by Adobe, wtpt=(0.95045, 1, 1.08905), whose D50-adapted
# colorants above sum to D50). Accept either; any other white still fails.
_SRGB_WHITES = (
    (0.96420, 1.00000, 0.82490),  # D50 (PCS illuminant)
    (0.95047, 1.00000, 1.08883),  # D65 (sRGB media white, unadapted)
)

def _s15fixed16(blob, off):
    return struct.unpack('>i', blob[off:off+4])[0] / 65536.0

def _icc_desc(tag_data):
    """Extract ASCII/UTF-16 description from desc or mluc tag data."""
    if len(tag_data) < 8:
        return None
    sig = tag_data[:4]
    if sig == b'desc' and len(tag_data) >= 12:
        count = struct.unpack('>I', tag_data[8:12])[0]
        if 0 < count <= len(tag_data) - 12 + 1:
            raw = tag_data[12:12+count].split(b'\x00')[0]
            return raw.decode('ascii', 'replace').strip() or None
    if sig == b'mluc' and len(tag_data) >= 16:
        nrec, recsize = struct.unpack('>II', tag_data[8:16])
        if nrec >= 1 and recsize >= 12 and len(tag_data) >= 16 + recsize:
            length, off = struct.unpack('>II', tag_data[16+4:16+12])
            if off + length <= len(tag_data):
                return tag_data[off:off+length].decode('utf-16-be', 'replace').strip() or None
    if sig == b'text':
        return tag_data[8:].split(b'\x00')[0].decode('ascii', 'replace').strip() or None
    return None

def _srgb_decode(x):
    """sRGB encoded value -> linear (the curve an sRGB TRC must encode)."""
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)

def _classify_curve(y):
    """Classify a decoded TRC sampled on x=0..1 against sRGB.

    SRGB only when the curve is provably the sRGB piecewise curve within
    quantization tolerance; clearly different curves are NOT_SRGB; anything
    in between (e.g. a gamma-2.2 approximation) is UNKNOWN, not assumed.
    """
    if y is None or not np.all(np.isfinite(y)):
        return "UNKNOWN"
    dev = float(np.max(np.abs(y - _srgb_decode(np.linspace(0.0, 1.0, len(y))))))
    if dev <= 0.002:
        return "SRGB"
    if dev >= 0.01:
        return "NOT_SRGB"
    return "UNKNOWN"

def classify_trc(td):
    """Classify one rTRC/gTRC/bTRC tag: SRGB / NOT_SRGB / UNKNOWN.

    Malformed length/type/parameters return UNKNOWN (and are also recorded
    as profile errors by parse_icc); they are never treated as sRGB.
    """
    if td is None or len(td) < 12:
        return "UNKNOWN"
    sig = td[:4]
    x = np.linspace(0.0, 1.0, 1025)
    if sig == b'curv':
        count = struct.unpack('>I', td[8:12])[0]
        if len(td) != 12 + 2 * count:
            return "UNKNOWN"  # declared length inconsistent with tag size
        if count == 0:
            return "NOT_SRGB"  # identity/linear TRC
        vals = np.frombuffer(td[12:], dtype='>u2').astype(np.float64)
        if count == 1:
            gamma = vals[0] / 256.0
            if gamma <= 0:
                return "UNKNOWN"
            return _classify_curve(x ** gamma)
        y = vals / 65535.0
        if np.any(np.diff(y) < 0) or y[0] > 0.01 or y[-1] < 0.99:
            return "UNKNOWN"  # non-monotonic or implausible sampled curve
        return _classify_curve(np.interp(x, np.linspace(0.0, 1.0, count), y))
    if sig == b'para':
        ftype = struct.unpack('>H', td[8:10])[0]
        nparams = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}.get(ftype)
        if nparams is None or len(td) != 12 + 4 * nparams:
            return "UNKNOWN"
        p = [_s15fixed16(td, 12 + 4 * i) for i in range(nparams)]
        if not all(math.isfinite(v) for v in p):
            return "UNKNOWN"
        g = p[0]
        if g <= 0:
            return "UNKNOWN"
        if ftype == 0:
            y = x ** g
        elif ftype in (1, 2):
            _, a, b = p[:3]; c = p[3] if ftype == 2 else 0.0
            if a <= 0:
                return "UNKNOWN"
            y = np.where(x >= -b / a, (a * x + b) ** g, 0.0) + c
        else:
            _, a, b, c, d = p[:5]
            e, f = (p[5], p[6]) if ftype == 4 else (0.0, 0.0)
            if a <= 0 or c < 0 or not (0.0 <= d <= 1.0):
                return "UNKNOWN"
            base = a * x + b
            if np.any(base[x >= d] < 0):
                return "UNKNOWN"
            y = np.where(x >= d, np.power(np.maximum(base, 0.0), g) + e, c * x + f)
        return _classify_curve(y)
    return "UNKNOWN"

def _trc_malformed(td):
    """True when a TRC tag's declared structure contradicts its byte length."""
    if td is None:
        return False
    if len(td) < 12 or td[:4] not in (b'curv', b'para'):
        return True
    if td[:4] == b'curv':
        return len(td) != 12 + 2 * struct.unpack('>I', td[8:12])[0]
    ftype = struct.unpack('>H', td[8:10])[0]
    nparams = {0: 1, 1: 3, 2: 4, 3: 5, 4: 7}.get(ftype)
    return nparams is None or len(td) != 12 + 4 * nparams

def parse_icc(icc, present):
    """Structural ICC validation. Returns dict; never raises.

    status: ICC_MISSING (tag absent), ICC_INVALID (tag present but empty /
    corrupt / not a usable RGB profile), ICC_VALID.
    Hash equality is a separate fact from validity (see compare()).
    """
    info = {"present": bool(present), "bytes": len(icc) if icc else 0,
            "sha256": hashlib.sha256(bytes(icc)).hexdigest() if icc else None,
            "status": "ICC_MISSING", "valid": False, "is_srgb": False,
            "srgb_status": "UNKNOWN", "trc_status": None,
            "description": None, "profile_class": None,
            "color_space": None, "pcs": None, "errors": []}
    if not present:
        return info
    if not icc:
        info["status"] = "ICC_INVALID"; info["errors"].append("ICC tag present but empty")
        return info
    data = bytes(icc)
    errs = info["errors"]
    if len(data) < 132:
        errs.append(f"profile too small ({len(data)} bytes < 132)")
        info["status"] = "ICC_INVALID"; return info
    size_field = struct.unpack('>I', data[0:4])[0]
    if size_field > len(data):
        errs.append(f"header size {size_field} exceeds tag bytes {len(data)} (truncated)")
    elif size_field < len(data) and any(data[size_field:]):
        errs.append(f"header size {size_field} != tag bytes {len(data)} with non-zero trailing data")
    prof = data[:size_field] if 132 <= size_field <= len(data) else data
    if prof[36:40] != b'acsp':
        errs.append("missing 'acsp' signature at offset 36")
    info["profile_class"] = prof[12:16].decode('ascii', 'replace')
    info["color_space"] = prof[16:20].decode('ascii', 'replace')
    info["pcs"] = prof[20:24].decode('ascii', 'replace')
    if info["profile_class"] not in ('mntr', 'scnr', 'prtr', 'spac'):
        errs.append(f"unsupported profile class {info['profile_class']!r} for an RGB image profile")
    if prof[16:20] != b'RGB ':
        errs.append(f"data colour space is {info['color_space']!r}, not RGB")
    if prof[20:24] not in (b'XYZ ', b'Lab '):
        errs.append(f"PCS is {info['pcs']!r}, not XYZ/Lab")
    version_major = prof[8]
    if not (2 <= version_major <= 5):
        errs.append(f"implausible ICC version major {version_major}")
    tags = {}
    if len(prof) < 132:
        errs.append("no room for tag table")
    else:
        ntags = struct.unpack('>I', prof[128:132])[0]
        if ntags == 0 or ntags > 256 or 132 + 12 * ntags > len(prof):
            errs.append(f"tag count {ntags} inconsistent with profile size {len(prof)}")
        else:
            for k in range(ntags):
                e = 132 + 12 * k
                sig = prof[e:e+4]
                off, sz = struct.unpack('>II', prof[e+4:e+12])
                if sz == 0 or off < 128 or off + sz > len(prof):
                    errs.append(f"tag {sig!r} offset/size ({off},{sz}) out of bounds")
                else:
                    tags.setdefault(sig, prof[off:off+sz])
    if b'desc' in tags:
        info["description"] = _icc_desc(tags[b'desc'])
    if not info["description"]:
        errs.append("missing/unreadable profile description (desc) tag")
    if b'wtpt' not in tags:
        errs.append("missing media white point (wtpt) tag")
    matrix = all(s in tags for s in (b'rXYZ', b'gXYZ', b'bXYZ', b'rTRC', b'gTRC', b'bTRC'))
    lut = any(s in tags for s in (b'A2B0', b'B2A0', b'A2B1', b'B2A1'))
    if not matrix and not lut:
        errs.append("neither RGB matrix tags (r/g/bXYZ + r/g/bTRC) nor LUT tags (A2B0/B2A0) present")
    xyz = {}
    for sig in (b'rXYZ', b'gXYZ', b'bXYZ', b'wtpt'):
        td = tags.get(sig)
        if td is not None:
            if len(td) < 20 or td[:4] != b'XYZ ':
                errs.append(f"tag {sig!r} is not a well-formed XYZType")
            else:
                xyz[sig] = tuple(_s15fixed16(td, 8 + 4 * i) for i in range(3))
    for sig in (b'rTRC', b'gTRC', b'bTRC'):
        td = tags.get(sig)
        if td is not None and _trc_malformed(td):
            errs.append(f"tag {sig!r} is not a well-formed curveType/parametricCurveType "
                        "(type or declared length inconsistent with tag size)")
    if errs:
        info["status"] = "ICC_INVALID"
        info["trc_status"] = {sig.decode(): classify_trc(tags.get(sig))
                              for sig in (b'rTRC', b'gTRC', b'bTRC')}
        return info
    info["status"] = "ICC_VALID"; info["valid"] = True
    desc = (info["description"] or "").lower().replace(' ', '')
    desc_srgb = ('srgb' in desc) or ('iec61966-2.1' in desc)
    primaries_ok = matrix and len(xyz) == 4 and all(
        all(abs(xyz[sig][i] - _SRGB_XYZ[sig][i]) <= 0.02 for i in range(3))
        for sig in _SRGB_XYZ) and any(
        all(abs(xyz[b'wtpt'][i] - white[i]) <= 0.02 for i in range(3))
        for white in _SRGB_WHITES)
    # All three TRCs must independently prove to be the sRGB curve.
    trc = {sig.decode(): classify_trc(tags.get(sig))
           for sig in (b'rTRC', b'gTRC', b'bTRC')}
    info["trc_status"] = trc
    if not desc_srgb or (matrix and not primaries_ok):
        info["srgb_status"] = "NOT_SRGB"
    elif not matrix or not primaries_ok:
        info["srgb_status"] = "UNKNOWN"  # LUT profile: sRGB not provable here
    elif any(v == "NOT_SRGB" for v in trc.values()):
        info["srgb_status"] = "NOT_SRGB"
    elif any(v != "SRGB" for v in trc.values()):
        info["srgb_status"] = "UNKNOWN"
    else:
        info["srgb_status"] = "SRGB"
    info["is_srgb"] = info["srgb_status"] == "SRGB"
    return info

def icc_pair_status(ia, ib):
    """Overall ICC state. MATCH requires both valid AND identical bytes."""
    if ia["status"] == "ICC_INVALID" or ib["status"] == "ICC_INVALID":
        return "ICC_INVALID"
    if ia["status"] == "ICC_MISSING" or ib["status"] == "ICC_MISSING":
        return "ICC_MISSING"
    if ia["sha256"] != ib["sha256"]:
        return "ICC_MISMATCH"
    return "ICC_MATCH"

# ---------------------------------------------------------------- TIFF ----
def _read_values(data, endian, typ, count, raw4):
    size = TYPE_SIZE.get(typ)
    if size is None:
        raise TiffError(f"unsupported TIFF field type {typ}")
    total = size * count
    if total <= 4:
        blob = raw4[:total]
    else:
        off = struct.unpack(endian + 'I', raw4)[0]
        if off + total > len(data):
            raise TiffError("tag value offset out of bounds")
        blob = bytes(data[off:off+total])
    if typ == 7:
        return blob
    if typ == 2:
        return blob.rstrip(b'\x00').decode('ascii', 'replace')
    if typ in (5, 10):
        fmt = endian + ('II' if typ == 5 else 'ii') * count
        vals = struct.unpack(fmt, blob)
        return [vals[i] / vals[i+1] if vals[i+1] else 0.0 for i in range(0, len(vals), 2)]
    return list(struct.unpack(endian + TYPE_FMT[typ] * count, blob))

def _packbits_decode(blob, expected):
    out = bytearray(); i = 0
    while i < len(blob) and len(out) < expected:
        n = blob[i]; i += 1
        if n < 128:
            out += blob[i:i+n+1]; i += n+1
        elif n > 128:
            if i >= len(blob): raise TiffError("truncated PackBits run")
            out += bytes([blob[i]]) * (257 - n); i += 1
    if len(out) != expected:
        raise TiffError(f"PackBits decoded {len(out)} bytes, expected {expected}")
    return bytes(out)

def read_tiff16(path):
    with open(path, 'rb') as f:
        try:
            data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        except ValueError:
            raise TiffError("file too small to be TIFF")
        try:
            return _read_tiff16_mmap(path, data)
        finally:
            data.close()

def _read_tiff16_mmap(path, data):
    if len(data) < 8:
        raise TiffError("file too small to be TIFF")
    if data[:2] == b'II':
        endian = '<'
    elif data[:2] == b'MM':
        endian = '>'
    else:
        raise TiffError("not a TIFF (bad byte-order mark)")
    magic = struct.unpack(endian + 'H', data[2:4])[0]
    if magic == 43:
        raise TiffError("BigTIFF not supported by this gate tool (fail-closed)")
    if magic != 42:
        raise TiffError(f"not a classic TIFF (magic {magic})")
    ifd_off = struct.unpack(endian + 'I', data[4:8])[0]
    if ifd_off + 2 > len(data):
        raise TiffError("IFD offset out of bounds")
    n = struct.unpack(endian + 'H', data[ifd_off:ifd_off+2])[0]
    tags, tag_types = {}, {}
    for k in range(n):
        e = ifd_off + 2 + 12 * k
        if e + 12 > len(data):
            raise TiffError("IFD entry out of bounds")
        tag, typ, count = struct.unpack(endian + 'HHI', data[e:e+8])
        tags[tag] = _read_values(data, endian, typ, count, bytes(data[e+8:e+12]))
        tag_types[tag] = typ

    def scalar(tag, default=None):
        v = tags.get(tag, default)
        if isinstance(v, list):
            return v[0] if v else default
        return v

    width, height = scalar(256), scalar(257)
    if not width or not height:
        raise TiffError("missing ImageWidth/ImageLength")
    bits = tags.get(258)
    if not isinstance(bits, list):
        bits = [bits] if bits is not None else []
    spp = scalar(277, 1)
    if len(bits) == 1 and spp > 1:
        bits = bits * spp
    if bits != [16] * spp:
        raise TiffError(f"bit depth must be 16 per sample, got BitsPerSample={bits} spp={spp}")
    if spp not in (3, 4):
        raise TiffError(f"SamplesPerPixel must be 3 (RGB) or 4 (RGB+alpha), got {spp}")
    photometric = scalar(262)
    if photometric != 2:
        raise TiffError(f"PhotometricInterpretation must be 2 (RGB), got {photometric}")
    sample_format = tags.get(339)
    if sample_format is not None:
        sf = sample_format if isinstance(sample_format, list) else [sample_format]
        if any(v != 1 for v in sf):
            raise TiffError(f"SampleFormat must be unsigned int (1), got {sf}")
    compression = scalar(259, 1)
    if compression not in (1, 32773):
        raise TiffError(f"compression {compression} unsupported (export uncompressed TIFF for the gate)")
    if scalar(284, 1) != 1:
        raise TiffError("PlanarConfiguration=2 (separate planes) unsupported; export chunky")
    extra = tags.get(338)
    extra = extra if isinstance(extra, list) else ([extra] if extra is not None else [])
    icc_present = 34675 in tags
    icc_raw = tags.get(34675)
    icc = icc_raw if isinstance(icc_raw, (bytes, bytearray)) else (b'' if icc_present else None)
    icc_info = parse_icc(icc, icc_present)
    if icc_present and not isinstance(icc_raw, (bytes, bytearray)):
        icc_info["status"] = "ICC_INVALID"; icc_info["valid"] = False
        icc_info["errors"].append(f"ICC tag type {tag_types.get(34675)} is not UNDEFINED (7)")

    dt = np.dtype(endian + 'u2')
    img = np.zeros((height, width, spp), dtype=np.uint16)
    mv = memoryview(data)

    def blob_at(off, cnt):
        if off < 0 or cnt < 0 or off + cnt > len(data):
            raise TiffError("strip/tile data out of bounds")
        return mv[off:off+cnt]

    def place(blob, x0, y0, w, h):
        need = w * h * spp * 2
        if compression == 32773:
            blob = _packbits_decode(bytes(blob), need)
        if len(blob) < need:
            raise TiffError("strip/tile data truncated")
        arr = np.frombuffer(blob, dtype=dt, count=w * h * spp)
        img[y0:y0+h, x0:x0+w, :] = arr.reshape(h, w, spp)

    if 324 in tags:
        tw, th = scalar(322), scalar(323)
        if not tw or not th:
            raise TiffError("missing TileWidth/TileLength")
        offs, counts = tags[324], tags.get(325)
        if counts is None:
            raise TiffError("missing TileByteCounts")
        offs = offs if isinstance(offs, list) else [offs]
        counts = counts if isinstance(counts, list) else [counts]
        across = (width + tw - 1) // tw
        for idx, (off, cnt) in enumerate(zip(offs, counts)):
            x0, y0 = (idx % across) * tw, (idx // across) * th
            w, h = min(tw, width - x0), min(th, height - y0)
            need_full = tw * th * spp * 2
            blob = blob_at(off, cnt)
            if compression == 32773:
                blob = _packbits_decode(bytes(blob), need_full)
            if len(blob) < need_full:
                raise TiffError("tile data truncated")
            arr = np.frombuffer(blob, dtype=dt, count=tw * th * spp).reshape(th, tw, spp)
            img[y0:y0+h, x0:x0+w, :] = arr[:h, :w, :]
    else:
        offs, counts = tags.get(273), tags.get(279)
        if offs is None or counts is None:
            raise TiffError("missing StripOffsets/StripByteCounts")
        offs = offs if isinstance(offs, list) else [offs]
        counts = counts if isinstance(counts, list) else [counts]
        rows_per_strip = scalar(278, height)
        if not rows_per_strip:
            raise TiffError("RowsPerStrip is 0")
        y = 0
        for off, cnt in zip(offs, counts):
            h = min(rows_per_strip, height - y)
            place(blob_at(off, cnt), 0, y, width, h)
            y += h
        if y < height:
            raise TiffError("strips do not cover full height")

    h256 = hashlib.sha256()
    for i in range(0, len(data), 1 << 20):
        h256.update(mv[i:i + (1 << 20)])
    meta = {
        "path": str(path), "file_bytes": len(data), "file_sha256": h256.hexdigest(),
        "width": int(width), "height": int(height),
        "bits_per_sample": bits, "samples_per_pixel": int(spp),
        "photometric": int(photometric), "compression": int(compression),
        "endian": "little" if endian == '<' else "big",
        "orientation": int(scalar(274, 1)),
        "extra_samples": extra,
        "has_alpha": spp == 4,
        "icc_present": icc_info["present"],
        "icc_bytes": icc_info["bytes"],
        "icc_sha256": icc_info["sha256"],
        "icc_status": icc_info["status"],
        "icc_valid": icc_info["valid"],
        "icc_is_srgb": icc_info["is_srgb"],
        "icc_srgb_status": icc_info["srgb_status"],
        "icc_trc_status": icc_info["trc_status"],
        "icc_description": icc_info["description"],
        "icc_errors": icc_info["errors"],
    }
    return img, meta

# ------------------------------------------------------------- statistics --
def _hist_stats(hist):
    """Exact uint16 abs-diff statistics from a 65536-bin histogram.
    Percentiles use numpy's default linear-interpolation definition."""
    n = int(hist.sum())
    if n == 0:
        return {"mae": 0.0, "rmse": 0.0, "max_abs": 0, "p95_abs": 0.0,
                "p99_abs": 0.0, "changed_sample_ratio": 0.0}
    vals = np.arange(65536, dtype=np.float64)
    mae = float((hist * vals).sum() / n)
    rmse = float(np.sqrt((hist * vals * vals).sum() / n))
    nz = np.nonzero(hist)[0]
    cum = np.cumsum(hist)

    def kth(k):
        return int(np.searchsorted(cum, k, side='right'))

    def pct(p):
        rank = p / 100.0 * (n - 1)
        lo = int(np.floor(rank)); frac = rank - lo
        v_lo = kth(lo)
        v_hi = kth(min(lo + 1, n - 1))
        return float(v_lo + frac * (v_hi - v_lo))

    return {"mae": mae, "rmse": rmse, "max_abs": int(nz[-1]),
            "p95_abs": pct(95), "p99_abs": pct(99),
            "changed_sample_ratio": float(1.0 - hist[0] / n)}

def _lab76(rgb_a, rgb_b):
    """Mean/P95/max CIE76 dE assuming sRGB/D65. Only called when both ICC
    profiles are valid and identified as sRGB. Chunked by rows."""
    def lab(rgb):
        c = rgb.astype(np.float64) / 65535.0
        c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        m = np.array([[0.4124,0.3576,0.1805],[0.2126,0.7152,0.0722],[0.0193,0.1192,0.9505]])
        xyz = c @ m.T
        xyz = xyz / np.array([0.95047, 1.0, 1.08883])
        f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16/116)
        return np.stack([116*f[...,1]-16, 500*(f[...,0]-f[...,1]), 200*(f[...,1]-f[...,2])], -1)
    h = rgb_a.shape[0]
    ds = []
    for y0 in range(0, h, 64):
        d = np.sqrt(((lab(rgb_a[y0:y0+64]) - lab(rgb_b[y0:y0+64])) ** 2).sum(-1))
        ds.append(d.ravel().astype(np.float32))
    d = np.concatenate(ds) if ds else np.zeros(0, np.float32)
    return {"status": "COMPUTED", "assumption": "both ICC profiles valid and identified as sRGB; CIE76 D65",
            "mean": float(d.mean()), "p95": float(np.percentile(d, 95)), "max": float(d.max())}

def compare(path_a, path_b, perceptual_srgb=False):
    a, ma = read_tiff16(path_a)
    b, mb = read_tiff16(path_b)
    if a.shape[:2] != b.shape[:2]:
        raise TiffError(f"dimension mismatch {a.shape[:2]} vs {b.shape[:2]}")
    if ma["samples_per_pixel"] != mb["samples_per_pixel"]:
        raise TiffError(f"SamplesPerPixel mismatch {ma['samples_per_pixel']} vs {mb['samples_per_pixel']}")
    spp = ma["samples_per_pixel"]
    hists = [np.zeros(65536, dtype=np.int64) for _ in range(spp)]
    changed_pixels = 0
    height = a.shape[0]
    for y0 in range(0, height, 64):
        diff = a[y0:y0+64].astype(np.int32) - b[y0:y0+64].astype(np.int32)
        absdiff = np.abs(diff)
        for i in range(spp):
            hists[i] += np.bincount(absdiff[..., i].ravel(), minlength=65536)
        changed_pixels += int((absdiff[..., :3] != 0).any(-1).sum())
    rgb_hist = hists[0] + hists[1] + hists[2]
    ia = {"status": ma["icc_status"], "sha256": ma["icc_sha256"]}
    ib = {"status": mb["icc_status"], "sha256": mb["icc_sha256"]}
    pair = icc_pair_status(ia, ib)
    hash_match = bool(ma["icc_sha256"] and ma["icc_sha256"] == mb["icc_sha256"])
    if not perceptual_srgb:
        perceptual = {"status": "NOT_COMPUTED", "assumption": None,
                      "reason": "not requested (--perceptual-srgb); pixel stats are not perceptual difference"}
    elif ma["icc_valid"] and mb["icc_valid"] and ma["icc_is_srgb"] and mb["icc_is_srgb"]:
        perceptual = _lab76(a[..., :3], b[..., :3])
    else:
        perceptual = {"status": "NOT_COMPUTED_ICC_NOT_SRGB", "assumption": None,
                      "reason": ("perceptual sRGB refused: both profiles must be valid and proven "
                                 f"sRGB incl. all r/g/b TRCs (A: {ma['icc_status']}, "
                                 f"srgb_status={ma['icc_srgb_status']}, trc={ma['icc_trc_status']}, "
                                 f"desc={ma['icc_description']!r}; B: {mb['icc_status']}, "
                                 f"srgb_status={mb['icc_srgb_status']}, trc={mb['icc_trc_status']}, "
                                 f"desc={mb['icc_description']!r}). "
                                 "No colour conversion was performed.")}
    result = {
        "measurement_status": "MEASURED",
        "pixel_threshold_status": "NOT_EVALUATED",
        "equivalence_status": "NOT_EVALUATED",
        "gate_status": "NOT_EVALUATED",
        "overall_status": "NOT_EVALUATED",
        "failures": [],
        "a": ma, "b": mb,
        "orientation_match": ma["orientation"] == mb["orientation"],
        "icc_status": pair,
        "icc_match": pair == "ICC_MATCH",
        "icc_hash_match": hash_match,
        "exact_pixel_match": bool(rgb_hist[0] == rgb_hist.sum()
                                  and (spp == 3 or hists[3][0] == hists[3].sum())),
        "rgb": _hist_stats(rgb_hist),
        "per_channel": {ch: _hist_stats(hists[i]) for i, ch in enumerate("RGB")},
        "changed_pixel_ratio": float(changed_pixels / (a.shape[0] * a.shape[1])),
        "alpha": _hist_stats(hists[3]) if ma["has_alpha"] else None,
        "note": ("Pixel-domain uint16 statistics; not perceptual color difference. "
                 "No exposure normalization applied. Measurement success (exit 0) is NOT "
                 "image equivalence unless thresholds were supplied and passed "
                 "(equivalence_status) or exact_pixel_match is true."),
        "perceptual": perceptual,
    }
    return result

# ------------------------------------------------------------ output safety --
class OutputError(Exception):
    def __init__(self, code, message):
        super().__init__(message); self.code = code

def _same_file(p, q):
    """True if p and q name the same file: normalized/real path, or same
    device+inode (covers symlink and hardlink) when both exist."""
    if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(q)):
        return True
    if os.path.normcase(os.path.realpath(p)) == os.path.normcase(os.path.realpath(q)):
        return True
    try:
        return os.path.samefile(p, q)
    except OSError:
        return False

def validate_output_path(out, inputs):
    for label, inp in inputs:
        if _same_file(out, inp):
            raise OutputError("OUTPUT_ALIASES_INPUT",
                              f"--json output {out!r} is the same file as input {label} {inp!r}; refusing to overwrite source")
    if os.path.lexists(out):
        raise OutputError("OUTPUT_EXISTS",
                          f"--json output {out!r} already exists; refusing to overwrite (choose a new path)")
    parent = os.path.dirname(os.path.abspath(out))
    if not os.path.isdir(parent):
        raise OutputError("OUTPUT_PARENT_MISSING", f"--json output directory {parent!r} does not exist")

def _strict_json(payload):
    """Strict JSON: NaN/Infinity are never emitted (allow_nan=False)."""
    return json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False)

def write_json_exclusive(out, payload):
    """Write JSON to a brand-new file only; no partial file on failure."""
    parent = os.path.dirname(os.path.abspath(out))
    text = _strict_json(payload) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=".tiff16_compare.", suffix=".tmp", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text); f.flush(); os.fsync(f.fileno())
        try:
            os.link(tmp, out)
        except FileExistsError:
            raise OutputError("OUTPUT_EXISTS",
                              f"--json output {out!r} already exists; refusing to overwrite")
        except OSError:
            fd2 = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            try:
                with os.fdopen(fd2, "w", encoding="utf-8") as f:
                    f.write(text); f.flush(); os.fsync(f.fileno())
            except BaseException:
                try: os.unlink(out)
                except OSError: pass
                raise
    finally:
        try: os.unlink(tmp)
        except OSError: pass

def _error_payload(code, message, exit_code, measurement_status="ERROR",
                   pixel_threshold_status="NOT_EVALUATED"):
    return {"measurement_status": measurement_status,
            "pixel_threshold_status": pixel_threshold_status,
            "equivalence_status": pixel_threshold_status,
            "gate_status": "ERROR" if exit_code == 3 else "FAIL",
            "overall_status": "ERROR" if exit_code == 3 else "FAIL",
            "failures": [{"code": code, "message": message}],
            "exit_code": exit_code}

def _emit(result, json_path):
    if json_path:
        try:
            write_json_exclusive(json_path, result)
        except (OutputError, OSError, ValueError) as e:
            err = _error_payload(getattr(e, "code", "OUTPUT_WRITE_ERROR"), str(e), 3,
                                 measurement_status=result.get("measurement_status", "ERROR"),
                                 pixel_threshold_status=result.get("pixel_threshold_status",
                                                                   "NOT_EVALUATED"))
            print(_strict_json(err))
            return 3, str(e)
    print(_strict_json(result))
    return result["exit_code"], None

def validate_thresholds(raw_mae, raw_abs):
    """Parse/validate CLI thresholds. Returns (thresholds, error_message).

    --max-mae: finite float in 0..65535. --max-abs: integer in 0..65535.
    NaN/Infinity/-Infinity, negatives and out-of-range values are rejected
    so they can never produce a false equivalence PASS.
    """
    thresholds = {}
    if raw_mae is not None:
        try:
            mae = float(raw_mae)
        except (TypeError, ValueError):
            return None, "--max-mae value is not a number"
        if not math.isfinite(mae):
            return None, "--max-mae value is not finite (non-finite thresholds rejected)"
        if not (0.0 <= mae <= 65535.0):
            return None, f"--max-mae {mae} out of range 0..65535 uint16 levels"
        thresholds["max_mae"] = mae
    if raw_abs is not None:
        if not re.fullmatch(r"[+-]?\d+", str(raw_abs).strip()):
            return None, "--max-abs value is not an integer"
        max_abs = int(raw_abs)
        if not (0 <= max_abs <= 65535):
            return None, f"--max-abs {max_abs} out of range 0..65535 uint16 levels"
        thresholds["max_abs"] = max_abs
    return thresholds, None

def _normalize_argv(argv):
    """Join '--max-mae -inf' style pairs so argparse does not mistake a
    negative/non-finite threshold value for an option flag."""
    if argv is None:
        argv = sys.argv[1:]
    out, i = [], 0
    while i < len(argv):
        tok = argv[i]
        if tok in ("--max-mae", "--max-abs") and i + 1 < len(argv) \
                and re.fullmatch(r"-[\d.]+([eE][+-]?\d+)?|-(?i:inf(inity)?|nan)", argv[i + 1]):
            out.append(f"{tok}={argv[i + 1]}"); i += 2
        else:
            out.append(tok); i += 1
    return out

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("a"); ap.add_argument("b")
    ap.add_argument("--json", help="write JSON report to this NEW path (never overwrites input or existing file)")
    ap.add_argument("--perceptual-srgb", action="store_true",
                    help="also compute CIE76 dE; refused unless both ICC profiles are valid sRGB")
    ap.add_argument("--require-icc-match", action="store_true",
                    help="fail unless both ICC profiles are valid and byte-identical (ICC_MATCH)")
    ap.add_argument("--allow-orientation-mismatch", action="store_true")
    ap.add_argument("--max-mae", help="equivalence threshold: finite number 0..65535; fail (exit 2) if RGB MAE exceeds this many uint16 levels")
    ap.add_argument("--max-abs", help="equivalence threshold: integer 0..65535; fail (exit 2) if max abs diff exceeds this")
    args = ap.parse_args(_normalize_argv(argv))

    if args.json:
        try:
            validate_output_path(args.json, [("A", args.a), ("B", args.b)])
        except OutputError as e:
            err = _error_payload(e.code, str(e), 3, measurement_status="NOT_MEASURED")
            print(_strict_json(err))
            print(f"ERROR [{e.code}]: {e}; overall_status=ERROR", file=sys.stderr)
            return 3

    thresholds, threshold_error = validate_thresholds(args.max_mae, args.max_abs)
    if threshold_error:
        err = _error_payload("INVALID_THRESHOLD", threshold_error, 2,
                             measurement_status="NOT_MEASURED",
                             pixel_threshold_status="INVALID")
        code, werr = _emit(err, args.json)
        print(f"FAIL [INVALID_THRESHOLD]: {threshold_error}; overall_status=FAIL",
              file=sys.stderr)
        if werr:
            print(f"ERROR: {werr}", file=sys.stderr)
        return code

    try:
        r = compare(args.a, args.b, args.perceptual_srgb)
    except (TiffError, OSError) as e:
        err = _error_payload("MEASUREMENT_ERROR", str(e), 3)
        code, werr = _emit(err, args.json)
        print(f"ERROR [MEASUREMENT_ERROR]: {e}", file=sys.stderr)
        if werr:
            print(f"ERROR: {werr}", file=sys.stderr)
        return code

    failures = []
    if not r["orientation_match"] and not args.allow_orientation_mismatch:
        failures.append({"code": "ORIENTATION_MISMATCH",
                         "message": "Orientation tag mismatch (stored pixels compared as-is)"})
    if args.require_icc_match and r["icc_status"] != "ICC_MATCH":
        failures.append({"code": r["icc_status"],
                         "message": (f"ICC requirement failed: {r['icc_status']} "
                                     f"(A {r['a']['icc_status']}, B {r['b']['icc_status']}, "
                                     f"hash_match={r['icc_hash_match']}); ICC_MATCH requires both "
                                     "profiles valid and byte-identical")})
    if args.perceptual_srgb and r["perceptual"]["status"] != "COMPUTED":
        failures.append({"code": "PERCEPTUAL_SRGB_REFUSED",
                         "message": r["perceptual"]["reason"]})
    pixel_failures = []
    if "max_mae" in thresholds and r["rgb"]["mae"] > thresholds["max_mae"]:
        pixel_failures.append({"code": "MAE_ABOVE_THRESHOLD",
                               "message": f"RGB MAE {r['rgb']['mae']} > threshold {thresholds['max_mae']} uint16 levels"})
    if "max_abs" in thresholds and r["rgb"]["max_abs"] > thresholds["max_abs"]:
        pixel_failures.append({"code": "MAX_ABS_ABOVE_THRESHOLD",
                               "message": f"max abs diff {r['rgb']['max_abs']} > threshold {thresholds['max_abs']}"})
    failures.extend(pixel_failures)
    r["thresholds"] = thresholds
    if thresholds:
        r["pixel_threshold_status"] = "FAIL" if pixel_failures else "PASS"
    else:
        r["pixel_threshold_status"] = "NOT_EVALUATED"
    r["equivalence_status"] = r["pixel_threshold_status"]
    r["failures"] = failures
    # gate_status covers required ICC/orientation/perceptual gates only;
    # overall_status additionally requires pixel thresholds to have passed.
    gate_failures = [f for f in failures if f not in pixel_failures]
    r["gate_status"] = "FAIL" if gate_failures else "PASS"
    if failures:
        r["overall_status"] = "FAIL"
    elif thresholds:
        r["overall_status"] = "PASS"
    else:
        r["overall_status"] = "NOT_EVALUATED"
    r["exit_code"] = 2 if failures else 0

    code, werr = _emit(r, args.json)
    if werr:
        print(f"ERROR: {werr}; overall_status=ERROR", file=sys.stderr)
        return code
    for f in failures:
        print(f"FAIL [{f['code']}]: {f['message']}", file=sys.stderr)
    if failures:
        print(f"overall_status=FAIL (measurement={r['measurement_status']}, "
              f"pixel_threshold={r['pixel_threshold_status']}, gate={r['gate_status']})",
              file=sys.stderr)
    elif thresholds:
        print(f"MEASUREMENT OK; pixel_threshold PASS against thresholds {thresholds} "
              f"(exact_pixel_match={r['exact_pixel_match']}); overall_status=PASS",
              file=sys.stderr)
    else:
        print("MEASUREMENT OK; pixel_threshold NOT_EVALUATED (no threshold supplied) — "
              "exit 0 does not mean the images are identical/equivalent; "
              "overall_status=NOT_EVALUATED", file=sys.stderr)
    return code

if __name__ == "__main__":
    sys.exit(main())
