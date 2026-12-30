#!/usr/bin/env python3
"""Dec-29 intake: verify a real Sony A7C .ARW + .JPG pair.

SANDBOX COPY (intake_sandbox/, item2): patched from
staging_integrated/intake_dec29/verify_real_arw_jpg_pair.py
(sha256 f7850e35...25b) without modifying the staging original.
Patch: Sony MakerNote raw-IFD validation (ARW form has NO header:
the blob starts directly with the IFD entry count; OOC JPG form
has a 12-byte "SONY DSC \\0\\0\\0" header before the same IFD),
indexed SubIFDs (SubIFD[0], SubIFD[1], ...; previously every
SubIFD overwrote the previous one), IFD1/Interop/GPS pointer
IFDs, cross-IFD0/Exif(/IFD1) Make/Model agreement, full TIFF
types 1..12, JPEG EXIF bounded by its APP1 segment, and OOC
ColorSpace=1 with no embedded ICC reported as INFO (expected
for Sony OOC sRGB JPEG), not WARN.

Ready for the post-24..28/12 field-test pairs. Read-only: files
are opened read-only, SHA-256 taken before and after, size/mtime
checked unchanged (RAW immutable check). Parses TIFF/EXIF
directly (no exiftool dependency): dimensions, Orientation 1-8,
ICC, core EXIF comparison, MakerNote structural validation,
corrupt-image detection (JPEG full decode via PIL,
TIFF structure + strip bounds for ARW).

Honest limits: this does NOT decode real ARW raw data (no
rawpy/LibRaw), cannot prove MakerNote authenticity (a
structurally valid Sony-like MakerNote IFD can be fabricated;
only missing / empty / zero- or 0xFF-filled / plain-text /
placeholder / structurally broken MakerNote is flagged), and
synthetic ARW-like fixtures used in self-checks are NOT real
ARW evidence. Verdict PASS means the pair is structurally
consistent for intake, not body-verified: 0/18, REAL CAMERA
NO-GO, isp_sync_gate=0 until Neon/William judge the real
evidence.

MakerNote structure (dissected on the P17B sample pair, see
evidence/makernote_dissection.md): ARW MakerNote is a raw IFD
(no header, 102 entries); JPG MakerNote is the 12-byte header
b"SONY DSC \\x00\\x00\\x00" + IFD (103 entries, the extra one
being tag 0x2001 type 7 count 0). Entry value offsets for
values >4 bytes are TIFF-base-relative in both files (the
largest value end equals MakerNote TIFF offset + MakerNote
length exactly); a MakerNote-relative base is accepted only
if every offset value fits under that single base instead.
Overflow values start immediately after the entry table, so
the first overflow value overlaps the 4-byte next-IFD slot:
the next-IFD pointer is therefore NOT validated. Entry order
is not sorted in real Sony MakerNote and is not required.

FAIL semantics (S8-B patch + re-judge MED-3): an expected-SHA
manifest that does not name both pair files FAILs (a typo must
not silently disable the immutable gate); Orientation must be
present and 1-8 in both files (0/missing FAIL, never defaulted);
identity is exact -- Make must be exactly Sony and Model
exactly ILCE-7C in BOTH files (ILCE-7CR is a different body and
FAILs; no substring match), and Make/Model/DateTimeOriginal
absent in either or both files FAILs like a mismatch, never
WARN-exit-0; ARW dimensions (256/257 or 40962/40963) must be
present and positive (missing dims FAIL, aspect never silently
skipped); ARW strip tags must be present with equal
offset/count lengths, sane byte counts (per-strip minimum, raw
IFD total plausible for the pixel count), in-file bounds, and
strip data outside the TIFF header/IFD structures (offset 0 /
1-byte strip FAILs); a present ICC profile must be
structurally valid (size field, acsp magic, device class, tag
table in bounds, >=1 tag and a non-empty desc -- garbage and
0-tag ICC FAIL, absent ICC is WARN); other core mismatches
WARN; malformed JPEG segments (short SOF/ICC/EXIF) produce a
structured FAIL verdict, never a traceback.

Usage:
  verify_real_arw_jpg_pair.py PAIR.ARW PAIR.JPG [--strict]
                              [--expected-sha256 MANIFEST]
  verify_real_arw_jpg_pair.py --make-synthetic DIR [--orientation N]
                              [--makernote sony|missing|fabricated]
Exit: 0 PASS (or WARN without --strict), 1 FAIL, 2 usage.
"""
import argparse
import hashlib
import io
import json
import struct
import sys
from pathlib import Path

sys.dont_write_bytecode = True

# TIFF tag ids
T_WIDTH, T_LENGTH, T_MAKE, T_MODEL, T_ORIENT = 256, 257, 271, 272, 274
T_DATETIME, T_EXIF_IFD, T_ICC = 306, 34665, 34675
T_EXPOSURE, T_FNUMBER, T_ISO = 33434, 33437, 34855
T_DT_ORIG, T_FOCAL, T_MAKERNOTE = 36867, 37386, 37500
T_PIXEL_X, T_PIXEL_Y, T_COLORSPACE, T_WB = 40962, 40963, 40961, 41987
T_STRIP_OFF, T_STRIP_BYTES, T_SUBIFDS = 273, 279, 330
T_GPS_IFD, T_INTEROP_IFD = 34853, 40965
# Full classic-TIFF type table 1..12 (6=SBYTE, 8=SSHORT,
# 11=FLOAT, 12=DOUBLE were missing; real A7C SubIFD carries
# type-8 entries, and MakerNote entries span types 1..10).
TYPE_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2,
              9: 4, 10: 8, 11: 4, 12: 8}
# Exact 12-byte Sony MakerNote headers (OOC JPG form). The ARW
# form has no header at all: raw IFD from byte 0. A bare
# "SONY..." prefix with any other padding is broken, not ok.
SONY_MAKERNOTE_HEADERS = (b"SONY DSC \x00\x00\x00",
                          b"SONY CAM \x00\x00\x00")
PLACEHOLDER_WORDS = (b"SYNTHETIC", b"FABRICATED", b"FAKE", b"TODO",
                     b"PLACEHOLDER", b"LOREM")
