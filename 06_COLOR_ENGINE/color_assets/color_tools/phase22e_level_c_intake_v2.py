#!/usr/bin/env python3
"""
Phase 22E.4 — Level C Intake v2 (100% compliant with LEVEL_C_CONTRACT_V2.md).

Resolves Audit Blockers B1, B2, B4, B5 (Final B5 + B2/B3 + C1/C2 Isolation Patch):
- Mandatory 12-column mapping CSV (no auto-pairing, blank *_id disables that measurement).
- Emits `schema = "phase22c-manifest-v2"` with dynamic `variants`, `relative_path` only
  (zero absolute/user-home paths), real byte metadata (SHA-256, ICC, EXIF orientation,
  width, height, bit_depth), and explicit `reference_mode` (C1 or C2).
- B5 strict ROI validation in official mode (`demo_placeholder_rois=False`, default):
  missing `--rois-json` fails closed; validates all 8 error classes (missing, empty,
  out-of-bounds, inverted order, scene_id mismatch, reference image dims / <1px box
  mismatch, missing/extra ROI keys or box length != 4, NaN/Infinity/wrong types).
- Opt-in `--demo-placeholder-rois` is isolated from official acceptance with
  `demo_mode=true`, `acceptance_eligible=false`, `final_verdict=DEMO_ONLY_INVALID_FOR_ACCEPTANCE`.
- B2/B3 label propagation & C1/C2 isolation: enforces `RELATIVE_TO_BASELINE_ONLY`
  and `verdict_cap=RELATIVE_TO_BASELINE_ONLY_DIAGNOSTIC` for C2, and rejects mixed C1/C2 runs.
- Fail-closed on: empty input/mapping, nested out_dir inside input_dir, absolute paths,
  corrupt/unreadable JPEG, orientation mismatch vs expected_orientation, or any
  width/height/bit_depth/orientation/ICC/color_space mismatch within scene_id + look.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import re
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image, ImageCms

REQUIRED_MAPPING_COLS = [
    "file_name",
    "scene_id",
    "split_or_mode",
    "look",
    "variant",
    "role",
    "reference_file",
    "awb_sequence_id",
    "lens_pair_id",
    "noise_pair_id",
    "expected_orientation",
    "notes",
]

VALID_REFERENCE_MODES = ("C1_SAME_SHOT_RAW_TARGET", "C2_RELATIVE_TO_BASELINE_ONLY")
C2_BADGE = "RELATIVE_TO_BASELINE_ONLY"
C1_BADGE = "SAME_SHOT_RAW_TARGET"
C2_VERDICT_CAP = "RELATIVE_TO_BASELINE_ONLY_DIAGNOSTIC"
C1_VERDICT_CAP = "C1_DIAGNOSTIC_NO_GO_DEPLOYMENT"
C1_FINAL_VERDICT = "C1_SCORED_PENDING_INDEPENDENT_QA"
DEMO_VERDICT = "DEMO_ONLY_INVALID_FOR_ACCEPTANCE"
DEMO_ROI_STATUS = "DEMO_ONLY_PLACEHOLDER_INVALID_FOR_ACCEPTANCE"
ROI_MANIFEST_SCHEMA = "phase22e-roi-manifest-v2"
REQUIRED_APPROVAL_STATUS = "APPROVED_HUMAN_VERIFIED"
FORBIDDEN_ROI_SOURCES = frozenset({"demo_placeholder", "auto_generated", "placeholder", "unknown", ""})
LOCALIZED_ROI_CATEGORIES = frozenset({"face_skin", "eyes_hair", "white_dress"})
MAX_LOCALIZED_ROI_AREA = 0.60
NON_APPLICABLE_STATUSES = frozenset({"NOT_APPLICABLE", "INSUFFICIENT_DATA"})
SEMANTIC_VALIDATION_LIMITATION = (
    "Automated coordinate and provenance validation CANNOT prove semantic object identity on its own; "
    "human visual overlay verification is mandatory."
)
VALID_SPLITS = ("field_diagnostic", "tuning", "holdout")
VALID_LOOKS = ("CLEAR", "FL")
VALID_ROLES = ("reference", "baseline", "candidate")
ROI_CATEGORIES = (
    "face_skin",
    "eyes_hair",
    "white_dress",
    "greenery_pine_forest",
    "sky",
    "backlight",
    "highlight",
    "shadow",
)
SONY_DRO_MAP: dict[int, str] = {
    0: "Off", 1: "Standard", 2: "Advanced Auto", 3: "Auto",
    8: "Lv1", 9: "Lv2", 10: "Lv3", 11: "Lv4", 12: "Lv5", 16: "HDR Auto",
}
EXIF_WB_MAP: dict[int, str] = {0: "Auto (AWB)", 1: "Manual"}


class ContractError(ValueError):
    """Fail-closed contract violation."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def assert_relative_token(raw: str, field_name: str, row_idx: int) -> str:
    val = (raw or "").strip()
    if not val:
        raise ContractError(f"Row {row_idx}: {field_name} is required and cannot be empty")
    if (
        re.match(r"^[A-Za-z]:[\\/]", val)
        or val.startswith(("/", "\\", "~"))
        or "://" in val
        or ".." in Path(val).parts
    ):
        raise ContractError(f"Row {row_idx}: {field_name} must be a clean relative path (got {val!r})")
    return val.replace("\\", "/")


def assert_out_dir_isolated(input_dir: Path, out_dir: Path) -> None:
    in_r = input_dir.resolve()
    out_r = out_dir.resolve()
    if out_r == in_r or in_r in out_r.parents:
        raise ContractError(
            f"out-dir must not equal or be nested inside input-dir (input={in_r.name}, out={out_r.name})"
        )


