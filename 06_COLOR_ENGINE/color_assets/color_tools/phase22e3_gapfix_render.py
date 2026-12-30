#!/usr/bin/env python3
"""
Phase 22E.3 — Gap-Fix Tuning Extraction & Clean 1200px Render Pack (4 variants x 8 scenes = 32 PNGs).

STRICT GOVERNANCE & ANTI-LEAKAGE INVARIANTS:
- OFFLINE R&D: ACTIVE | COMMUNITY RESEARCH: ACTIVE | COLOR DESIGN FREEZE: ACTIVE
- FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0
- ZERO HOLD-OUT LEAKAGE: All metrics computed/extracted strictly on 5 Tuning scenes
  (S01, S02, S03, S05, S06). Candidates are locked and written to `phase22e3_candidates.json`
  with UTC timestamp BEFORE opening Hold-out scenes (S04, S07, S08) solely for clean 1200px rendering.
- ZERO modifications to antigravity_field_kit/, renders_22e/, phase22e/antigravity/, muse/,
  packages/, Phase 20-22D, frozen/, or source OOC JPEGs.
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Prevent writing __pycache__ into read-only directories
sys.dont_write_bytecode = True

import numpy as np
from PIL import Image, ImageOps

OUT_DIR = Path(__file__).resolve().parent
RENDERS_DIR = OUT_DIR / "renders_22e3"
PHASE22E_DIR = OUT_DIR.parent
PHASE22_ROOT = PHASE22E_DIR.parent
REPO_ROOT = PHASE22_ROOT.parent
P22B_DIR = PHASE22_ROOT / "antigravity"
P22E1_DIR = PHASE22E_DIR / "antigravity"
SRGB_ICC_PATH = Path(r"C:\Windows\System32\spool\drivers\color\sRGB Color Space Profile.icm")

for p in (str(REPO_ROOT), str(P22B_DIR), str(P22E1_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import native_recipe_optimizer as nro  # noqa: E402
import phase22e_matrix_search as p22e  # noqa: E402
from tools.hoang_dual_look_engine import HOANGDualLookEngine  # noqa: E402

CameraRecipe = nro.CameraRecipe
ALL_SCENE_IDS = nro.ALL_SCENE_IDS
TUNING_IDS = nro.TUNING_IDS
HOLDOUT_IDS = nro.HOLDOUT_IDS
OOC_DIR = nro.OOC_DIR
MANIFEST_PATH = nro.MANIFEST_PATH
RENDER_LONG_EDGE = 1200
CONFIRM_LONG_EDGE = 900

# 4 locked gap-fix variants for Beat 22E.3
VARIANTS_22E3: list[dict[str, Any]] = [
    {
        "role": "fl_aux_m15",
        "target_key": "fl",
        "target_look": "fl_100pct",
        "purpose": "Mandatory Astra VI FL Aux reference (fixes MISSING_RENDER)",
        "recipe": CameraRecipe("Light", 0, +1, -2, -2.5, +1.5, "Auto"),
    },
    {
        "role": "fl_22e_c1_m15",
        "target_key": "fl",
        "target_look": "fl_100pct",
        "purpose": "Test G/M M1.25->M1.5 hypothesis to reduce SKIN_HUE_DRIFT while keeping DRO Auto",
        "recipe": CameraRecipe("Light", 0, 0, -2, -2.5, +1.5, "Auto"),
    },
    {
        "role": "clear_22e_c1_dro_lv2",
        "target_key": "clear",
        "target_look": "clear_v51_75pct",
        "purpose": "Compare DRO Lv2 vs Lv3 shadow/highlight safety on CLEAR c1",
        "recipe": CameraRecipe("Light", 0, +2, -2, -2.5, +1.5, "Lv2"),
    },
    {
        "role": "clear_22e_c1_dro_auto",
        "target_key": "clear",
        "target_look": "clear_v51_75pct",
        "purpose": "Pre-score 1-step field rescue DRO Auto for CLEAR c1",
        "recipe": CameraRecipe("Light", 0, +2, -2, -2.5, +1.5, "Auto"),
    },
]

# Reference configs from 22E.1 for direct Tuning comparison
REFS_22E1: list[dict[str, Any]] = [
    {"role": "clear_22e_c1", "target_key": "clear", "recipe": CameraRecipe("Light", 0, +2, -2, -2.5, +1.5, "Lv3")},
    {"role": "clear_22b", "target_key": "clear", "recipe": CameraRecipe("Light", 0, +3, -1, -2.5, +1.5, "Lv4")},
    {"role": "fl_22e_c1", "target_key": "fl", "recipe": CameraRecipe("Light", 0, 0, -2, -2.5, +1.25, "Auto")},
    {"role": "fl_22b", "target_key": "fl", "recipe": CameraRecipe("Clear", -1, -1, -2, -2.5, +1.5, "Lv5")},
]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest()


def load_srgb_icc() -> bytes:
    if SRGB_ICC_PATH.is_file():
        return SRGB_ICC_PATH.read_bytes()
    from PIL import ImageCms
    return ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()


def lookup_csv_tuning_row(csv_rows: list[dict[str, str]], target_look: str, rec: CameraRecipe) -> dict[str, Any] | None:
    wb_lbl = p22e.wb_label_for(rec.wb_ab, rec.wb_gm)
    # Match exact sharpness first, else Sh=-1 sweep row
    for sh_try in (str(rec.sharpness), "-1"):
        for stage_try in ("sharpness_900px_s1", "confirm_900px_s1", "sweep_160px_s2"):
            for r in csv_rows:
                if (
                    r["stage"] == stage_try
                    and r["target_look"] == target_look
                    and r["style"] == rec.style
                    and r["contrast"] == str(rec.contrast)
                    and r["saturation"] == str(rec.saturation)
                    and r["sharpness"] == sh_try
                    and r["dro"] == rec.dro
                    and r["wb_point_label"] == wb_lbl
                ):
                    return {
                        "csv_stage": stage_try,
                        "csv_sharpness": int(sh_try),
                        "stability_obj": float(r["stability_obj"]),
                        "de00_mean": float(r["de00_mean"]),
                        "de00_worst_scene": float(r["de00_worst_scene"]),
                        "worst_scene_id": r["worst_scene_id"],
                        "skin_de00_mean": float(r["skin_de00_mean"]),
                        "skin_signed_dh_deg_mean": float(r["skin_signed_dh_deg_mean"]),
                        "s05_sky_de00": float(r["s05_sky_de00"]),
                        "s06_de00": float(r["s06_de00"]),
                        "s06_shadow_dL_sim_minus_tgt": float(r["s06_shadow_dL_sim_minus_tgt"]),
                        "hi_clip_excess_max_pct": float(r["hi_clip_excess_max_pct"]),
                    }
    return None


def main() -> int:
    t0 = time.perf_counter()
    srgb_icc_bytes = load_srgb_icc()

    # Pre-check source OOC SHA-256 & file count (read-only guarantee)
    ooc_pre_sha = {sid: sha256_file(OOC_DIR / f"P17B_{sid}_ooc.jpg") for sid in ALL_SCENE_IDS}
    ooc_pre_count = len(list(OOC_DIR.iterdir()))

    # 1) Read wb_style_matrix_tuning.csv (Tuning-only) + compute exact 900px stride-1 Tuning metrics
    csv_path = P22E1_DIR / "wb_style_matrix_tuning.csv"
    with csv_path.open(encoding="utf-8") as fh:
        csv_rows = list(csv.DictReader(fh))

    manifest_raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest_map = {s["scene_id"]: s for s in manifest_raw["scenes"]}

    engine = HOANGDualLookEngine()
    print(f"Building 900px stride-1 cache strictly for 5 Tuning scenes {TUNING_IDS}...")
    tuning_scenes = [
        nro.load_scene_bundle(engine, manifest_map[sid], CONFIRM_LONG_EDGE)
        for sid in TUNING_IDS
    ]
    tuning_cache = p22e._prepare_sliced_cache(tuning_scenes, stride=1)

    def eval_tuning_900(rec: CameraRecipe, tkey: str) -> dict[str, Any]:
        sim_b = p22e.simulate_recipe_across_cache(tuning_cache, rec)
        m = p22e.score_sim_against_target(sim_b, tkey, include_per_scene=False)
        return m

    variants_out: list[dict[str, Any]] = []
    for item in VARIANTS_22E3:
        rec = item["recipe"]
        csv_m = lookup_csv_tuning_row(csv_rows, item["target_look"], rec)
        m900 = eval_tuning_900(rec, item["target_key"])
        variants_out.append({
            "role": item["role"],
            "target_look": item["target_look"],
            "purpose": item["purpose"],
            "evidence_tier": "CANDIDATE — LEVEL B OFFLINE SIMULATION",
            "recipe": rec.to_dict(),
            "tuning_csv_lookup": csv_m,
            "tuning_900px_stride1": m900,
        })

    refs_out: dict[str, Any] = {}
    for item in REFS_22E1:
        rec = item["recipe"]
        refs_out[item["role"]] = {
            "recipe": rec.to_dict(),
            "tuning_900px_stride1": eval_tuning_900(rec, item["target_key"]),
        }

    # LOCK CANDIDATES BEFORE OPENING ANY HOLD-OUT SCENE!
    lock_utc = datetime.now(timezone.utc).isoformat()
    cand_json_path = OUT_DIR / "phase22e3_candidates.json"
    cand_payload = {
        "schema_version": "phase22e3-candidates-v1",
        "locked_before_holdout_render_utc": lock_utc,
        "evidence_tier": "CANDIDATE — LEVEL B OFFLINE SIMULATION",
        "governance": p22e.GOVERNANCE_STATE,
        "tuning_scenes_only": list(TUNING_IDS),
        "holdout_scenes_unscored": list(HOLDOUT_IDS),
        "variants": variants_out,
        "references_tuning_900px": refs_out,
    }
    cand_json_path.write_text(json.dumps(cand_payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Locked 4 variants to {cand_json_path.name} at {lock_utc} (BEFORE Hold-out rendering).")

    # 2) Render 32 clean 1200px PNGs (4 variants x 8 scenes S01-S08), ZERO watermarks, ZERO PNG text chunks
    RENDERS_DIR.mkdir(parents=True, exist_ok=True)
    render_entries: list[dict[str, Any]] = []
    for sid in ALL_SCENE_IDS:
        p = OOC_DIR / f"P17B_{sid}_ooc.jpg"
        shot_meta = nro.extract_shot_metadata(p, manifest_map[sid])
        shot_rec = CameraRecipe(
            style=shot_meta["style"],
            contrast=shot_meta["contrast"],
            saturation=shot_meta["saturation"],
            sharpness=shot_meta["sharpness"],
            wb_ab=shot_meta["wb_ab"],
            wb_gm=shot_meta["wb_gm"],
            dro=shot_meta["dro"],
        )
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((RENDER_LONG_EDGE, RENDER_LONG_EDGE), Image.Resampling.LANCZOS)
            ooc = (np.asarray(im, dtype=np.float32) / 255.0).astype(np.float64)
        auto_dro_lv = nro.estimate_dro_auto_level(ooc)
        blur_env, sharp_hf = nro._compute_blur_and_hf(ooc)

        for item in VARIANTS_22E3:
            role = item["role"]
            out_rgb = nro.simulate_native_relative(
                ooc, shot_rec, item["recipe"],
                auto_dro_lv=auto_dro_lv, blur_env=blur_env, sharp_hf=sharp_hf,
            )
            out_path = RENDERS_DIR / f"{sid}_{role}.png"
            w, h = p22e.save_clean_png(out_rgb, out_path, srgb_icc_bytes)
            # Verify RGB, dims, ICC, 0 PNG text chunks
            with Image.open(out_path) as chk:
                assert chk.mode == "RGB"
                assert chk.size == (w, h) and max(w, h) == RENDER_LONG_EDGE
                assert chk.info.get("icc_profile") == srgb_icc_bytes
                text_keys = [k for k in chk.info.keys() if k != "icc_profile"]
                assert len(text_keys) == 0, f"Unexpected PNG info keys {text_keys} in {out_path}"
            render_entries.append({
                "scene_id": sid,
                "split": "tuning" if sid in TUNING_IDS else "holdout",
                "role": role,
                "rel_path": f"renders_22e3/{out_path.name}",
                "width": w,
                "height": h,
                "size_bytes": out_path.stat().st_size,
                "icc_profile": "sRGB IEC61966-2.1",
                "sha256": sha256_file(out_path),
            })

    assert len(render_entries) == 32

    # Post-check source OOC integrity
    ooc_post_sha = {sid: sha256_file(OOC_DIR / f"P17B_{sid}_ooc.jpg") for sid in ALL_SCENE_IDS}
    ooc_post_count = len(list(OOC_DIR.iterdir()))
    assert ooc_pre_sha == ooc_post_sha, "Source OOC SHA-256 changed!"
    assert ooc_pre_count == ooc_post_count, "Unexpected file created in OOC dir!"

    manifest_out = {
        "schema_version": "phase22e3-render-manifest-v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "locked_before_holdout_render_utc": lock_utc,
        "evidence_tier": "CANDIDATE — LEVEL B OFFLINE SIMULATION",
        "total_pngs": len(render_entries),
        "long_edge_px": RENDER_LONG_EDGE,
        "icc_profile": "sRGB IEC61966-2.1",
        "watermarks": 0,
        "png_text_chunks": 0,
        "source_ooc_intact": "8/8",
        "source_sidecars": 0,
        "renders": render_entries,
    }
    manifest_json_path = OUT_DIR / "render_manifest_22e3.json"
    manifest_json_path.write_text(json.dumps(manifest_out, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3) Write concise Tuning-only report (<= 6 KB)
    def fmt_row(label: str, rec_d: dict[str, Any], m: dict[str, Any]) -> str:
        s = rec_d["creative_style"]
        c, sa, sh = rec_d["contrast"], rec_d["saturation"], rec_d["sharpness"]
        wb = rec_d["wb_shift_label"]
        dro = rec_d["dro"]
        return (
            f"| `{label}` | `{s} ({c:+d}/{sa:+d}/{sh:+d}) · {wb} · DRO {dro}` | "
            f"{m['stability_obj']:.3f} | {m['de00_mean']:.3f} | "
            f"{m['de00_worst_scene']:.3f} ({m['worst_scene_id']}) | "
            f"{m['skin_de00_mean']:.3f} ({m['skin_signed_dh_deg_mean']:+.2f}°) | "
            f"{m['s06_shadow_dL_sim_minus_tgt']:+.3f} | {m['hi_clip_excess_max_pct']:.2f}% |"
        )

    vmap = {v["role"]: v for v in variants_out}
    lines = [
        "# PHASE 22E.3 — GHI CHÚ VÁ KHE HỞ `FL AUX` / `M1.5` & `DRO` DỰ PHÒNG (TUNING-ONLY)",
        "",
        "> **Cấp bằng chứng:** `LEVEL B — OFFLINE SIMULATION CANDIDATE` *(chưa nghiệm thu Cấp C trên thân máy thật)*",
        "> **Rào chắn:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`",
        f"> **Chống rò rỉ Hold-out:** Toàn bộ chỉ số dưới đây đo **CHỈ trên 5 cảnh Tuning (`S01, S02, S03, S05, S06`)** ở `900px stride-1`. Danh sách 4 biến thể được khóa tại `{lock_utc}` **TRƯỚC** khi xuất 32 ảnh sạch `1200px` cho Muse chấm độc lập.",
        "",
        "## 1. Nhánh `HOANG FL STORYTELLING` (`100%`) — Vá `FL Aux` & Kiểm giả thuyết `M1.25 → M1.5`",
        "",
        "| Vai trò | Thiết lập `ILCE-7C FW 2.03` | `stab` | Mean `ΔE00` | Worst `ΔE00` | `skin ΔE00` (`Δh°`) | `S06 ΔL*` | `hiExcMax` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        fmt_row("fl_22e_c1 (22E.1)", refs_out["fl_22e_c1"]["recipe"], refs_out["fl_22e_c1"]["tuning_900px_stride1"]),
        fmt_row("fl_22b (22B)", refs_out["fl_22b"]["recipe"], refs_out["fl_22b"]["tuning_900px_stride1"]),
        fmt_row("**fl_aux_m15 (NEW)**", vmap["fl_aux_m15"]["recipe"], vmap["fl_aux_m15"]["tuning_900px_stride1"]),
        fmt_row("**fl_22e_c1_m15 (NEW)**", vmap["fl_22e_c1_m15"]["recipe"], vmap["fl_22e_c1_m15"]["tuning_900px_stride1"]),
        "",
        "## 2. Nhánh `HOANG CLEAR EVERYDAY` (`75%`) — So sánh `DRO Lv3` vs `DRO Lv2` & `DRO Auto`",
        "",
        "| Vai trò | Thiết lập `ILCE-7C FW 2.03` | `stab` | Mean `ΔE00` | Worst `ΔE00` | `skin ΔE00` (`Δh°`) | `S06 ΔL*` | `hiExcMax` |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        fmt_row("clear_22e_c1 (22E.1)", refs_out["clear_22e_c1"]["recipe"], refs_out["clear_22e_c1"]["tuning_900px_stride1"]),
        fmt_row("clear_22b (22B)", refs_out["clear_22b"]["recipe"], refs_out["clear_22b"]["tuning_900px_stride1"]),
        fmt_row("**clear_22e_c1_dro_lv2 (NEW)**", vmap["clear_22e_c1_dro_lv2"]["recipe"], vmap["clear_22e_c1_dro_lv2"]["tuning_900px_stride1"]),
        fmt_row("**clear_22e_c1_dro_auto (NEW)**", vmap["clear_22e_c1_dro_auto"]["recipe"], vmap["clear_22e_c1_dro_auto"]["tuning_900px_stride1"]),
        "",
        "## 3. Gói bàn giao cho Muse chấm độc lập (`renders_22e3/`)",
        "",
        f"- **Số ảnh sạch:** `32/32` PNG (`4` biến thể × `8` cảnh `S01–S08`), `1200×800` / `800×1200`, RGB 8-bit, Orientation 1, nhúng chuẩn `sRGB IEC61966-2.1`, `0` watermark, `0` PNG text chunk.",
        "- **Manifest & khóa ứng viên:** `render_manifest_22e3.json` (đủ SHA-256 `32/32` ảnh) · `phase22e3_candidates.json`.",
        "- **Toàn vẹn nguồn:** `8/8` ảnh OOC giữ nguyên SHA-256 (`0` sidecar); không chạm `antigravity_field_kit/`, `renders_22e/`, `muse/` hay lịch sử Git.",
        "",
    ]
    report_path = OUT_DIR / "PHASE22E3_GAPFIX_TUNING_NOTE.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")

    print("\n=== SUMMARY (TUNING 900px stride-1 ONLY) ===")
    for k in ("fl_22e_c1", "fl_22b"):
        m = refs_out[k]["tuning_900px_stride1"]
        print(f"REF {k:22s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f} skin={m['skin_de00_mean']:.3f} dh={m['skin_signed_dh_deg_mean']:+.2f}")
    for v in variants_out:
        m = v["tuning_900px_stride1"]
        print(f"NEW {v['role']:22s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f} skin={m['skin_de00_mean']:.3f} dh={m['skin_signed_dh_deg_mean']:+.2f} s06dL={m['s06_shadow_dL_sim_minus_tgt']:+.3f} hiExc={m['hi_clip_excess_max_pct']:.2f}%")
    for k in ("clear_22e_c1", "clear_22b"):
        m = refs_out[k]["tuning_900px_stride1"]
        print(f"REF {k:22s} | stab={m['stability_obj']:.3f} dE={m['de00_mean']:.3f} worst={m['de00_worst_scene']:.3f} skin={m['skin_de00_mean']:.3f} dh={m['skin_signed_dh_deg_mean']:+.2f} s06dL={m['s06_shadow_dL_sim_minus_tgt']:+.3f} hiExc={m['hi_clip_excess_max_pct']:.2f}%")
    print(f"DONE: 32/32 PNGs verified, report={report_path.stat().st_size}B, elapsed={time.perf_counter()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