MIN_MAKERNOTE_BYTES = 64
MAX_MAKERNOTE_ENTRIES = 512
MIN_STRIP_BYTES = 512  # per-strip floor; raw/thumbnail strips
# are far larger, a header-sized strip evidences no raw data


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Tiff:
    """Minimal read-only TIFF/EXIF parser.

    IFD0 -> IFD1 -> ... next-chain, Exif, Interop, GPS pointer
    IFDs, and INDEXED SubIFDs (SubIFD[0], SubIFD[1], ... in
    SubIFDs-tag order across all parents; the staging parser
    named every SubIFD "SubIFD", so a second SubIFD silently
    overwrote the first one's tags/strips). Duplicate IFD
    offsets (cycle / aliased SubIFD), duplicate tags inside one
    IFD (recorded, first wins), entry types outside 1..12 and
    offsets beyond `limit` are broken structure. `limit` bounds
    the TIFF byte space (JPEG: the APP1 EXIF segment end, so a
    corrupt offset cannot wander into entropy data; ARW: EOF).
    """

    def __init__(self, data, base=0, limit=None):
        self.data = data
        self.base = base
        self.limit = (len(data) - base) if limit is None else limit
        if self.limit < 8 or len(data) < base + 8:
            raise ValueError("TIFF too short")
        order = data[base:base + 2]
        self.end = "<" if order == b"II" else ">" if order == b"MM" \
            else None
        if self.end is None:
            raise ValueError(f"bad TIFF byte order {order!r}")
        magic = self._u16(base + 2)
        if magic != 42:
            raise ValueError(f"bad TIFF magic {magic} (not classic TIFF)")
        self.ifd0_off = self._u32(base + 4)
        self.tags = {}          # (ifd_name, tag) -> value (first)
        self.raw_tags = {}      # (ifd_name, tag) -> raw bytes
        self.raw_offsets = {}   # (ifd_name, tag) -> TIFF-relative
        #                         offset of the value bytes
        self.ifd_offsets = {}   # ifd_name -> TIFF-relative offset
        self.occurrences = []   # (ifd_name, tag, value), in order
        self.duplicates = []    # (ifd_name, tag) seen twice+
        self._visited = {}      # offset -> ifd_name (cycle guard)
        self._subifd_next = 0
        self._kind_next = {}
        # Byte ranges (relative to TIFF base) occupied by the
        # header / IFD tables / overflow values: strip data must
        # lie outside all of them (re-judge MED-3).
        self.structure_ranges = [(0, 8)]
        self._parse_ifd(self.ifd0_off, "IFD0", depth=0)

    def _u16(self, off):
        return struct.unpack_from(self.end + "H", self.data, off)[0]

    def _u32(self, off):
        return struct.unpack_from(self.end + "I", self.data, off)[0]

    def _value(self, typ, count, raw):
        if typ == 2:  # ASCII
            return raw.split(b"\x00")[0].decode("ascii", "replace")
        if typ in (1, 6, 7):  # BYTE / SBYTE / UNDEFINED
            return raw
        fmt = {3: "H", 4: "I", 8: "h", 9: "i",
               11: "f", 12: "d"}.get(typ)
        if fmt:
            vals = list(struct.unpack(
                self.end + fmt * count, raw[:TYPE_SIZES[typ] * count]))
            return vals[0] if count == 1 else vals
        if typ in (5, 10):
            f = "II" if typ == 5 else "ii"
            out = []
            for i in range(count):
                num, den = struct.unpack_from(
                    self.end + f, raw, i * 8)
                out.append(num / den if den else float("inf"))
            return out[0] if count == 1 else out
        return raw

    def _kind_name(self, kind):
        n = self._kind_next.get(kind, 0)
        self._kind_next[kind] = n + 1
        return kind if n == 0 else f"{kind}[{n}]"

    def _parse_ifd(self, off, name, depth):
        if depth > 6:
            raise ValueError(f"{name} IFD nesting too deep")
        if not isinstance(off, int) or isinstance(off, bool) \
                or off < 8 or off + 2 > self.limit:
            raise ValueError(
                f"{name} offset {off!r} out of bounds "
                f"(TIFF limit {self.limit})")
        if off in self._visited:
            raise ValueError(
                f"{name} offset {off} duplicates "
                f"{self._visited[off]} (IFD cycle/alias)")
        self._visited[off] = name
        self.ifd_offsets[name] = off
        pos = self.base + off
        count = self._u16(pos)
        if count == 0 or count > 512:
            raise ValueError(
                f"{name} entry count {count} implausible")
        table_end = off + 2 + count * 12 + 4
        if table_end > self.limit:
            raise ValueError(
                f"{name} table truncated ({table_end} > "
                f"TIFF limit {self.limit})")
        self.structure_ranges.append((off, table_end))
        pointers = []
        for i in range(count):
            e = pos + 2 + i * 12
            tag, typ, cnt = struct.unpack_from(
                self.end + "HHI", self.data, e)
            if typ not in TYPE_SIZES:
                raise ValueError(
                    f"{name} tag {tag} type {typ} outside 1..12")
            size = TYPE_SIZES[typ] * cnt
            if size <= 4:
                raw = self.data[e + 8:e + 8 + size]
                raw_off = off + 2 + i * 12 + 8
            else:
                voff = self._u32(e + 8)
                if voff < 8 or voff + size > self.limit:
                    raise ValueError(
                        f"{name} tag {tag} value out of bounds "
                        f"({voff}+{size} > TIFF limit "
                        f"{self.limit})")
                self.structure_ranges.append((voff, voff + size))
                raw = self.data[self.base + voff:
                                self.base + voff + size]
                raw_off = voff
            value = self._value(typ, cnt, raw)
            self.occurrences.append((name, tag, value))
            if (name, tag) in self.tags:
                self.duplicates.append((name, tag))
            else:
                self.tags[(name, tag)] = value
                self.raw_tags[(name, tag)] = raw
                self.raw_offsets[(name, tag)] = raw_off
            if tag in (T_EXIF_IFD, T_INTEROP_IFD, T_GPS_IFD):
                kind = {T_EXIF_IFD: "Exif",
                        T_INTEROP_IFD: "Interop",
                        T_GPS_IFD: "GPS"}[tag]
                if not isinstance(value, int) \
                        or isinstance(value, bool):
                    raise ValueError(
                        f"{name} tag {tag} pointer not an "
                        f"offset: {value!r}")
                pointers.append((value, self._kind_name(kind)))
            if tag == T_SUBIFDS:
                vals = value if isinstance(value, list) else [value]
                for v in vals:
                    if not isinstance(v, int) \
                            or isinstance(v, bool) or v <= 0:
                        raise ValueError(
                            f"{name} SubIFDs entry {v!r} is "
                            f"not a valid offset")
                    pointers.append(
                        (v, f"SubIFD[{self._subifd_next}]"))
                    self._subifd_next += 1
        for poff, pname in pointers:
            self._parse_ifd(poff, pname, depth + 1)
        nxt = self._u32(pos + 2 + count * 12)
        if nxt:
            if name.startswith("IFD") and name[3:].isdigit():
                nname = f"IFD{int(name[3:]) + 1}"
            else:
                nname = self._kind_name(name + "Next")
            self._parse_ifd(nxt, nname, depth + 1)

    def ifd_order(self):
        """Deterministic lookup order: IFD0, Exif, indexed
        SubIFDs, IFD1..., Interop/GPS, then parse order."""
        names = list(self.ifd_offsets)
        def rank(n):
            if n == "IFD0":
                return (0, 0)
            if n == "Exif":
                return (1, 0)
            if n.startswith("SubIFD["):
                return (2, int(n[7:-1]))
            if n.startswith("IFD") and n[3:].isdigit():
                return (3, int(n[3:]))
            return (4, names.index(n))
        return sorted(names, key=rank)

    def subifd_names(self):
        return [n for n in self.ifd_order()
                if n.startswith("SubIFD[")]

    def get(self, tag, ifds=None):
        for ifd in (ifds if ifds is not None else self.ifd_order()):
            if (ifd, tag) in self.tags:
                return self.tags[(ifd, tag)]
        return None

    def raw(self, tag, ifds=None):
        found = self.find_raw(tag, ifds)
        return found[1] if found else None

    def find_raw(self, tag, ifds=None):
        """(ifd_name, raw_bytes, tiff_relative_offset) or None.
        Default search puts Exif first (MakerNote/ICC live
        there), then IFD0, then the remaining IFDs in order."""
        if ifds is None:
            order = self.ifd_order()
            ifds = (["Exif"] if "Exif" in order else []) + \
                [n for n in order if n != "Exif"]
        for ifd in ifds:
            if (ifd, tag) in self.raw_tags:
                return (ifd, self.raw_tags[(ifd, tag)],
                        self.raw_offsets[(ifd, tag)])
        return None

    def occurrences_of(self, tag, ifds=None):
        return [(n, v) for n, t, v in self.occurrences
                if t == tag and (ifds is None or n in ifds)]