def _infer_color_space(icc_desc: str, icc_bytes: bytes | None) -> str:
    low = (icc_desc or "").lower()
    if "display p3" in low or "p3" in low:
        return "Display P3"
    if "adobe rgb" in low or "adobergb" in low:
        return "Adobe RGB"
    if "prophoto" in low:
        return "ProPhoto RGB"
    return "sRGB"


def _icc_info(icc_bytes: bytes | None) -> tuple[bool, str, str, str]:
    if not icc_bytes:
        return False, "None", "", "sRGB"
    icc_sha = hashlib.sha256(icc_bytes).hexdigest()
    try:
        prof = ImageCms.ImageCmsProfile(ImageCms.core.profile_frombytes(icc_bytes))
        desc = ImageCms.getProfileDescription(prof).strip() or "sRGB IEC61966-2.1"
    except Exception:
        desc = "Embedded ICC"
    return True, desc, icc_sha, _infer_color_space(desc, icc_bytes)


def _format_wb_shift(ab: float | None, gm: float | None) -> str:
    if ab is None or gm is None:
        return ""
    def _ax(v: float, pos: str, neg: str) -> str:
        if abs(v) < 1e-6:
            return "0"
        p = pos if v > 0 else neg
        a = abs(v)
        return f"{p}{int(round(a))}" if abs(a - round(a)) < 1e-6 else f"{p}{a:g}"
    return f"{_ax(ab, 'A', 'B')} / {_ax(gm, 'M', 'G')}"


def classify_lens_group(lens_model: str) -> str:
    low = (lens_model or "").lower()
    if "28-75" in low or "a063" in low or "tamron" in low:
        return "Tamron_28-75_G2"
    if "85" in low and ("evo" in low or "viltrox" in low or "85mm" in low):
        return "85mm_EVO"
    return "Other_Lens"


def inspect_image_strict(img_path: Path, display_rel: str) -> dict[str, Any]:
    """Fail-closed inspection of stored bytes (no auto-orient, no resize, read-only)."""
    if not img_path.is_file():
        raise ContractError(f"Missing image file: {display_rel}")
    try:
        digest = sha256_file(img_path)
        with Image.open(img_path) as im:
            im.load()  # Force full decode to catch truncated/corrupt JPEGs fail-closed
            w, h = im.size
            mode = im.mode
            if mode not in ("RGB", "RGBA", "L", "I;16", "RGB;16"):
                raise ContractError(f"Unsupported pixel mode {mode!r} in {display_rel}")
            bit_depth = 16 if "16" in mode else 8
            icc_present, icc_desc, icc_sha, color_space = _icc_info(im.info.get("icc_profile"))

            ex = im.getexif()
            orientation = int(ex.get(0x0112, 1))
            camera_model = str(ex.get(0x0110, "")).strip()
            ifd = ex.get_ifd(0x8769)
            lens_model = str(ifd.get(0xA434, "")).strip()
            iso_v = ifd.get(0x8827)
            if isinstance(iso_v, (tuple, list)) and iso_v:
                iso_v = iso_v[0]
            wb_v = ifd.get(0xA403)
            wb_mode = EXIF_WB_MAP.get(int(wb_v), str(wb_v)) if wb_v is not None else ""

            creative_style = ""
            dro = ""
            wb_ab = wb_gm = None
            wb_source = ""
            mn = ifd.get(0x927C)
            raw_exif = im.info.get("exif", b"")
            if mn and mn.startswith(b"SONY DSC \x00\x00\x00") and raw_exif:
                tiff = raw_exif[6:] if raw_exif.startswith(b"Exif\x00\x00") else raw_exif
                n_ent = struct.unpack_from("<H", mn, 12)[0]
                ab_2014 = gm_2014 = None
                for i in range(n_ent):
                    pos = 14 + i * 12
                    if pos + 12 > len(mn):
                        break
                    tag, typ, cnt, val = struct.unpack_from("<HHII", mn, pos)
                    if tag == 0xB020 and cnt <= 32 and val + cnt <= len(tiff):
                        creative_style = tiff[val : val + cnt].rstrip(b"\x00").decode("ascii", errors="replace").strip()
                    elif tag == 0xB04F and typ == 4 and cnt == 1:
                        dro = SONY_DRO_MAP.get(int(val), f"Code_{val}")
                    elif tag == 0x2014 and typ == 9 and cnt == 2 and val + 8 <= len(tiff):
                        ab_2014, gm_2014 = struct.unpack_from("<ii", tiff, val)
                    elif tag == 0x2026 and typ == 9 and cnt == 2 and val + 8 <= len(tiff):
                        ab_p, gm_p = struct.unpack_from("<ii", tiff, val)
                        wb_ab, wb_gm = round(ab_p / 1000.0, 2), round(gm_p / 1000.0, 2)
                        wb_source = "Sony_MakerNote_0x2026"
                if wb_ab is None and ab_2014 is not None:
                    wb_ab, wb_gm = float(ab_2014), float(gm_2014)
                    wb_source = "Sony_MakerNote_0x2014"
    except ContractError:
        raise
    except Exception as exc:
        raise ContractError(f"Corrupt or unreadable image {display_rel}: {exc}") from exc

    return {
        "file_name": display_rel,
        "sha256": digest,
        "width": int(w),
        "height": int(h),
        "bit_depth": int(bit_depth),
        "exif_orientation": int(orientation),
        "icc_profile": icc_desc,
        "icc_present": bool(icc_present),
        "icc_sha256": icc_sha,
        "color_space": color_space,
        "camera_model": camera_model,
        "lens_model": lens_model,
        "lens_group": classify_lens_group(lens_model),
        "iso": str(iso_v) if iso_v is not None else "",
        "white_balance": wb_mode,
        "wb_shift_ab_gm": _format_wb_shift(wb_ab, wb_gm),
        "wb_shift_source": wb_source,
        "creative_style": creative_style,
        "dro": dro,
    }


def _demo_only_placeholder_rois() -> dict[str, Any]:
    return {k: (None if k == "sky" else [0.1, 0.1, 0.9, 0.9]) for k in ROI_CATEGORIES}


def _reject_json_constant(token: str) -> Any:
    raise ContractError(f"ROI JSON contains forbidden non-finite constant {token!r}")


def _is_finite_real(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


def _is_pos_int(val: Any) -> bool:
    return isinstance(val, int) and not isinstance(val, bool) and val > 0


def _validate_meta_dims(
    meta: Any,
    expected_scene_ids: set[str],
    scene_ref_dims: dict[str, list[tuple[int, int]]],
    scene_ref_shas: dict[str, set[str]],
) -> None:
    if not isinstance(meta, dict):
        raise ContractError("ROI JSON '_meta' must be an object")

    # Optional shorthand top-level width/height applied to all scenes
    if "width" in meta or "height" in meta:
        if not (_is_pos_int(meta.get("width")) and _is_pos_int(meta.get("height"))):
            raise ContractError("ROI JSON '_meta.width'/'_meta.height' must be positive integers")
        mw, mh = int(meta["width"]), int(meta["height"])
        for sid in sorted(expected_scene_ids):
            for rw, rh in scene_ref_dims[sid]:
                if (mw, mh) != (rw, rh):
                    raise ContractError(
                        f"ROI reference image mismatch for {sid}: _meta={mw}x{mh} != actual={rw}x{rh}"
                    )

    if "stored_dims" in meta:
        sd = meta["stored_dims"]
        if not isinstance(sd, dict) or not sd:
            raise ContractError("ROI JSON '_meta.stored_dims' must be a non-empty object")
        extra_meta = sorted(set(sd.keys()) - expected_scene_ids)
        if extra_meta:
            raise ContractError(f"ROI JSON '_meta.stored_dims' contains unknown scene_id(s): {extra_meta}")
        for sid, dim_val in sorted(sd.items()):
            if isinstance(dim_val, dict):
                mw, mh = dim_val.get("width"), dim_val.get("height")
            elif isinstance(dim_val, list) and len(dim_val) == 2:
                mw, mh = dim_val[0], dim_val[1]
            else:
                raise ContractError(f"ROI JSON '_meta.stored_dims[{sid!r}]' must be {{width, height}} or [w, h]")
            if not (_is_pos_int(mw) and _is_pos_int(mh)):
                raise ContractError(f"ROI JSON '_meta.stored_dims[{sid!r}]' width/height must be positive integers")
            for rw, rh in scene_ref_dims[sid]:
                if (int(mw), int(mh)) != (rw, rh):
                    raise ContractError(
                        f"ROI reference image mismatch for {sid}: _meta.stored_dims={mw}x{mh} != actual={rw}x{rh}"
                    )

    if "reference_sha256" in meta:
        rs = meta["reference_sha256"]
        if not isinstance(rs, dict) or not rs:
            raise ContractError("ROI JSON '_meta.reference_sha256' must be a non-empty object")
        extra_sha = sorted(set(rs.keys()) - expected_scene_ids)
        if extra_sha:
            raise ContractError(f"ROI JSON '_meta.reference_sha256' contains unknown scene_id(s): {extra_sha}")
        for sid, expected_sha in sorted(rs.items()):
            if not isinstance(expected_sha, str) or expected_sha not in scene_ref_shas[sid]:
                raise ContractError(
                    f"ROI reference image SHA-256 mismatch for {sid}: _meta={expected_sha!r}"
                )


def _is_placeholder_box(coords: tuple[float, float, float, float]) -> bool:
    return all(abs(a - b) <= 1e-9 for a, b in zip(coords, (0.1, 0.1, 0.9, 0.9)))


def _validate_provenance_strict(provenance: Any) -> dict[str, Any]:
    if not isinstance(provenance, dict) or not provenance:
        raise ContractError(
            "ROI_CLASSIFICATION=INVALID: missing or non-object 'provenance' block (bare ROI dicts rejected)"
        )
    source = provenance.get("source")
    if not isinstance(source, str):
        raise ContractError("ROI_CLASSIFICATION=INVALID: 'provenance.source' must be a non-empty string")
    src_norm = source.strip().lower()
    if (
        src_norm in FORBIDDEN_ROI_SOURCES
        or "placeholder" in src_norm
        or "auto_generated" in src_norm
        or "auto-generated" in src_norm
    ):
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: forbidden ROI provenance.source {source!r}"
        )
    approval = provenance.get("approval_status")
    if approval != REQUIRED_APPROVAL_STATUS:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: provenance.approval_status must be {REQUIRED_APPROVAL_STATUS!r} "
            f"(got {approval!r})"
        )
    return dict(provenance)


def _validate_scene_ref_binding(
    sid: str,
    scene_entry: dict[str, Any],
    scene_ref_dims: dict[str, list[tuple[int, int]]],
    scene_ref_shas: dict[str, set[str]],
) -> tuple[str, list[int]]:
    if "semantic_verified" not in scene_entry:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} missing required 'semantic_verified' boolean"
        )
    if scene_entry["semantic_verified"] is not True:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} semantic_verified must be boolean True "
            f"(got {scene_entry['semantic_verified']!r})"
        )

    if "reference_sha256" not in scene_entry:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} missing required 'reference_sha256'"
        )
    ref_sha = scene_entry["reference_sha256"]
    if not isinstance(ref_sha, str) or not ref_sha.strip() or ref_sha not in scene_ref_shas[sid]:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} reference_sha256 mismatch (got {ref_sha!r})"
        )

    if "stored_dims" not in scene_entry:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} missing required 'stored_dims'"
        )
    dim_val = scene_entry["stored_dims"]
    if isinstance(dim_val, dict):
        mw, mh = dim_val.get("width"), dim_val.get("height")
    elif isinstance(dim_val, list) and len(dim_val) == 2:
        mw, mh = dim_val[0], dim_val[1]
    else:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} stored_dims must be [w, h] or {{width, height}}"
        )
    if not (_is_pos_int(mw) and _is_pos_int(mh)):
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: scene {sid} stored_dims width/height must be positive integers"
        )
    for rw, rh in scene_ref_dims[sid]:
        if (int(mw), int(mh)) != (rw, rh):
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: ROI reference image mismatch for {sid}: "
                f"stored_dims={mw}x{mh} != actual={rw}x{rh}"
            )
    return ref_sha, [int(mw), int(mh)]