def parse_jpeg(path):
    """SOF dims, APP1 EXIF TIFF, APP2 ICC, EOI, PIL decode check."""
    data = Path(path).read_bytes()
    info = {"size": len(data), "sof": None, "exif": None,
            "icc": None, "eoi": data[-2:] == b"\xff\xd9",
            "decode_ok": False, "decode_error": None,
            "segment_error": None}
    if data[:2] != b"\xff\xd8":
        info["decode_error"] = "not a JPEG (no SOI)"
        return info
    icc_parts = {}
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            break
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        if marker == 0xDA:  # SOS: entropy data follows
            break
        length = struct.unpack_from(">H", data, pos + 2)[0]
        if length < 2 or pos + 2 + length > len(data):
            info["segment_error"] = (
                f"segment FF{marker:02X} length {length} "
                f"out of file at {pos}")
            break
        seg = data[pos + 4:pos + 2 + length]
        try:
            if marker == 0xE1 and seg[:6] == b"Exif\x00\x00":
                if info["exif"] is not None:
                    info["segment_error"] = (
                        "duplicate APP1 EXIF segment "
                        "(second EXIF must not silently win)")
                else:
                    try:
                        # Bound TIFF offsets by the APP1 segment
                        # end: corrupt offsets must not wander
                        # into XMP/entropy data past the segment.
                        info["exif"] = Tiff(
                            data, base=pos + 4 + 6,
                            limit=len(seg) - 6)
                    except Exception as exc:
                        info["decode_error"] = \
                            f"EXIF TIFF parse: {exc}"
            elif marker == 0xE2 and seg[:12] == b"ICC_PROFILE\x00":
                if len(seg) < 14:
                    info["segment_error"] = (
                        "ICC_PROFILE segment too short "
                        f"({len(seg)} bytes, no seq/count)")
                elif seg[12] in icc_parts:
                    info["segment_error"] = (
                        f"duplicate ICC_PROFILE part {seg[12]}")
                else:
                    icc_parts[seg[12]] = (seg[13], seg[14:])
            elif marker in (0xC0, 0xC1, 0xC2):
                if len(seg) < 5:
                    info["segment_error"] = (
                        f"SOF segment too short ({len(seg)} bytes)")
                else:
                    h, w = struct.unpack_from(">HH", seg, 1)
                    info["sof"] = (w, h)
        except Exception as exc:  # structured FAIL, never crash
            info["segment_error"] = f"segment FF{marker:02X}: {exc}"
        pos += 2 + length
    if icc_parts:
        counts = {c for c, _ in icc_parts.values()}
        seqs = sorted(icc_parts)
        if len(counts) != 1 or seqs != list(
                range(1, seqs[-1] + 1)) or \
                seqs[-1] != next(iter(counts)):
            info["segment_error"] = (
                f"ICC_PROFILE parts inconsistent: seqs {seqs}, "
                f"declared counts {sorted(counts)}")
        else:
            info["icc"] = b"".join(
                icc_parts[k][1] for k in seqs)
    try:
        from PIL import Image
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            info["pil_size"] = im.size
        info["decode_ok"] = True
    except Exception as exc:
        info["decode_error"] = f"JPEG decode: {exc}"
    return info


def icc_description(icc):
    if not icc or len(icc) < 132:
        return None
    try:
        count = struct.unpack_from(">I", icc, 128)[0]
        for i in range(min(count, 64)):
            off = 132 + i * 12
            sig = icc[off:off + 4]
            if sig == b"desc":
                toff, tsize = struct.unpack_from(">II", icc, off + 4)
                raw = icc[toff:toff + tsize]
                # 'desc' text type: 8-byte sig/reserved + count + ascii
                if raw[:4] == b"desc" and len(raw) > 12:
                    n = struct.unpack_from(">I", raw, 8)[0]
                    return raw[12:12 + max(0, n - 1)].decode(
                        "ascii", "replace")
                return raw.split(b"\x00")[0].decode("ascii", "replace")
    except Exception:
        return None
    return None


ICC_CLASSES = (b"mntr", b"prtr", b"scnr", b"link", b"spac",
               b"abst", b"nmcl")


def icc_validate(icc):
    """(ok, detail): structural ICC validation, not presence."""
    if not icc:
        return False, "absent"
    if len(icc) < 132:
        return False, f"only {len(icc)} bytes (<132 header+count)"
    declared = struct.unpack_from(">I", icc, 0)[0]
    if declared != len(icc):
        return False, (f"size field {declared} != actual "
                       f"{len(icc)} bytes")
    if icc[36:40] != b"acsp":
        return False, f"magic {icc[36:40]!r} != b'acsp'"
    if icc[12:16] not in ICC_CLASSES:
        return False, f"device class {icc[12:16]!r} unknown"
    count = struct.unpack_from(">I", icc, 128)[0]
    if count < 1:
        return False, "0 tags (empty profile is not a profile)"
    if count > 256 or 132 + count * 12 > len(icc):
        return False, f"tag count {count} out of bounds"
    for i in range(count):
        off = 132 + i * 12
        toff, tsize = struct.unpack_from(">II", icc, off + 4)
        if toff + tsize > len(icc):
            return False, (f"tag {icc[off:off + 4]!r} data "
                           f"{toff}+{tsize} out of profile")
    if not (icc_description(icc) or "").strip():
        return False, f"{count} tags but no desc (unidentifiable)"
    return True, (f"{len(icc)} bytes, class "
                  f"{icc[12:16].decode('ascii', 'replace')}, "
                  f"{count} tags, desc {icc_description(icc)!r}")