def load_and_validate_rois_strict(
    rois_json: Path,
    expected_scene_ids: set[str],
    scene_ref_dims: dict[str, list[tuple[int, int]]],
    scene_ref_shas: dict[str, set[str]],
    *,
    return_details: bool = False,
) -> Any:
    """Fail-closed P0-02/B5 validator: schema, provenance, duplicate/placeholder, 3-state completeness.

    NOTE: Automated coordinate and provenance validation CANNOT prove semantic object identity
    on its own; human visual overlay verification is mandatory.
    """
    if not rois_json.is_file():
        raise ContractError(f"ROI_CLASSIFICATION=INVALID: rois-json not found: {rois_json.name}")
    try:
        raw_text = rois_json.read_text(encoding="utf-8")
        payload = json.loads(raw_text, parse_constant=_reject_json_constant)
    except ContractError:
        raise
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ContractError(f"ROI_CLASSIFICATION=INVALID: Invalid ROI JSON ({rois_json.name}): {exc}") from exc

    if not isinstance(payload, dict) or not payload:
        raise ContractError(
            "ROI_CLASSIFICATION=INVALID: ROI JSON must be a non-empty structured manifest object (empty ROI rejected)"
        )

    if "_meta" in payload:
        _validate_meta_dims(payload.get("_meta"), expected_scene_ids, scene_ref_dims, scene_ref_shas)

    # Reject bare scene dicts lacking structured manifest schema/provenance
    if payload.get("roi_schema") != ROI_MANIFEST_SCHEMA:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: ROI manifest must declare roi_schema={ROI_MANIFEST_SCHEMA!r} "
            f"(got {payload.get('roi_schema')!r}; bare ROI dicts rejected)"
        )
    provenance = _validate_provenance_strict(payload.get("provenance"))

    scene_payload = payload.get("scenes")
    if not isinstance(scene_payload, dict) or not scene_payload:
        raise ContractError(
            "ROI_CLASSIFICATION=INVALID: ROI manifest 'scenes' must be a non-empty object (empty ROI rejected)"
        )

    provided_scene_ids = set(scene_payload.keys())
    missing_sids = sorted(expected_scene_ids - provided_scene_ids)
    extra_sids = sorted(provided_scene_ids - expected_scene_ids)
    if missing_sids or extra_sids:
        raise ContractError(
            f"ROI_CLASSIFICATION=INVALID: ROI scene_id mismatch (missing={missing_sids}, extra={extra_sids})"
        )

    validated: dict[str, dict[str, Any]] = {}
    scene_reports: dict[str, dict[str, Any]] = {}
    for sid in sorted(expected_scene_ids):
        scene_entry = scene_payload[sid]
        if not isinstance(scene_entry, dict) or not scene_entry:
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: scene {sid} entry must be a non-empty object"
            )
        ref_sha, stored_dims = _validate_scene_ref_binding(
            sid, scene_entry, scene_ref_dims, scene_ref_shas
        )
        rois = scene_entry.get("rois")
        if not isinstance(rois, dict) or not rois:
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: scene {sid} 'rois' must be a non-empty object (empty ROI rejected)"
            )
        missing_keys = sorted(set(ROI_CATEGORIES) - set(rois.keys()))
        extra_keys = sorted(set(rois.keys()) - set(ROI_CATEGORIES))
        if missing_keys or extra_keys:
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: scene {sid} ROI keys must be exactly {ROI_CATEGORIES} "
                f"(missing={missing_keys}, extra={extra_keys})"
            )

        clean_rois: dict[str, Any] = {}
        report_cats: dict[str, dict[str, Any]] = {}
        valid_categories: list[str] = []
        seen_boxes: dict[tuple[float, float, float, float], list[str]] = defaultdict(list)

        for key in ROI_CATEGORIES:
            box = rois[key]
            if box is None:
                clean_rois[key] = None
                report_cats[key] = {"status": "NULL_UNSPECIFIED", "box": None}
                continue
            if isinstance(box, dict):
                st = box.get("status")
                reason = box.get("reason")
                if st not in NON_APPLICABLE_STATUSES:
                    raise ContractError(
                        f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key} object status must be one of "
                        f"{sorted(NON_APPLICABLE_STATUSES)} (got {st!r})"
                    )
                if not isinstance(reason, str) or not reason.strip():
                    raise ContractError(
                        f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key} ({st}) requires a non-empty 'reason' string"
                    )
                clean_rois[key] = None
                report_cats[key] = {"status": st, "reason": reason.strip(), "box": None}
                continue
            if not isinstance(box, list):
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: ROI box must be a 4-element numeric list, "
                    f"null, or NOT_APPLICABLE/INSUFFICIENT_DATA object (got {type(box).__name__})"
                )
            if len(box) != 4:
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: ROI box must have length 4 [x0,y0,x1,y1] "
                    f"(got length {len(box)})"
                )
            for idx_c, coord in enumerate(box):
                if not _is_finite_real(coord):
                    raise ContractError(
                        f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}[{idx_c}]: ROI coordinate must be a finite "
                        f"number (got {coord!r}, type={type(coord).__name__})"
                    )
            x0, y0, x1, y1 = (float(c) for c in box)
            if not (0.0 <= x0 <= 1.0 and 0.0 <= y0 <= 1.0 and 0.0 <= x1 <= 1.0 and 0.0 <= y1 <= 1.0):
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: out-of-bounds ROI {box!r}; "
                    "coordinates must lie in [0.0, 1.0]"
                )
            if not (x0 < x1 and y0 < y1):
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: inverted/zero-area ROI {box!r}; "
                    "require x0 < x1 and y0 < y1"
                )
            if _is_placeholder_box((x0, y0, x1, y1)):
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: forbidden placeholder box [0.1, 0.1, 0.9, 0.9]"
                )
            area = (x1 - x0) * (y1 - y0)
            if key in LOCALIZED_ROI_CATEGORIES and area >= MAX_LOCALIZED_ROI_AREA:
                raise ContractError(
                    f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: localized target area={area:.3f} >= "
                    f"{MAX_LOCALIZED_ROI_AREA:.2f} (suspicious oversized placeholder box)"
                )
            for rw, rh in scene_ref_dims[sid]:
                px_w = (x1 - x0) * rw
                px_h = (y1 - y0) * rh
                if px_w < 1.0 or px_h < 1.0:
                    raise ContractError(
                        f"ROI_CLASSIFICATION=INVALID: Scene {sid}.{key}: ROI box {box!r} maps to < 1 px "
                        f"({px_w:.3f}x{px_h:.3f}px) on reference image {rw}x{rh}"
                    )
            norm_key = (round(x0, 6), round(y0, 6), round(x1, 6), round(y1, 6))
            seen_boxes[norm_key].append(key)
            clean_rois[key] = [x0, y0, x1, y1]
            report_cats[key] = {"status": "MEASURED_BOX", "box": [x0, y0, x1, y1], "area_frac": round(area, 6)}
            valid_categories.append(key)

        dup_groups = [cats for cats in seen_boxes.values() if len(cats) >= 2]
        if dup_groups:
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: Scene {sid}: identical ROI coordinates shared across distinct "
                f"semantic categories {dup_groups}"
            )
        if len(valid_categories) == 0:
            raise ContractError(
                f"ROI_CLASSIFICATION=INVALID: Scene {sid}: empty ROI set (all 8 ROI fields are null/non-applicable)"
            )
        if len(valid_categories) < 2:
            raise ContractError(
                f"ROI_CLASSIFICATION=INCONCLUSIVE: Scene {sid}: insufficient ROI coverage "
                f"(only {len(valid_categories)} valid box: {valid_categories}; require >= 2 valid non-null ROIs)"
            )
        if "highlight" not in valid_categories and "shadow" not in valid_categories:
            raise ContractError(
                f"ROI_CLASSIFICATION=INCONCLUSIVE: Scene {sid}: missing both 'highlight' and 'shadow' "
                "tonal anchors (at least one tonal ROI required)"
            )

        validated[sid] = clean_rois
        scene_reports[sid] = {
            "reference_sha256": ref_sha,
            "stored_dims": stored_dims,
            "semantic_verified": True,
            "valid_box_count": len(valid_categories),
            "categories": report_cats,
            "classification": "PASS",
        }

    if return_details:
        return validated, {
            "roi_schema": ROI_MANIFEST_SCHEMA,
            "provenance": provenance,
            "overall_classification": "PASS",
            "semantic_limitation_notice": SEMANTIC_VALIDATION_LIMITATION,
            "scenes": scene_reports,
        }
    return validated


def run_intake_v2(
    input_dir: Path,
    mapping_csv: Path,
    out_dir: Path,
    reference_mode: str,
    rois_json: Path | None = None,
    evidence_level: str = "C",
    is_synthetic_selftest: bool = False,
    demo_placeholder_rois: bool = False,
) -> dict[str, Any]:
    if reference_mode not in VALID_REFERENCE_MODES:
        raise ContractError(f"Invalid reference_mode {reference_mode!r}; expected {VALID_REFERENCE_MODES}")
    if rois_json is None and not demo_placeholder_rois:
        raise ContractError(
            "Missing --rois-json in official mode (fail-closed B5). "
            "Auto-generating placeholder ROIs [0.1, 0.1, 0.9, 0.9] is forbidden; "
            "supply explicit stored-frame ROIs or opt into --demo-placeholder-rois for non-acceptance demo only."
        )
    if rois_json is not None and demo_placeholder_rois:
        raise ContractError(
            "Cannot combine --rois-json with --demo-placeholder-rois; keep official and demo modes separate."
        )
    if not input_dir.is_dir():
        raise ContractError(f"input-dir does not exist: {input_dir.name}")
    assert_out_dir_isolated(input_dir, out_dir)
    if not mapping_csv.is_file():
        raise ContractError(f"mapping CSV not found: {mapping_csv.name}")

    # Fail-closed if input_dir has zero image files at all
    any_files = [p for p in input_dir.rglob("*") if p.is_file()]
    if not any_files:
        raise ContractError("input-dir is empty (zero files found); fail-closed")

    with mapping_csv.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != REQUIRED_MAPPING_COLS:
            raise ContractError(
                f"Mapping CSV columns mismatch.\nExpected: {REQUIRED_MAPPING_COLS}\nGot:      {reader.fieldnames}"
            )
        rows = list(reader)
    if not rows:
        raise ContractError("Mapping CSV contains zero data rows; fail-closed")

    out_dir.mkdir(parents=True, exist_ok=True)
    # Cache inspected byte metadata per unique file_name
    inspected: dict[str, dict[str, Any]] = {}
    parsed_rows: list[dict[str, Any]] = []

    awb_sequences: dict[str, list[str]] = defaultdict(list)
    lens_pairs: dict[str, list[str]] = defaultdict(list)
    noise_pairs: dict[str, list[str]] = defaultdict(list)

    for idx, r in enumerate(rows, start=2):
        fn = assert_relative_token(r["file_name"], "file_name", idx)
        sid = (r["scene_id"] or "").strip()
        split = (r["split_or_mode"] or "").strip()
        look = (r["look"] or "").strip()
        variant = (r["variant"] or "").strip()
        role = (r["role"] or "").strip()
        ref_raw = (r["reference_file"] or "").strip()
        awb_id = (r["awb_sequence_id"] or "").strip()
        lens_id = (r["lens_pair_id"] or "").strip()
        noise_id = (r["noise_pair_id"] or "").strip()
        exp_ori_raw = (r["expected_orientation"] or "").strip()
        notes = (r["notes"] or "").strip()

        if split not in VALID_SPLITS:
            raise ContractError(f"Row {idx}: invalid split_or_mode {split!r}")
        if look not in VALID_LOOKS:
            raise ContractError(f"Row {idx}: invalid look {look!r}")
        if role not in VALID_ROLES:
            raise ContractError(f"Row {idx}: invalid role {role!r}")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", variant):
            raise ContractError(f"Row {idx}: invalid variant {variant!r}")
        if role != "reference" and variant == "reference":
            raise ContractError(f"Row {idx}: non-reference row cannot use variant='reference'")
        try:
            exp_ori = int(exp_ori_raw)
            if exp_ori not in (1, 2, 3, 4, 5, 6, 7, 8):
                raise ValueError
        except ValueError:
            raise ContractError(f"Row {idx}: invalid expected_orientation {exp_ori_raw!r}")

        ref_fn = assert_relative_token(ref_raw, "reference_file", idx) if ref_raw else ""
        if role in ("baseline", "candidate") and not ref_fn:
            raise ContractError(f"Row {idx}: reference_file is required for role={role}")

        full_p = (input_dir / fn).resolve()
        if input_dir.resolve() not in full_p.parents:
            raise ContractError(f"Row {idx}: file_name escapes input-dir: {fn}")
        if fn not in inspected:
            inspected[fn] = inspect_image_strict(full_p, fn)
        meta = inspected[fn]
        if meta["exif_orientation"] != exp_ori:
            raise ContractError(
                f"Row {idx} ({fn}): EXIF orientation mismatch (expected={exp_ori}, actual={meta['exif_orientation']})"
            )

        if awb_id:
            if fn not in awb_sequences[awb_id]:
                awb_sequences[awb_id].append(fn)
        if lens_id:
            if fn not in lens_pairs[lens_id]:
                lens_pairs[lens_id].append(fn)
        if noise_id:
            if fn not in noise_pairs[noise_id]:
                noise_pairs[noise_id].append(fn)

        parsed_rows.append({
            "row_idx": idx, "file_name": fn, "scene_id": sid, "split": split,
            "look": look, "variant": variant, "role": role, "reference_file": ref_fn,
            "awb_sequence_id": awb_id, "lens_pair_id": lens_id, "noise_pair_id": noise_id,
            "expected_orientation": exp_ori, "notes": notes,
        })

    # Validate explicit group cardinalities fail-closed
    for lid, flist in lens_pairs.items():
        if len(flist) != 2:
            raise ContractError(f"lens_pair_id={lid!r} must declare exactly 2 files (got {len(flist)}: {flist})")
    for nid, flist in noise_pairs.items():
        if len(flist) != 2:
            raise ContractError(f"noise_pair_id={nid!r} must declare exactly 2 files (got {len(flist)}: {flist})")
    for aid, flist in awb_sequences.items():
        if len(flist) < 2:
            raise ContractError(f"awb_sequence_id={aid!r} must declare at least 2 files (got {len(flist)})")

    # Build manifest v2 structure grouped by scene_id -> look
    def _make_manifest_entry(fn: str) -> dict[str, Any]:
        m = inspected[fn]
        rel = os.path.relpath((input_dir / fn).resolve(), out_dir.resolve()).replace("\\", "/")
        if re.match(r"^[A-Za-z]:[\\/]", rel) or rel.startswith(("/", "\\")):
            raise ContractError(f"Cannot form relative_path from out-dir to input-dir for {fn}; place out-dir on same drive")
        return {
            "relative_path": rel,
            "sha256": m["sha256"],
            "icc_profile": m["icc_profile"],
            "icc_present": m["icc_present"],
            "icc_sha256": m["icc_sha256"],
            "color_space": m["color_space"],
            "exif_orientation": m["exif_orientation"],
            "width": m["width"],
            "height": m["height"],
            "bit_depth": m["bit_depth"],
        }

    scenes_map: dict[str, dict[str, Any]] = {}
    look_groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for pr in parsed_rows:
        sid = pr["scene_id"]
        if sid not in scenes_map:
            scenes_map[sid] = {"scene_id": sid, "split": pr["split"], "looks": {}}
        elif scenes_map[sid]["split"] != pr["split"]:
            raise ContractError(f"Scene {sid}: inconsistent split_or_mode")
        look_groups[(sid, pr["look"])].append(pr)

    scene_ref_dims: dict[str, list[tuple[int, int]]] = defaultdict(list)
    scene_ref_shas: dict[str, set[str]] = defaultdict(set)

    for (sid, look), grp in look_groups.items():
        ref_rows = [r for r in grp if r["role"] == "reference"]
        base_rows = [r for r in grp if r["role"] == "baseline"]
        var_rows = [r for r in grp if r["role"] in ("baseline", "candidate")]
        if not var_rows:
            raise ContractError(f"{sid}/{look}: at least one baseline/candidate variant row required")

        if reference_mode == "C1_SAME_SHOT_RAW_TARGET":
            if len(ref_rows) != 1:
                raise ContractError(
                    f"{sid}/{look}: C1/C2 isolation violation — C1 mode requires exactly 1 role=reference row (got {len(ref_rows)})"
                )
            ref_fn = ref_rows[0]["file_name"]
            ref_meta = inspected[ref_fn]
            for vr in var_rows:
                if vr["reference_file"] != ref_fn:
                    raise ContractError(f"{sid}/{look} ({vr['variant']}): reference_file={vr['reference_file']!r} != {ref_fn!r}")
                if vr["role"] == "baseline" and (
                    vr["file_name"] == ref_fn or inspected[vr["file_name"]]["sha256"] == ref_meta["sha256"]
                ):
                    raise ContractError(
                        f"{sid}/{look} ({vr['variant']}): C1/C2 isolation violation — baseline shares file or SHA-256 with C1 reference"
                    )
        else:
            # C2_RELATIVE_TO_BASELINE_ONLY: baseline acts as explicit comparator; reject distinct C1 reference rows
            if len(base_rows) != 1:
                raise ContractError(
                    f"{sid}/{look}: C2 mode requires exactly 1 baseline comparator row (got {len(base_rows)})"
                )
            ref_fn = base_rows[0]["file_name"]
            if base_rows[0]["reference_file"] != ref_fn:
                raise ContractError(
                    f"{sid}/{look}: C1/C2 isolation violation — C2 baseline reference_file={base_rows[0]['reference_file']!r} "
                    f"must equal baseline file_name={ref_fn!r}"
                )
            for rr in ref_rows:
                if rr["file_name"] != ref_fn:
                    raise ContractError(
                        f"{sid}/{look}: C1/C2 isolation violation — C2 mapping mixes distinct role=reference row ({rr['file_name']!r}) "
                        f"with baseline comparator ({ref_fn!r})"
                    )
            for vr in var_rows:
                if vr["reference_file"] != ref_fn:
                    raise ContractError(f"{sid}/{look} ({vr['variant']}): reference_file={vr['reference_file']!r} != {ref_fn!r}")

        ref_meta = inspected[ref_fn]
        scene_ref_dims[sid].append((ref_meta["width"], ref_meta["height"]))
        scene_ref_shas[sid].add(ref_meta["sha256"])

        variants_dict: dict[str, Any] = {}
        for vr in var_rows:
            vmeta = inspected[vr["file_name"]]
            for chk_k in ("width", "height", "bit_depth", "exif_orientation", "icc_present", "icc_sha256", "color_space"):
                if vmeta[chk_k] != ref_meta[chk_k]:
                    raise ContractError(
                        f"{sid}/{look} ({vr['variant']} vs reference): mismatch on {chk_k} "
                        f"(variant={vmeta[chk_k]!r} != reference={ref_meta[chk_k]!r})"
                    )
            if vr["variant"] in variants_dict:
                raise ContractError(f"{sid}/{look}: duplicate variant {vr['variant']!r}")
            variants_dict[vr["variant"]] = _make_manifest_entry(vr["file_name"])

        scenes_map[sid]["looks"][look] = {
            "reference": _make_manifest_entry(ref_fn),
            "variants": variants_dict,
        }

    expected_scene_ids = set(scenes_map.keys())
    if demo_placeholder_rois:
        validated_rois = {sid: _demo_only_placeholder_rois() for sid in sorted(expected_scene_ids)}
        roi_status = DEMO_ROI_STATUS
        roi_validation_report: dict[str, Any] = {
            "roi_schema": ROI_MANIFEST_SCHEMA,
            "provenance": {"source": "demo_placeholder", "approval_status": "DEMO_ONLY_UNAPPROVED"},
            "overall_classification": DEMO_VERDICT,
            "semantic_limitation_notice": SEMANTIC_VALIDATION_LIMITATION,
            "scenes": {
                sid: {
                    "classification": DEMO_VERDICT,
                    "categories": {k: {"status": "DEMO_PLACEHOLDER", "box": validated_rois[sid][k]} for k in ROI_CATEGORIES},
                }
                for sid in sorted(expected_scene_ids)
            },
        }
    else:
        assert rois_json is not None
        validated_rois, roi_validation_report = load_and_validate_rois_strict(
            rois_json, expected_scene_ids, scene_ref_dims, scene_ref_shas, return_details=True
        )
        roi_status = "CUSTOM_ROIS_VALIDATED"

    scenes_list: list[dict[str, Any]] = []
    for sid in sorted(scenes_map.keys()):
        sc = scenes_map[sid]
        sc["rois"] = validated_rois[sid]
        scenes_list.append(sc)

    is_c2 = reference_mode == "C2_RELATIVE_TO_BASELINE_ONLY"
    c2_label = C2_BADGE if is_c2 else C1_BADGE
    run_kind = "SYNTHETIC_SELF_TEST" if is_synthetic_selftest else "REAL_LEVEL_C"
    if demo_placeholder_rois:
        verdict_cap = DEMO_VERDICT
        final_verdict = DEMO_VERDICT
        acceptance_eligible = False
        allows_abs = False
        allows_pass = False
    elif is_c2:
        verdict_cap = C2_VERDICT_CAP
        final_verdict = C2_VERDICT_CAP
        acceptance_eligible = False
        allows_abs = False
        allows_pass = False
    else:
        verdict_cap = C1_VERDICT_CAP
        final_verdict = C1_FINAL_VERDICT
        acceptance_eligible = True
        allows_abs = True
        allows_pass = True

    manifest_v2 = {
        "schema": "phase22c-manifest-v2",
        "evidence_level": evidence_level,
        "reference_mode": reference_mode,
        "comparability_badge": c2_label,
        "verdict_cap": verdict_cap,
        "final_verdict": final_verdict,
        "allows_absolute_target_match": allows_abs,
        "allows_level_c_pass": allows_pass,
        "demo_mode": bool(demo_placeholder_rois),
        "acceptance_eligible": acceptance_eligible,
        "run_kind": run_kind,
        "roi_status": roi_status,
        "roi_coordinate_frame": "stored",
        "path_policy": "relative_path only; absolute and user-home paths forbidden",
        "governance": {
            "color_design_freeze": "ACTIVE",
            "firmware_engineering": "FROZEN",
            "real_camera_deployment": "NO-GO",
            "isp_sync_gate": 0,
        },
        "preprocessing": {
            "auto_exposure": False,
            "auto_wb": False,
            "histogram_stretch": False,
            "resize": False,
        },
        "scenes": scenes_list,
    }
    manifest_path = out_dir / "level_c_manifest_v2.json"
    manifest_path.write_text(json.dumps(manifest_v2, indent=2, ensure_ascii=False), encoding="utf-8")

    roi_validation_report_out = {
        "schema": "phase22e-roi-validation-report-v1",
        "reference_mode": reference_mode,
        "comparability_badge": c2_label,
        "verdict_cap": verdict_cap,
        "final_verdict": final_verdict,
        "demo_mode": bool(demo_placeholder_rois),
        "acceptance_eligible": acceptance_eligible,
        "allows_absolute_target_match": allows_abs,
        "allows_level_c_pass": allows_pass,
        "roi_status": roi_status,
        **roi_validation_report,
    }
    roi_report_path = out_dir / "roi_validation_report.json"
    roi_report_path.write_text(json.dumps(roi_validation_report_out, indent=2, ensure_ascii=False), encoding="utf-8")

    # Write clean relative-path inventory CSV (zero absolute paths!)
    csv_path = out_dir / "level_c_inventory.csv"
    inv_fields = [
        "file_name", "scene_id", "split_or_mode", "look", "variant", "role",
        "reference_mode", "comparability_badge", "verdict_cap", "demo_mode", "camera_model", "lens_group",
        "lens_model", "iso", "white_balance", "wb_shift_ab_gm", "creative_style",
        "dro", "icc_profile", "color_space", "exif_orientation", "width", "height",
        "bit_depth", "sha256",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=inv_fields)
        w.writeheader()
        for pr in parsed_rows:
            m = inspected[pr["file_name"]]
            w.writerow({
                "file_name": pr["file_name"],
                "scene_id": pr["scene_id"],
                "split_or_mode": pr["split"],
                "look": pr["look"],
                "variant": pr["variant"],
                "role": pr["role"],
                "reference_mode": reference_mode,
                "comparability_badge": c2_label,
                "verdict_cap": verdict_cap,
                "demo_mode": str(bool(demo_placeholder_rois)).lower(),
                "camera_model": m["camera_model"],
                "lens_group": m["lens_group"],
                "lens_model": m["lens_model"],
                "iso": m["iso"],
                "white_balance": m["white_balance"],
                "wb_shift_ab_gm": m["wb_shift_ab_gm"],
                "creative_style": m["creative_style"],
                "dro": m["dro"],
                "icc_profile": m["icc_profile"],
                "color_space": m["color_space"],
                "exif_orientation": m["exif_orientation"],
                "width": m["width"],
                "height": m["height"],
                "bit_depth": m["bit_depth"],
                "sha256": m["sha256"],
            })

    return {
        "manifest_path": str(manifest_path),
        "csv_path": str(csv_path),
        "roi_validation_report_path": str(roi_report_path),
        "reference_mode": reference_mode,
        "comparability_badge": c2_label,
        "verdict_cap": verdict_cap,
        "final_verdict": final_verdict,
        "allows_absolute_target_match": allows_abs,
        "allows_level_c_pass": allows_pass,
        "demo_mode": bool(demo_placeholder_rois),
        "acceptance_eligible": acceptance_eligible,
        "roi_status": roi_status,
        "unique_files_count": len(inspected),
        "source_hashes": {fn: m["sha256"] for fn, m in inspected.items()},
        "explicit_groups": {
            "awb_sequences": dict(awb_sequences),
            "lens_pairs": dict(lens_pairs),
            "noise_pairs": dict(noise_pairs),
        },
        "inspected": inspected,
        "parsed_rows": parsed_rows,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Phase 22E.4 Level C Intake v2 (Contract V2 Fail-Closed)")
    ap.add_argument("--input-dir", type=Path, required=True)
    ap.add_argument("--mapping-csv", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--reference-mode", choices=VALID_REFERENCE_MODES, required=True)
    ap.add_argument("--rois-json", type=Path, default=None)
    ap.add_argument("--demo-placeholder-rois", action="store_true", help="Opt-in non-acceptance demo only")
    args = ap.parse_args()
    try:
        res = run_intake_v2(
            args.input_dir, args.mapping_csv, args.out_dir, args.reference_mode,
            args.rois_json, demo_placeholder_rois=args.demo_placeholder_rois,
        )
        print(json.dumps({
            "manifest_path": Path(res["manifest_path"]).name,
            "csv_path": Path(res["csv_path"]).name,
            "reference_mode": res["reference_mode"],
            "comparability_badge": res["comparability_badge"],
            "verdict_cap": res["verdict_cap"],
            "final_verdict": res["final_verdict"],
            "demo_mode": res["demo_mode"],
            "acceptance_eligible": res["acceptance_eligible"],
            "roi_status": res["roi_status"],
            "unique_files_count": res["unique_files_count"],
            "explicit_groups": res["explicit_groups"],
        }, indent=2, ensure_ascii=False))
        return 0
    except ContractError as exc:
        print(f"[FAIL-CLOSED CONTRACT ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