def validate_makernote(raw, mn_tiff_offset=None, endian="<"):
    """Structural Sony MakerNote validation.

    Returns (status, detail, info); status is ok / missing /
    fabricated_suspect / broken. Two real A7C forms:
      raw-ifd   ARW: IFD entry count at byte 0, no header
      headered  JPG: 12-byte SONY DSC/CAM header, then the IFD
    Entry count, tag ids (nonzero, unique), types 1..12 and
    value bounds are all checked. Values >4 bytes carry an
    offset that must land inside the MakerNote blob, after the
    entry table, under ONE consistent base: TIFF-base-relative
    (real A7C, both files) or MakerNote-relative (accepted
    only if every offset value fits that base instead).
    Empty, all-0x00, all-0xFF, plain-text, placeholder and
    otherwise broken blobs FAIL. A count-0 entry is allowed
    (real JPG tag 0x2001 type 7 count 0) unless every entry
    is count-0. Authenticity is NOT provable this way.
    """
    info = {"bytes": len(raw) if raw else 0, "form": None,
            "entries": None, "offset_base": None}
    if not raw:
        return "missing", "MakerNote tag 37500 absent/empty", info
    info["sha256"] = hashlib.sha256(raw).hexdigest()
    if len(raw) < MIN_MAKERNOTE_BYTES:
        return ("broken",
                f"MakerNote only {len(raw)} bytes "
                f"(<{MIN_MAKERNOTE_BYTES}; real Sony MakerNote "
                f"is far larger)", info)
    if set(raw) == {0}:
        return "broken", "MakerNote all 0x00 bytes", info
    if set(raw) == {0xFF}:
        return "broken", "MakerNote all 0xFF bytes", info
    upper = raw.upper()
    for word in PLACEHOLDER_WORDS:
        if word in upper:
            return ("fabricated_suspect",
                    f"placeholder word {word.decode()} in "
                    f"MakerNote", info)
    header = next((h for h in SONY_MAKERNOTE_HEADERS
                   if raw.startswith(h)), None)
    if header is not None:
        start, info["form"] = len(header), "headered"
    elif raw[:4].upper() == b"SONY":
        return ("broken",
                f"MakerNote SONY header {raw[:12]!r} is not an "
                f"exact 12-byte Sony DSC/CAM header", info)
    else:
        start, info["form"] = 0, "raw-ifd"
        head = raw[:256]
        printable = sum(1 for b in head
                        if 0x20 <= b < 0x7F or b in (9, 10, 13))
        if printable >= 0.9 * len(head):
            return ("fabricated_suspect",
                    "MakerNote is plain text, not a Sony IFD",
                    info)
    if start + 2 > len(raw):
        return "broken", "MakerNote truncated before entry count", info
    count = struct.unpack_from(endian + "H", raw, start)[0]
    info["entries"] = count
    if count == 0:
        return ("broken",
                "MakerNote IFD entry count 0 (empty IFD)", info)
    if count > MAX_MAKERNOTE_ENTRIES:
        return ("broken",
                f"MakerNote IFD entry count {count} implausible "
                f"(>{MAX_MAKERNOTE_ENTRIES})", info)
    entries_end = start + 2 + count * 12  # relative to MN start
    if entries_end + 4 > len(raw):
        return ("broken",
                f"MakerNote IFD table truncated: {count} "
                f"entries need {entries_end + 4} bytes, blob "
                f"is {len(raw)}", info)
    errors, seen, offset_values = [], set(), []
    zero_count, types = 0, {}
    for i in range(count):
        e = start + 2 + i * 12
        tag, typ, cnt = struct.unpack_from(
            endian + "HHI", raw, e)
        voff = struct.unpack_from(endian + "I", raw, e + 8)[0]
        types[typ] = types.get(typ, 0) + 1
        if tag == 0:
            errors.append(f"entry {i} tag id 0")
        elif tag in seen:
            errors.append(f"entry {i} duplicate tag 0x{tag:04X}")
        seen.add(tag)
        if typ not in TYPE_SIZES:
            errors.append(
                f"entry {i} tag 0x{tag:04X} type {typ} "
                f"outside 1..12")
            continue
        size = TYPE_SIZES[typ] * cnt
        if cnt == 0:
            zero_count += 1
        if size > len(raw):
            errors.append(
                f"entry {i} tag 0x{tag:04X} type {typ} "
                f"count {cnt} = {size} bytes > MakerNote "
                f"{len(raw)}")
        elif size > 4:
            offset_values.append((tag, typ, cnt, voff, size))
    info["types"] = {str(k): types[k] for k in sorted(types)}
    info["zero_count_entries"] = zero_count
    info["offset_values"] = len(offset_values)
    if errors:
        return ("broken",
                "MakerNote IFD broken: " + "; ".join(errors[:4]),
                info)
    if zero_count == count:
        return ("broken",
                "MakerNote IFD every entry count 0", info)
    # Offset-base resolution: all offset values must fit inside
    # the blob, at/after the entry-table end (real Sony puts
    # the first overflow value over the next-IFD slot, i.e. at
    # entries_end exactly), under one consistent base.
    candidates = []
    if mn_tiff_offset is not None:
        candidates.append(("tiff", mn_tiff_offset))
    if not candidates or candidates[0][1] != 0:
        candidates.append(("makernote", 0))
    for base_name, base in candidates:
        bad = [(tag, voff, size) for tag, typ, cnt, voff, size
               in offset_values
               if voff < base + entries_end
               or voff + size > base + len(raw)]
        if not bad:
            info["offset_base"] = base_name
            return ("ok",
                    f"{info['form']} Sony MakerNote IFD, "
                    f"{count} entries, {len(raw)} bytes, "
                    f"{len(offset_values)} offset values "
                    f"({base_name}-relative, in-bounds; "
                    f"authenticity not provable)", info)
    bad = [(f"0x{tag:04X}", voff, size)
           for tag, typ, cnt, voff, size in offset_values
           if not any(base + entries_end <= voff
                      and voff + size <= base + len(raw)
                      for _, base in candidates)]
    return ("broken",
            f"MakerNote offset values out of bounds / mixed "
            f"bases (mn_tiff_offset={mn_tiff_offset}, blob "
            f"{len(raw)} bytes, entries_end {entries_end}): "
            f"{bad[:4] if bad else 'no single base fits all'}",
            info)


def makernote_status(tiff):
    """(status, detail, info) for a parsed TIFF's MakerNote."""
    if tiff is None:
        return "missing", "no EXIF", {"bytes": 0, "form": None}
    found = tiff.find_raw(T_MAKERNOTE)
    if not found:
        return ("missing", "MakerNote tag 37500 absent/empty",
                {"bytes": 0, "form": None})
    ifd_name, raw, raw_off = found
    status, detail, info = validate_makernote(
        raw, mn_tiff_offset=raw_off, endian=tiff.end)
    info["ifd"] = ifd_name
    info["tiff_offset"] = raw_off
    return status, detail, info


def oriented(w, h, orient):
    return (h, w) if orient in (5, 6, 7, 8) else (w, h)


def verify_pair(arw_path, jpg_path, expected_sha=None):
    arw, jpg = Path(arw_path), Path(jpg_path)
    checks = []

    def check(name, status, detail):
        checks.append({"check": name, "status": status,
                       "detail": str(detail)})

    before = {}
    for label, p in (("arw", arw), ("jpg", jpg)):
        if not p.is_file():
            check(f"{label}_exists", "FAIL", f"{p} missing")
            return _verdict(checks, {})
        st = p.stat()
        before[label] = (sha256_file(p), st.st_size, st.st_mtime_ns)
    if expected_sha is not None:
        for label, p in (("arw", arw), ("jpg", jpg)):
            want = expected_sha.get(p.name)
            if want:
                check(f"{label}_expected_sha256",
                      "PASS" if before[label][0] == want else "FAIL",
                      before[label][0])
            else:
                check(f"{label}_expected_sha256", "FAIL",
                      f"manifest does not name {p.name} "
                      f"(names: {sorted(expected_sha)}); "
                      f"immutable gate must not silently skip")
        extra = sorted(set(expected_sha) - {arw.name, jpg.name})
        if extra:
            check("expected_sha256_extra_names", "WARN",
                  f"manifest also names {extra}")

    # ARW TIFF structure
    arw_tiff = None
    try:
        arw_tiff = Tiff(arw.read_bytes())
        check("arw_tiff_parse", "PASS",
              f"{len(arw_tiff.tags)} tags")
    except Exception as exc:
        check("arw_tiff_parse", "FAIL", exc)
    jinfo = parse_jpeg(jpg)
    check("jpg_decode", "PASS" if jinfo["decode_ok"] else "FAIL",
          jinfo["decode_error"] or f"SOF {jinfo['sof']}")
    if jinfo.get("segment_error"):
        check("jpg_segment_parse", "FAIL", jinfo["segment_error"])
    check("jpg_eoi", "PASS" if jinfo["eoi"] else "FAIL",
          "EOI marker present" if jinfo["eoi"] else "truncated JPEG")
    jpg_tiff = jinfo["exif"]
    check("jpg_exif_present", "PASS" if jpg_tiff else "FAIL",
          "APP1 EXIF" if jpg_tiff else "no EXIF segment")

    meta = {}
    if arw_tiff and jpg_tiff:
        # dimensions + orientation
        aw = arw_tiff.get(T_PIXEL_X) or arw_tiff.get(T_WIDTH)
        ah = arw_tiff.get(T_PIXEL_Y) or arw_tiff.get(T_LENGTH)
        # SubIFD raw dims may be larger (full sensor); prefer the
        # largest IFD0/SubIFD width pair as raw dims.
        ao = arw_tiff.get(T_ORIENT)
        jo = jpg_tiff.get(T_ORIENT)
        jw, jh = jinfo["sof"] or (None, None)
        meta.update({"arw_dims": [aw, ah], "arw_orientation": ao,
                     "jpg_dims": [jw, jh], "jpg_orientation": jo})
        # IFD inventory + duplicate tags + indexed SubIFDs.
        for label, tiff in (("arw", arw_tiff), ("jpg", jpg_tiff)):
            meta[f"{label}_ifds"] = [
                {"name": n, "offset": tiff.ifd_offsets[n],
                 "tags": sum(1 for (i, _t) in tiff.tags
                             if i == n)}
                for n in tiff.ifd_order()]
            meta[f"{label}_subifds"] = [
                {"name": n, "offset": tiff.ifd_offsets[n],
                 "dims": [tiff.tags.get((n, T_WIDTH)),
                          tiff.tags.get((n, T_LENGTH))]}
                for n in tiff.subifd_names()]
            check(f"{label}_duplicate_tags",
                  "FAIL" if tiff.duplicates else "PASS",
                  f"duplicate tags {tiff.duplicates} (a second "
                  f"Make/Model must not hide behind the first)"
                  if tiff.duplicates else
                  "no duplicate tag in any IFD")
            declared = [v for _n, v in
                        tiff.occurrences_of(T_SUBIFDS)]
            if declared or tiff.subifd_names():
                flat = []
                for v in declared:
                    flat += v if isinstance(v, list) else [v]
                indexed = [tiff.ifd_offsets[n]
                           for n in tiff.subifd_names()]
                check(f"{label}_subifd_indexing",
                      "PASS" if flat == indexed else "FAIL",
                      f"SubIFDs tag {flat} parsed as "
                      f"{tiff.subifd_names()} at {indexed} "
                      f"(each indexed, none overwritten)")
        check("orientation_range",
              "PASS" if ao in range(1, 9) and jo in range(1, 9)
              else "FAIL",
              f"ARW {ao!r}, JPG {jo!r} (must be present, 1-8; "
              f"0/missing invalid, never defaulted)")
        check("orientation_match", "PASS" if ao == jo else "FAIL",
              f"ARW {ao!r} vs JPG {jo!r}")

        def _pos_int(v):
            return isinstance(v, int) and not isinstance(v, bool) \
                and v > 0
        dims_ok = all(_pos_int(v) for v in (aw, ah, jw, jh))
        check("arw_dims_present",
              "PASS" if _pos_int(aw) and _pos_int(ah) else "FAIL",
              f"ARW dims {aw!r}x{ah!r} (256/257 or 40962/40963 "
              f"required, positive; missing dims FAIL, aspect "
              f"never silently skipped)")
        check("jpg_dims_present",
              "PASS" if _pos_int(jw) and _pos_int(jh) else "FAIL",
              f"JPG SOF dims {jw!r}x{jh!r}")
        if dims_ok:
            oaw, oah = oriented(aw, ah, ao or 1)
            ojw, ojh = oriented(jw, jh, jo or 1)
            aspect_a, aspect_j = oaw / oah, ojw / ojh
            check("oriented_aspect_match",
                  "PASS" if abs(aspect_a - aspect_j) < 0.02 else "FAIL",
                  f"ARW oriented {oaw}x{oah} ({aspect_a:.4f}) vs "
                  f"JPG oriented {ojw}x{ojh} ({aspect_j:.4f})")
            px, py = jpg_tiff.get(T_PIXEL_X), jpg_tiff.get(T_PIXEL_Y)
            if px and py:
                check("jpg_exif_dims_vs_sof",
                      "PASS" if (px, py) == (jw, jh) else "WARN",
                      f"EXIF {px}x{py} vs SOF {jw}x{jh}")
        # strip tags required in every IFD that carries either,
        # offset/count lengths equal, positive, in-file bounds.
        # Absence of raw strip data is a FAIL, not a skipped check.
        size = arw.stat().st_size
        strip_ifds = [ifd for ifd in arw_tiff.ifd_order()
                      if (ifd, T_STRIP_OFF) in arw_tiff.tags
                      or (ifd, T_STRIP_BYTES) in arw_tiff.tags]
        if not strip_ifds:
            check("arw_strip_bounds", "FAIL",
                  "no strip offset/byte-count tags (273/279) in "
                  "any IFD: no raw data evidenced")
        strip_totals = []
        for ifd in strip_ifds:
            offs = arw_tiff.tags.get((ifd, T_STRIP_OFF))
            counts = arw_tiff.tags.get((ifd, T_STRIP_BYTES))
            if isinstance(offs, int):
                offs = [offs]
            if isinstance(counts, int):
                counts = [counts]
            if not offs or not counts:
                check("arw_strip_bounds", "FAIL",
                      f"{ifd}: strip offsets={offs!r} "
                      f"counts={counts!r} (both required)")
                continue
            if len(offs) != len(counts):
                check("arw_strip_bounds", "FAIL",
                      f"{ifd}: {len(offs)} strip offsets vs "
                      f"{len(counts)} byte counts (lengths differ)")
                continue
            # Sane strips (re-judge MED-3): offset outside the
            # TIFF header/IFD structures, per-strip byte count
            # at least MIN_STRIP_BYTES, in-file bounds. A 1-byte
            # strip at offset 0 evidences no raw data.
            def _strip_bad(o, c):
                if not isinstance(o, int) or isinstance(o, bool) \
                        or not isinstance(c, int) \
                        or isinstance(c, bool):
                    return True
                if o < 8 or c < MIN_STRIP_BYTES or o + c > size:
                    return True
                return any(o < end and start < o + c
                           for start, end
                           in arw_tiff.structure_ranges)
            bad = [(o, c) for o, c in zip(offs, counts)
                   if _strip_bad(o, c)]
            if not bad:
                strip_totals.append(sum(counts))
            check("arw_strip_bounds", "PASS" if not bad else "FAIL",
                  f"{ifd}: {len(offs)} strips, "
                  f"{sum(counts)} bytes, outside header/IFD "
                  f"structures, within {size} bytes"
                  if not bad else
                  f"{ifd}: bad strips {bad[:3]} (offset must be "
                  f">=8 and outside header/IFD structures, count "
                  f">={MIN_STRIP_BYTES}, o+c<={size})")
        if strip_ifds:
            # At least one IFD must carry a raw-plausible total
            # (thumbnail IFDs may be small; the raw IFD may not).
            pixels = aw * ah if _pos_int(aw) and _pos_int(ah) else 0
            min_total = max(8192, pixels // 256)
            best = max(strip_totals) if strip_totals else 0
            check("arw_strip_total_plausible",
                  "PASS" if best >= min_total else "FAIL",
                  f"largest IFD strip total {best} bytes "
                  f"(min {min_total} for {pixels} pixels)")
        # core EXIF compare
        core = [(T_MAKE, "Make"), (T_MODEL, "Model"),
                (T_DT_ORIG, "DateTimeOriginal"),
                (T_EXPOSURE, "ExposureTime"), (T_FNUMBER, "FNumber"),
                (T_ISO, "ISO"), (T_FOCAL, "FocalLength"),
                (T_WB, "WhiteBalance"), (T_COLORSPACE, "ColorSpace")]
        for tag, name in core:
            if name in ("Make", "Model"):
                # Identity lives in IFD0; an Exif-only Make/Model
                # must not substitute for it (cross-IFD check
                # below judges every occurrence).
                av = arw_tiff.get(tag, ifds=("IFD0",))
                jv = jpg_tiff.get(tag, ifds=("IFD0",))
            else:
                av, jv = arw_tiff.get(tag), jpg_tiff.get(tag)
            meta[name] = {"arw": av, "jpg": jv}
            # Identity tags absent (either or both) FAIL like a
            # mismatch: absence of the strongest pair evidence
            # must never WARN-exit-0 (re-judge MED-3).
            hard = name in ("Make", "Model", "DateTimeOriginal")
            if av is None and jv is None:
                check(f"core_{name}",
                      "FAIL" if hard else "WARN", "absent in both")
            elif av is None or jv is None:
                check(f"core_{name}",
                      "FAIL" if hard else "WARN",
                      f"ARW {av!r} vs JPG {jv!r} (one absent)")
            elif isinstance(av, float) and isinstance(jv, float):
                ok = abs(av - jv) <= max(1e-6, abs(av) * 0.01)
                check(f"core_{name}", "PASS" if ok else "WARN",
                      f"ARW {av} vs JPG {jv}")
            else:
                same = str(av).strip() == str(jv).strip()
                # Make/Model/DateTimeOriginal mismatch is the
                # strongest not-a-pair evidence: FAIL, not WARN.
                hard = name in ("Make", "Model", "DateTimeOriginal")
                check(f"core_{name}",
                      "PASS" if same else "FAIL" if hard else "WARN",
                      f"ARW {av!r} vs JPG {jv!r}")
        # Exact identity in BOTH files (re-judge MED-3): Model
        # exactly ILCE-7C (ILCE-7CR is a different body; no
        # substring), Make exactly Sony. Missing = FAIL.
        models = [str(t.get(T_MODEL, ifds=("IFD0",)) or "").strip()
                  for t in (arw_tiff, jpg_tiff)]
        check("model_a7c",
              "PASS" if models == ["ILCE-7C", "ILCE-7C"] else "FAIL",
              f"ARW IFD0 Model {models[0]!r}, JPG IFD0 Model "
              f"{models[1]!r} (exact ILCE-7C required, both)")
        makes = [str(t.get(T_MAKE, ifds=("IFD0",)) or "").strip()
                 for t in (arw_tiff, jpg_tiff)]
        check("make_sony",
              "PASS" if all(m.upper() == "SONY" for m in makes)
              else "FAIL",
              f"ARW IFD0 Make {makes[0]!r}, JPG IFD0 Make "
              f"{makes[1]!r} (exact Sony required, both)")
        # Cross-IFD Make/Model: IFD0 must carry both; every
        # occurrence in IFD0 / Exif / IFD1 must agree exactly.
        # A conflicting Exif Make/Model previously hid behind
        # the IFD0 value because get() returned IFD0 first.
        for label, tiff in (("arw", arw_tiff), ("jpg", jpg_tiff)):
            cross_ifds = tuple(
                n for n in tiff.ifd_order()
                if n in ("IFD0", "IFD1") or n.startswith("Exif"))
            problems, seen = [], {}
            for tag, name, want in (
                    (T_MAKE, "Make", "SONY"),
                    (T_MODEL, "Model", "ILCE-7C")):
                occ = tiff.occurrences_of(tag, ifds=cross_ifds)
                seen[name] = [(n, str(v).strip()) for n, v in occ]
                if not any(n == "IFD0" for n, _v in occ):
                    problems.append(f"{name} absent in IFD0")
                for n, v in seen[name]:
                    ok = v.upper() == want if name == "Make" \
                        else v == want
                    if not ok:
                        problems.append(
                            f"{name} in {n} is {v!r} != {want!r}")
            meta[f"{label}_make_model_by_ifd"] = seen
            check(f"{label}_make_model_cross_ifd",
                  "FAIL" if problems else "PASS",
                  "; ".join(problems) if problems else
                  f"Make/Model agree across {cross_ifds}: {seen}")
        # MakerNote both sides (raw-IFD ARW / headered JPG)
        for label, tiff in (("arw", arw_tiff), ("jpg", jpg_tiff)):
            status, detail, mn_info = makernote_status(tiff)
            meta[f"{label}_makernote"] = status
            meta[f"{label}_makernote_info"] = mn_info
            check(f"{label}_makernote",
                  "PASS" if status == "ok" else "FAIL",
                  f"{status}: {detail}")
        # ICC
        a_icc = arw_tiff.raw(T_ICC, ifds=("IFD0", "Exif"))
        j_icc = jinfo["icc"]
        meta["icc"] = {"arw_desc": icc_description(a_icc),
                       "jpg_desc": icc_description(j_icc),
                       "arw_bytes": len(a_icc) if a_icc else 0,
                       "jpg_bytes": len(j_icc) if j_icc else 0}
        jpg_cs = jpg_tiff.get(T_COLORSPACE)
        arw_cs = arw_tiff.get(T_COLORSPACE)
        meta["icc"]["jpg_colorspace"] = jpg_cs
        meta["icc"]["arw_colorspace"] = arw_cs
        if j_icc:
            ok, detail = icc_validate(j_icc)
            check("jpg_icc_present", "PASS" if ok else "FAIL",
                  detail if ok else
                  f"ICC present but structurally invalid: {detail}")
        elif jpg_cs == 1:
            # OOC Sony sRGB JPEG: ColorSpace=1 declares sRGB and
            # no embedded ICC is the normal out-of-camera shape
            # (P17B sample), so INFO, never WARN/FAIL.
            check("jpg_icc_present", "INFO",
                  "no ICC_PROFILE in OOC JPG with ColorSpace=1 "
                  "(sRGB declared in EXIF; embedded ICC not "
                  "expected out of camera)")
        elif jpg_cs == 2:
            check("jpg_icc_present", "WARN",
                  "no ICC_PROFILE in JPG with ColorSpace=2 "
                  "(Adobe RGB declared but no profile embedded)")
        else:
            check("jpg_icc_present", "WARN",
                  f"no ICC_PROFILE in JPG and ColorSpace="
                  f"{jpg_cs!r} (not sRGB=1, colour space "
                  f"unconfirmed)")
        if a_icc:
            ok, detail = icc_validate(a_icc)
            check("arw_icc_valid", "PASS" if ok else "FAIL", detail)
        else:
            check("arw_icc_valid", "INFO",
                  f"no ICC tag in ARW (ColorSpace={arw_cs!r}; "
                  f"raw colour is converter-side, absence is "
                  f"normal)")
        if a_icc and j_icc:
            same = hashlib.sha256(a_icc).hexdigest() == \
                hashlib.sha256(j_icc).hexdigest()
            check("icc_match", "PASS" if same else "WARN",
                  "identical ICC bytes" if same else
                  f"ARW {icc_description(a_icc)!r} vs JPG "
                  f"{icc_description(j_icc)!r} (may legitimately "
                  f"differ: raw vs JPEG colour space)")

    # RAW/JPG immutable: hash + size + mtime unchanged by verify
    for label, p in (("arw", arw), ("jpg", jpg)):
        st = p.stat()
        after = (sha256_file(p), st.st_size, st.st_mtime_ns)
        check(f"{label}_immutable",
              "PASS" if after == before[label] else "FAIL",
              f"sha256 {before[label][0]}")
        meta[f"{label}_sha256"] = before[label][0]
        meta[f"{label}_bytes"] = before[label][1]
    return _verdict(checks, meta)


def _verdict(checks, meta):
    statuses = {c["status"] for c in checks}
    verdict = "FAIL" if "FAIL" in statuses else \
        "WARN" if "WARN" in statuses else "PASS"
    return {"verdict": verdict, "checks": checks, "meta": meta,
            "limits": "No ARW raw decode; MakerNote authenticity "
                      "not provable by structure; synthetic "
                      "fixtures are not real ARW evidence. "
                      "INFO checks do not affect the verdict. "
                      "0/18, NO-GO, isp_sync_gate=0."}


# -- synthetic pair generator (self-check only, labelled) ---------
def _tiff_bytes(ifd0, exif):
    """Build little-endian TIFF with IFD0 + ExifIFD from tag dicts.
    Values: str / int / (num, den) rational / bytes."""
    def encode(entries, base_off):
        # returns (ifd_bytes, overflow_bytes)
        items = sorted(entries.items())
        overflow = b""
        body = struct.pack("<H", len(items))
        data_off = base_off + 2 + len(items) * 12 + 4
        for tag, val in items:
            if isinstance(val, str):
                raw, typ = val.encode() + b"\x00", 2
                cnt = len(raw)
            elif isinstance(val, bytes):
                raw, typ, cnt = val, 7, len(val)
            elif isinstance(val, tuple):
                raw, typ, cnt = struct.pack("<II", *val), 5, 1
            elif isinstance(val, int) and val > 0xFFFF:
                raw, typ, cnt = struct.pack("<I", val), 4, 1
            else:
                raw, typ, cnt = struct.pack("<H", val), 3, 1
            if len(raw) <= 4:
                field = raw.ljust(4, b"\x00")
            else:
                field = struct.pack("<I", data_off + len(overflow))
                overflow += raw + (b"\x00" if len(raw) % 2 else b"")
            body += struct.pack("<HHI", tag, typ, cnt) + field
        body += struct.pack("<I", 0)
        return body, overflow

    # Layout: header(8) IFD0 overflow0 ExifIFD overflow1 strip
    ifd0 = dict(ifd0)
    # placeholder pointer, fixed after sizes known (iterate twice)
    for _ in range(2):
        b0, o0 = encode(ifd0, 8)
        exif_off = 8 + len(b0) + len(o0)
        ifd0[T_EXIF_IFD] = exif_off
    b0, o0 = encode(ifd0, 8)
    exif_off = 8 + len(b0) + len(o0)
    b1, o1 = encode(exif, exif_off)
    return b"II*\x00" + struct.pack("<I", 8) + b0 + o0 + b1 + o1


def _sony_makernote(mn_tiff_offset, headered):
    """Structurally valid synthetic Sony MakerNote IFD.

    Mirrors the real layout: ARW form raw IFD (no header), JPG
    form 12-byte header + IFD with one extra count-0 entry
    (0x2001), overflow values starting at the entry-table end
    (overlapping the next-IFD slot), TIFF-relative offsets.
    Entries span TIFF types 1..12. Synthetic, not real.
    """
    blob = bytes((i * 37 + 11) % 256 for i in range(512))
    spec = [  # (tag, type, raw value bytes)
        (0x1003, 4, blob[:64]), (0x2000, 7, blob[64:80]),
        (0x2002, 4, struct.pack("<I", 7)),
        (0x2003, 2, b"SONY-A7C-SYNTH\x00\x00"),
        (0x2004, 9, struct.pack("<i", -3)),
        (0x2005, 3, struct.pack("<HH", 1, 2)),
        (0x2006, 1, bytes([1, 2, 3, 4, 5, 6])),
        (0x2007, 6, bytes([0xFF, 1, 2])),
        (0x2008, 8, struct.pack("<hh", -1, 2)),
        (0x2009, 5, struct.pack("<II", 1, 125)),
        (0x200A, 10, struct.pack("<ii", -1, 3)),
        (0x200B, 11, struct.pack("<f", 1.5)),
        (0x200C, 12, struct.pack("<d", 2.5)),
        (0x2010, 7, blob[80:336]),
        (0x9050, 7, blob[336:512]),
        (0x9412, 7, blob[:160]),
    ]
    if headered:
        spec.insert(2, (0x2001, 7, b""))  # real JPG count-0
    prefix = SONY_MAKERNOTE_HEADERS[0] if headered else b""
    entries_end = len(prefix) + 2 + len(spec) * 12
    body = prefix + struct.pack("<H", len(spec))
    overflow = b""
    for tag, typ, raw in spec:
        cnt = len(raw) // TYPE_SIZES[typ]
        if len(raw) <= 4:
            field = raw.ljust(4, b"\x00")
        else:
            field = struct.pack(
                "<I", mn_tiff_offset + entries_end + len(overflow))
            overflow += raw
        body += struct.pack("<HHI", tag, typ, cnt) + field
    return body + overflow


def _build_tiff(ifd0, exif_base, makernote, headered):
    """_tiff_bytes with the MakerNote form for this side.
    Iterates because MakerNote value offsets are TIFF-relative
    and depend on where the blob lands (lengths are stable, so
    this converges immediately after the first locate)."""
    exif = dict(exif_base)
    if makernote == "missing":
        return _tiff_bytes(ifd0, exif)
    if makernote == "fabricated":
        exif[T_MAKERNOTE] = b"FAKE MAKERNOTE " + b"x" * 200
        return _tiff_bytes(ifd0, exif)
    offset = 0
    for _ in range(4):
        mn = _sony_makernote(offset, headered)
        exif[T_MAKERNOTE] = mn
        tiff = _tiff_bytes(ifd0, exif)
        found = tiff.find(mn)
        if found == offset:
            return tiff
        if found < 0:
            raise ValueError("synthetic MakerNote not located")
        offset = found
    raise ValueError("synthetic MakerNote offset did not converge")


def make_synthetic_pair(directory, orientation=1,
                        makernote="sony", stem="SYNTH_PAIR"):
    """Synthetic ARW-like TIFF + JPEG. NOT a real ARW.
    ARW MakerNote is raw-IFD, JPG MakerNote headered, as real."""
    import numpy as np
    from PIL import Image, ImageCms
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    w, h = 6000, 4000
    core_exif = {T_EXPOSURE: (1, 125), T_FNUMBER: (28, 10),
                 T_ISO: 100, T_DT_ORIG: "2026:12:29 10:00:00",
                 T_FOCAL: (35, 1), T_COLORSPACE: 1, T_WB: 0,
                 T_PIXEL_X: w, T_PIXEL_Y: h}
    ifd0 = {T_WIDTH: w, T_LENGTH: h, T_MAKE: "SONY",
            T_MODEL: "ILCE-7C", T_ORIENT: orientation,
            T_DATETIME: "2026:12:29 10:00:00"}
    # Dummy strip sized to pass strip sanity for 6000x4000
    # (raw-plausible total, outside header/IFD structures);
    # iterate the build so the declared offset is exact.
    strip = bytes(131072)
    ifd0[T_STRIP_BYTES] = len(strip)
    ifd0[T_STRIP_OFF] = 0
    for _ in range(3):
        arw_bytes = _build_tiff(ifd0, core_exif, makernote,
                                headered=False)
        ifd0[T_STRIP_OFF] = len(arw_bytes)
    arw_bytes = _build_tiff(ifd0, core_exif, makernote,
                            headered=False) + strip
    arw = d / f"{stem}.ARW"
    arw.write_bytes(arw_bytes)

    # JPEG 6000x4000 would be slow/heavy; use 1200x800 with EXIF
    # pixel dims matching SOF (aspect still 3:2 like the ARW).
    jw, jh = 1200, 800
    jexif = dict(core_exif)
    jexif[T_PIXEL_X], jexif[T_PIXEL_Y] = jw, jh
    jifd0 = {T_WIDTH: jw, T_LENGTH: jh, T_MAKE: "SONY",
             T_MODEL: "ILCE-7C", T_ORIENT: orientation,
             T_DATETIME: "2026:12:29 10:00:00"}
    tiff = _build_tiff(jifd0, jexif, makernote, headered=True)
    icc = ImageCms.ImageCmsProfile(
        ImageCms.createProfile("sRGB")).tobytes()
    buf = io.BytesIO()
    arr = np.zeros((jh, jw, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, jw, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(0, 255, jh, dtype=np.uint8)[:, None]
    Image.fromarray(arr).save(buf, "JPEG", quality=92,
                              icc_profile=icc)
    jpeg = buf.getvalue()
    app1 = b"Exif\x00\x00" + tiff
    seg = b"\xff\xe1" + struct.pack(">H", len(app1) + 2) + app1
    jpg = d / f"{stem}.JPG"
    jpg.write_bytes(jpeg[:2] + seg + jpeg[2:])
    return arw, jpg


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Verify a real Sony A7C .ARW + .JPG pair "
                    "(read-only; 0/18, NO-GO, isp_sync_gate=0).")
    parser.add_argument("arw", nargs="?", help="PAIR.ARW")
    parser.add_argument("jpg", nargs="?", help="PAIR.JPG")
    parser.add_argument("--strict", action="store_true",
                        help="WARN verdict also exits 1")
    parser.add_argument("--expected-sha256", metavar="MANIFEST",
                        help="sha256sum manifest naming both files")
    parser.add_argument("--make-synthetic", metavar="DIR",
                        help="write a synthetic pair to DIR")
    parser.add_argument("--orientation", type=int, default=1,
                        help="synthetic orientation (default 1)")
    parser.add_argument("--makernote", default="sony",
                        choices=("sony", "missing", "fabricated"),
                        help="synthetic MakerNote kind")
    args = parser.parse_args(argv)
    if args.make_synthetic:
        arw, jpg = make_synthetic_pair(args.make_synthetic,
                                       args.orientation,
                                       args.makernote)
        print(json.dumps({"synthetic_arw_like": str(arw),
                          "synthetic_jpg": str(jpg),
                          "warning": "synthetic, not real ARW"},
                         indent=2))
        return 0
    if not args.arw or not args.jpg:
        parser.error("PAIR.ARW and PAIR.JPG required "
                     "(or --make-synthetic DIR)")
    expected = None
    if args.expected_sha256:
        man = Path(args.expected_sha256)
        expected = {}
        for ln in man.read_text().splitlines():
            if ln.strip():
                parts = ln.split(None, 1)
                if len(parts) != 2:
                    parser.error(f"bad manifest line: {ln!r}")
                h, name = parts
                expected[Path(name.strip().lstrip("*")).name] = \
                    h.strip()
    result = verify_pair(args.arw, args.jpg, expected)
    print(json.dumps(result, indent=2, ensure_ascii=False,
                     default=str))
    if result["verdict"] == "FAIL":
        return 1
    if result["verdict"] == "WARN" and args.strict:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
