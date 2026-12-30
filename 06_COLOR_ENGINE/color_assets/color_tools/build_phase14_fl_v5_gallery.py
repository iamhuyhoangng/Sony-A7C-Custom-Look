"""Phase 14 — Build Interactive 6-Color Offline Preview UI (`work/REVIEW_PHASE14_FL_V5/index.html`).

CLEAR DESIGN FREEZE: ACTIVE | FL DESIGN: SELECTIVELY REOPENED (v5 CANDIDATES).
EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00.
REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0.

Generates:
  - Individual full-frame (1200px, q=94 JPEG) & 1:1 skin/detail crop (lossless PNG) assets
    under `work/REVIEW_PHASE14_FL_V5/assets/` for all 8 priority scenes x 6 panels x 2 sources
    (`orig` shared + 5 graded looks x {ideal, sim} = 176 image files).
  - Self-contained 100% offline `work/REVIEW_PHASE14_FL_V5/index.html` (0 external http(s) URLs).

Strictly offline/desktop: NEVER modifies frozen/, CLEAR v5, Phase 1-13 LUTs, .xmp, or .mod.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parents[1] / "work"
DATASET_DIR = WORK_ROOT / "phase11-dataset" / "ooc_jpeg"
REVIEW_DIR = WORK_ROOT / "REVIEW_PHASE14_FL_V5"
ASSETS_DIR = REVIEW_DIR / "assets"
METRICS_JSON = REVIEW_DIR / "phase14_fl_v5_metrics.json"
TABLES_DIR = REVIEW_DIR / "isp_tables"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.phase9_color_science import (  # noqa: E402
    apply_bionz_oracle_np,
    load_cube_array,
    load_oracle_profile,
)
from tools.phase11_color_engine import (  # noqa: E402
    _apply_lut_fast_f32,
    _find_smart_crop_box,
    _load_png_float,
)
from tools.phase11_raw_pipeline import PHASE11_SCENES  # noqa: E402
from tools.phase13_bionz_x_feasibility import KEY_VISUAL_SCENE_IDS  # noqa: E402


PANEL_SPECS: tuple[dict[str, str], ...] = (
    {
        "key": "orig",
        "slug": "ORIG",
        "num": "1",
        "title": "1. JPEG gốc Sony A7C",
        "short": "1. JPEG gốc A7C",
        "badge": "Gốc máy A7C — Cố định",
        "badge_tone": "neutral",
        "desc": "Ảnh OOC JPEG gốc trực tiếp từ Sony A7C làm mốc đối chiếu trung lập.",
    },
    {
        "key": "clear_v5_comm",
        "slug": "CLEAR_v5_Commercial",
        "num": "2",
        "title": "2. HOANG CLEAR v5 Commercial",
        "short": "2. CLEAR v5 Comm",
        "badge": "USER ACCEPTED — FROZEN",
        "badge_tone": "frozen",
        "cube_rel": "lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube",
        "tables_path": str(
            WORK_ROOT / "REVIEW_PHASE13_BIONZ_X" / "isp_tables" / "CLEAR_v5_Commercial_tables.json"
        ),
        "desc": "Bản CLEAR thương mại sáng trong đã đóng băng — giữ nguyên 100%, không chỉnh sửa.",
    },
    {
        "key": "fl_v4_bal",
        "slug": "FL_v4_Balanced",
        "num": "3",
        "title": "3. HOANG FL v4 Balanced",
        "short": "3. FL v4 Balanced (cũ)",
        "badge": "Bản cũ bị loại — đối chiếu",
        "badge_tone": "rejected",
        "cube_rel": "lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_JPEG_33.cube",
        "tables_path": str(
            WORK_ROOT / "REVIEW_PHASE13_BIONZ_X" / "isp_tables" / "FL_v4_Balanced_tables.json"
        ),
        "desc": "Bản FL v4 cũ (mặt tối -5.0/-6.6 L*, lá lệch +34.5°, ám xanh bóng tối) để đối chiếu.",
    },
    {
        "key": "fl_v5_sony_ref",
        "slug": "FL_v5_SonyFLRef",
        "num": "4",
        "title": "4. FL v5 — Sony FL Reference",
        "short": "4. FL v5 Sony FL Ref",
        "badge": "Mới — Gần ảnh mẫu Sony FL nhất",
        "badge_tone": "ref",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SonyFLRef_JPEG_33.cube",
        "tables_path": str(TABLES_DIR / "FL_v5_SonyFLRef_a7c_203_tables.json"),
        "desc": "Trời xanh cyan-aqua chuẩn chất Sony FL, da sạch sáng tự nhiên, lá olive-emerald dịu.",
    },
    {
        "key": "fl_v5_soft",
        "slug": "FL_v5_SoftFilm",
        "num": "5",
        "title": "5. FL v5 — Soft Film",
        "short": "5. FL v5 Soft Film",
        "badge": "Mới — Phim Nhật nhẹ, chân dung nàng thơ",
        "badge_tone": "soft",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube",
        "tables_path": str(TABLES_DIR / "FL_v5_SoftFilm_a7c_203_tables.json"),
        "desc": "Phim Nhật thoáng nhẹ trong trẻo, da mặt sáng bừng mềm mịn (+2.58/+2.21 L*), váy trắng tinh khiết.",
    },
    {
        "key": "fl_v5_nostalgic",
        "slug": "FL_v5_NostalgicFilm",
        "num": "6",
        "title": "6. FL v5 — Nostalgic Film",
        "short": "6. FL v5 Nostalgic Film",
        "badge": "Mới — Hoài niệm ấm áp, storytelling",
        "badge_tone": "nostalgic",
        "cube_rel": "lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_NostalgicFilm_JPEG_33.cube",
        "tables_path": str(TABLES_DIR / "FL_v5_NostalgicFilm_a7c_203_tables.json"),
        "desc": "Sắc phim hoài niệm giàu nắng vàng & thổ cẩm ấm áp, vẫn giữ da sáng khỏe không tối mặt.",
    },
)


def _save_jpeg_1200_q94(arr_f32: np.ndarray, path: Path, max_dim: int = 1200) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    u8 = np.clip(np.rint(arr_f32 * 255.0), 0, 255).astype(np.uint8)
    im = Image.fromarray(u8, mode="RGB")
    w, h = im.size
    if max(w, h) > max_dim:
        scale = max_dim / float(max(w, h))
        im = im.resize(
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            Image.Resampling.LANCZOS,
        )
    im.save(path, format="JPEG", quality=94, subsampling=0)


def _save_crop_png(arr_f32: np.ndarray, box: tuple[int, int, int, int], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    x1, y1, x2, y2 = box
    u8 = np.clip(np.rint(arr_f32[y1:y2, x1:x2] * 255.0), 0, 255).astype(np.uint8)
    Image.fromarray(u8, mode="RGB").save(path, format="PNG", compress_level=4)


def _extract_scene_metrics(report: dict[str, Any], slug: str, sid: str) -> dict[str, Any]:
    if slug == "ORIG":
        return {
            "de_orig_ideal": 0.0,
            "de_orig_sim": 0.0,
            "skin_dL_ideal": 0.0,
            "skin_dL_sim": 0.0,
            "sky_dH_ideal": 0.0,
            "sky_dH_sim": 0.0,
            "fol_dH_ideal": 0.0,
            "fol_dH_sim": 0.0,
            "de_id_sim": 0.0,
            "s07_clip_ideal": 0,
            "s07_clip_sim": 0,
            "l33_de": 0.0,
        }
    cdata = report["candidates"][slug]
    ps = cdata["per_scene"][sid]
    agg = cdata["aggregate_10_scenes"]
    lat = cdata["lattice"]
    skin = ps["regions"]["skin"]
    sky = ps["regions"]["sky"]
    fol = ps["regions"]["foliage"]
    return {
        "de_orig_ideal": round(float(ps["de00_orig_vs_ideal_mean"]), 2),
        "de_orig_sim": round(float(ps["de00_orig_vs_sim_mean"]), 2),
        "skin_dL_ideal": round(float(skin["ideal_dL"]), 2) if skin.get("valid") else None,
        "skin_dL_sim": round(float(skin["sim_dL"]), 2) if skin.get("valid") else None,
        "sky_dH_ideal": round(float(sky["ideal_dHue_deg"]), 1) if sky.get("valid") else None,
        "sky_dH_sim": round(float(sky["sim_dHue_deg"]), 1) if sky.get("valid") else None,
        "fol_dH_ideal": round(float(fol["ideal_dHue_deg"]), 1) if fol.get("valid") else None,
        "fol_dH_sim": round(float(fol["sim_dHue_deg"]), 1) if fol.get("valid") else None,
        "de_id_sim": round(float(ps["de00_ideal_vs_sim"]["mean"]), 2),
        "s07_clip_ideal": int(agg["clipping_and_crush"]["s07_b_clip_ideal_px"]),
        "s07_clip_sim": int(agg["clipping_and_crush"]["s07_b_clip_sim_px"]),
        "l33_de": round(float(lat["lattice_33x33x33_de00"]["global"]["mean"]), 3),
    }


def _extract_summary_row(report: dict[str, Any], spec: dict[str, str]) -> dict[str, Any]:
    slug = spec["slug"]
    if slug == "ORIG":
        return {"key": spec["key"], "title": spec["title"], "badge": spec["badge"], "is_orig": True}
    cdata = report["candidates"][slug]
    sm = cdata["smoothness"]
    lat = cdata["lattice"]
    agg = cdata["aggregate_10_scenes"]
    r = agg["regions"]
    clip = agg["clipping_and_crush"]
    return {
        "key": spec["key"],
        "title": spec["title"],
        "badge": spec["badge"],
        "badge_tone": spec["badge_tone"],
        "all_gates": bool(cdata["gates"]["pass_all"]),
        "min_d": round(float(sm["min_diag_deriv"]), 5),
        "max_step": round(float(sm["max_adjacent_step_ratio"]), 3),
        "bionz_9": round(float(lat["rust_9x9x9_fit_report"]["mean_de00"]), 3),
        "bionz_33": round(float(lat["lattice_33x33x33_de00"]["global"]["mean"]), 3),
        "rail": f"{lat['hardware_blocks']['refadr_5x9x9_delta_i8']['clamped_nodes_rust']}/{lat['hardware_blocks']['refadr_5x9x9_delta_i8']['at_rail_nodes_rust']}",
        "de_orig_id": round(float(agg["de00_orig_vs_ideal_mean"]), 2),
        "de_orig_sim": round(float(agg["de00_orig_vs_sim_mean"]), 2),
        "de_id_sim": round(float(agg["de00_ideal_vs_sim_mean"]), 2),
        "dctr_id": round(float(agg["contrast_p95_p5"]["delta_ideal"]), 2),
        "dctr_sim": round(float(agg["contrast_p95_p5"]["delta_sim"]), 2),
        "skin_dL_id": round(float(r["skin"]["ideal_dL"]), 2),
        "skin_dL_sim": round(float(r["skin"]["sim_dL"]), 2),
        "sky_dH_id": round(float(r["sky"]["ideal_dHue_deg"]), 1),
        "sky_dH_sim": round(float(r["sky"]["sim_dHue_deg"]), 1),
        "fol_dL_id": round(float(r["foliage"]["ideal_dL"]), 2),
        "fol_dH_id": round(float(r["foliage"]["ideal_dHue_deg"]), 1),
        "fol_dC_id": round(float(r["foliage"]["ideal_dC_pct"]), 1),
        "wht_id": round(float(r["whites"]["ideal_white_cast_dC"]), 2),
        "wht_sim": round(float(r["whites"]["sim_white_cast_dC"]), 2),
        "s07_id": int(clip["s07_b_clip_ideal_px"]),
        "s07_sim": int(clip["s07_b_clip_sim_px"]),
        "crush_id": int(clip["max_black_crush_added_ideal_px"]),
        "crush_sim": int(clip["max_black_crush_added_sim_px"]),
    }


def _render_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Phase 14 — So Sánh 6 Màu Trực Tiếp (FL-inspired v5 Reopen &amp; BIONZ X a7c_203)</title>
<style>
  :root {{
    --bg: #0b0d12;
    --panel: #13161e;
    --card: #191d27;
    --card-hi: #212734;
    --border: #2b3242;
    --text: #eef1f6;
    --muted: #98a2b3;
    --accent: #4ecaa1;
    --accent-bg: #11352a;
    --blue: #7ab8ff;
    --blue-bg: #152b44;
    --soft: #ffb8c8;
    --soft-bg: #3b1e29;
    --warm: #f7be6d;
    --warm-bg: #3a2912;
    --danger: #ec6b6b;
    --danger-bg: #361717;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Segoe UI", system-ui, -apple-system, Arial, sans-serif;
    background: var(--bg);
    color: var(--text);
    line-height: 1.42;
  }}
  .status-banner {{
    background: var(--danger-bg);
    border-bottom: 2px solid var(--danger);
    padding: 8px 16px;
    font-size: 12px;
    font-weight: 700;
    color: #ffd8d8;
    display: flex;
    flex-wrap: wrap;
    gap: 6px 10px;
    align-items: center;
    justify-content: space-between;
  }}
  .banner-pills {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    align-items: center;
  }}
  .pill {{
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 11.5px;
    letter-spacing: 0.01em;
    border: 1px solid var(--danger);
    background: #531b1b;
    color: #ffe2e2;
  }}
  .pill-freeze {{
    border-color: var(--accent);
    background: var(--accent-bg);
    color: #d3fff0;
  }}
  .pill-reopen {{
    border-color: var(--blue);
    background: var(--blue-bg);
    color: #dbeeff;
  }}
  header {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: rgba(19, 22, 30, 0.96);
    backdrop-filter: blur(8px);
    border-bottom: 1px solid var(--border);
    padding: 10px 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px 14px;
    align-items: center;
    justify-content: space-between;
  }}
  .brand h1 {{
    margin: 0;
    font-size: 16px;
    letter-spacing: -0.01em;
  }}
  .brand .sub {{
    color: var(--muted);
    font-size: 11.5px;
    margin-top: 2px;
  }}
  .toolbar {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    align-items: center;
  }}
  .group {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: #10131a;
    border: 1px solid var(--border);
    padding: 3px;
    border-radius: 8px;
  }}
  button, select {{
    background: var(--card);
    color: var(--text);
    border: 1px solid transparent;
    padding: 6px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-family: inherit;
    cursor: pointer;
    transition: background 0.12s ease, border-color 0.12s ease, color 0.12s ease;
  }}
  button:hover, select:hover {{
    background: var(--card-hi);
    border-color: #465066;
  }}
  button.active {{
    background: var(--blue-bg);
    border-color: var(--blue);
    color: #e4f1ff;
    font-weight: 600;
  }}
  button.active-sim {{
    background: var(--warm-bg);
    border-color: var(--warm);
    color: #ffe8c2;
    font-weight: 600;
  }}
  select {{
    border: 1px solid var(--border);
    padding-right: 22px;
  }}
  kbd {{
    display: inline-block;
    padding: 1px 5px;
    margin-left: 4px;
    font-size: 10.5px;
    font-family: Consolas, monospace;
    background: #0d1016;
    border: 1px solid #3a4254;
    border-radius: 3px;
    color: #c3ccd9;
  }}
  main {{
    padding: 14px 16px 36px;
    max-width: 1760px;
    margin: 0 auto;
  }}
  .scene-bar {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    margin-bottom: 10px;
    padding: 8px 12px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    font-size: 12.5px;
  }}
  .scene-meta {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
  }}
  .tag-mode {{
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11.5px;
    font-weight: 600;
  }}
  .tag-ideal {{
    background: var(--blue-bg);
    border: 1px solid var(--blue);
    color: #dceeff;
  }}
  .tag-sim {{
    background: var(--warm-bg);
    border: 1px solid var(--warm);
    color: #ffe6bc;
  }}
  /* 6-Color 3x2 Grid */
  .grid-6 {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }}
  @media (max-width: 1100px) {{
    .grid-6 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  }}
  @media (max-width: 680px) {{
    .grid-6 {{ grid-template-columns: 1fr; }}
  }}
  .card {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    overflow: hidden;
    display: flex;
    flex-direction: column;
  }}
  .card.tone-ref {{ border-color: rgba(122, 184, 255, 0.55); }}
  .card.tone-soft {{ border-color: rgba(255, 184, 200, 0.50); }}
  .card.tone-nostalgic {{ border-color: rgba(247, 190, 109, 0.55); }}
  .card.tone-frozen {{ border-color: rgba(78, 202, 161, 0.45); }}
  .card.tone-rejected {{ border-color: rgba(236, 107, 107, 0.45); }}
  .card-head {{
    padding: 8px 10px;
    background: var(--card);
    border-bottom: 1px solid var(--border);
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 6px;
    flex-wrap: wrap;
  }}
  .card-title {{
    font-size: 13px;
    font-weight: 700;
  }}
  .badge {{
    font-size: 10.5px;
    font-weight: 700;
    padding: 2px 7px;
    border-radius: 999px;
    white-space: nowrap;
  }}
  .badge-neutral {{ background: #262c38; color: #ced6e2; border: 1px solid #3c4658; }}
  .badge-frozen {{ background: var(--accent-bg); color: #bfffe8; border: 1px solid var(--accent); }}
  .badge-rejected {{ background: var(--danger-bg); color: #ffc6c6; border: 1px solid var(--danger); }}
  .badge-ref {{ background: var(--blue-bg); color: #d6ecff; border: 1px solid var(--blue); }}
  .badge-soft {{ background: var(--soft-bg); color: #ffe0e8; border: 1px solid var(--soft); }}
  .badge-nostalgic {{ background: var(--warm-bg); color: #ffe8c2; border: 1px solid var(--warm); }}
  .img-wrap {{
    background: #07090d;
    display: flex;
    align-items: center;
    justify-content: center;
    position: relative;
    overflow: hidden;
  }}
  .img-wrap img {{
    width: 100%;
    height: auto;
    display: block;
    object-fit: contain;
    max-height: 520px;
  }}
  .card-foot {{
    padding: 7px 10px;
    font-size: 11.5px;
    color: var(--muted);
    display: flex;
    flex-direction: column;
    gap: 4px;
    background: var(--panel);
    border-top: 1px solid var(--border);
  }}
  .metrics-row {{
    display: flex;
    flex-wrap: wrap;
    gap: 6px 10px;
    font-family: Consolas, "Segoe UI", monospace;
    font-size: 11.5px;
    color: #d8e0ec;
  }}
  .m-pos {{ color: #7ef0c4; }}
  .m-neg {{ color: #ff9a9a; }}
  .m-warn {{ color: #f8ca7e; }}
  /* A/B Split Slider */
  .ab-box {{
    display: none;
    flex-direction: column;
    gap: 10px;
  }}
  .ab-box.active {{ display: flex; }}
  .ab-controls {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px 12px;
    align-items: center;
    justify-content: space-between;
  }}
  .ab-stage-wrap {{
    display: flex;
    justify-content: center;
    background: #07090d;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px;
  }}
  .ab-stage {{
    position: relative;
    display: inline-block;
    max-width: 100%;
    user-select: none;
    touch-action: none;
    cursor: ew-resize;
    overflow: hidden;
    border-radius: 6px;
  }}
  .ab-stage img {{
    display: block;
    max-width: 100%;
    max-height: 76vh;
    width: auto;
    height: auto;
    pointer-events: none;
  }}
  .ab-overlay {{
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }}
  .ab-overlay img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
  }}
  .ab-divider {{
    position: absolute;
    top: 0;
    bottom: 0;
    width: 2px;
    background: #ffffff;
    box-shadow: 0 0 8px rgba(0, 0, 0, 0.85);
    pointer-events: none;
  }}
  .ab-knob {{
    position: absolute;
    top: 50%;
    transform: translate(-50%, -50%);
    width: 34px;
    height: 34px;
    border-radius: 50%;
    background: rgba(15, 19, 28, 0.9);
    border: 2px solid #ffffff;
    color: #ffffff;
    font-size: 13px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    pointer-events: none;
  }}
  .ab-label {{
    position: absolute;
    top: 10px;
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 12px;
    font-weight: 700;
    background: rgba(11, 13, 18, 0.82);
    border: 1px solid rgba(255, 255, 255, 0.25);
    pointer-events: none;
  }}
  .ab-label-left {{ left: 10px; color: #dbeeff; }}
  .ab-label-right {{ right: 10px; color: #ffe6bc; }}
  .ab-range-row {{
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0 6px;
    font-size: 12px;
    color: var(--muted);
  }}
  .ab-range-row input[type="range"] {{
    flex: 1;
    accent-color: var(--blue);
  }}
  .ab-metrics-pair {{
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px;
  }}
  .ab-mcard {{
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 12px;
  }}
  /* Reference & Summary Boxes */
  details.ref-box {{
    margin-top: 16px;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 14px;
  }}
  details.ref-box summary {{
    cursor: pointer;
    font-weight: 700;
    font-size: 13.5px;
    color: #dceaff;
    list-style: none;
  }}
  details.ref-box summary::before {{
    content: "▸ ";
    color: var(--blue);
  }}
  details.ref-box[open] summary::before {{
    content: "▾ ";
  }}
  .ref-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
    gap: 10px;
    margin-top: 10px;
    font-size: 12.5px;
  }}
  .ref-item {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 11px;
  }}
  .ref-item strong {{ color: #eef4ff; display: block; margin-bottom: 3px; }}
  .honest-note {{
    margin-top: 10px;
    padding: 8px 11px;
    border-radius: 8px;
    background: #221c12;
    border: 1px solid #6b5328;
    color: #f6dfb5;
    font-size: 12px;
  }}
  .table-wrap {{
    margin-top: 14px;
    overflow-x: auto;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
  }}
  .table-wrap h2 {{
    margin: 0 0 8px;
    font-size: 13.5px;
    color: #e4eaf4;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }}
  th, td {{
    border-bottom: 1px solid var(--border);
    padding: 6px 8px;
    text-align: left;
    white-space: nowrap;
  }}
  th {{ color: var(--muted); font-weight: 600; background: #10131b; }}
  td.num {{ font-family: Consolas, monospace; }}
  .hidden {{ display: none !important; }}
</style>
</head>
<body>

<div class="status-banner" role="alert">
  <div class="banner-pills">
    <span class="pill pill-freeze">CLEAR DESIGN FREEZE: ACTIVE</span>
    <span class="pill pill-reopen">FL DESIGN: SELECTIVELY REOPENED (v5)</span>
    <span class="pill">EXPERIMENTAL A7C FW 2.03 SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00</span>
  </div>
  <div class="banner-pills">
    <span class="pill">REAL CAMERA DEPLOYMENT: NO-GO</span>
    <span class="pill">isp_sync_gate = 0</span>
  </div>
</div>

<header>
  <div class="brand">
    <h1>Phase 14 — So Sánh 6 Màu Trực Tiếp (HOANG FL-inspired v5)</h1>
    <div class="sub">100% Offline Viewer · 8 Cảnh Thực Tế Sony A7C · Đối Chiếu Lý Tưởng (33³ LUT) vs BIONZ X (a7c_203)</div>
  </div>
  <div class="toolbar">
    <div class="group" role="group" aria-label="Chế độ xem">
      <button id="btnModeGrid" class="active" type="button">6 Màu Trực Tiếp<kbd>G</kbd></button>
      <button id="btnModeAB" type="button">Thanh Kéo A/B<kbd>S</kbd></button>
    </div>
    <div class="group" role="group" aria-label="Nguồn hiển thị">
      <button id="btnSrcIdeal" class="active" type="button">Màu Lý Tưởng (33³ LUT)<kbd>M</kbd></button>
      <button id="btnSrcSim" type="button">Mô Phỏng BIONZ X (a7c_203 — Có Điều Kiện)</button>
    </div>
    <div class="group" role="group" aria-label="Khung hình">
      <button id="btnFrameFull" class="active" type="button">Toàn cảnh<kbd>C</kbd></button>
      <button id="btnFrameCrop" type="button">Crop 1:1 (Da / Chi tiết)</button>
    </div>
    <div class="group" role="group" aria-label="Chuyển cảnh">
      <button id="btnPrev" type="button" title="Cảnh trước (←)">◀</button>
      <select id="sceneSelect" aria-label="Chọn cảnh ảnh"></select>
      <button id="btnNext" type="button" title="Cảnh sau (→)">▶</button>
    </div>
  </div>
</header>

<main>
  <div class="scene-bar">
    <div class="scene-meta">
      <strong id="sceneLabel"></strong>
      <span id="sceneCategory" style="color:var(--muted);"></span>
      <span id="sceneCropHint" style="color:var(--muted);font-family:Consolas,monospace;font-size:11.5px;"></span>
    </div>
    <div class="scene-meta">
      <span id="activeSrcBadge" class="tag-mode tag-ideal"></span>
      <span id="activeFrameBadge" style="color:var(--muted);font-size:12px;"></span>
    </div>
  </div>

  <section id="gridView" class="grid-6" aria-label="Lưới so sánh 6 màu trực tiếp"></section>

  <section id="abView" class="ab-box" aria-label="So sánh kéo thanh A/B">
    <div class="ab-controls">
      <div style="display:flex;flex-wrap:wrap;gap:8px;align-items:center;">
        <label style="font-size:12px;color:#dbeeff;font-weight:600;">Trái (A):
          <select id="abLeftSel"></select>
        </label>
        <label style="font-size:12px;color:#ffe6bc;font-weight:600;">Phải (B):
          <select id="abRightSel"></select>
        </label>
        <button id="btnSwapAB" type="button">Đảo A ↔ B</button>
      </div>
      <div style="display:flex;flex-wrap:wrap;gap:6px;align-items:center;">
        <button class="ab-preset" data-l="orig" data-r="fl_v5_sony_ref" type="button">Gốc vs Sony FL Ref</button>
        <button class="ab-preset" data-l="fl_v4_bal" data-r="fl_v5_sony_ref" type="button">FL v4 cũ vs FL v5 Ref</button>
        <button class="ab-preset" data-l="fl_v5_sony_ref" data-r="fl_v5_soft" type="button">FL Ref vs Soft Film</button>
        <button class="ab-preset" data-l="fl_v5_soft" data-r="fl_v5_nostalgic" type="button">Soft vs Nostalgic</button>
        <button class="ab-preset" data-l="clear_v5_comm" data-r="fl_v5_sony_ref" type="button">CLEAR v5 vs FL Ref</button>
      </div>
    </div>

    <div class="ab-stage-wrap">
      <div id="abStage" class="ab-stage">
        <img id="abImgRight" alt="Ảnh bên phải (B)">
        <div id="abOverlay" class="ab-overlay">
          <img id="abImgLeft" alt="Ảnh bên trái (A)">
        </div>
        <div id="abDivider" class="ab-divider"></div>
        <div id="abKnob" class="ab-knob">↔</div>
        <div id="abLabelLeft" class="ab-label ab-label-left"></div>
        <div id="abLabelRight" class="ab-label ab-label-right"></div>
      </div>
    </div>

    <div class="ab-range-row">
      <span>Trái 0%</span>
      <input id="abRange" type="range" min="0" max="100" value="50" aria-label="Tỷ lệ chia thanh A/B">
      <span id="abPctLabel">50%</span>
    </div>

    <div class="ab-metrics-pair">
      <div id="abMetricLeft" class="ab-mcard"></div>
      <div id="abMetricRight" class="ab-mcard"></div>
    </div>
  </section>

  <details class="ref-box">
    <summary>Đối Chiếu Thị Giác Ảnh Mẫu Sony FL Chính Hãng (5 Đặc Trưng Quan Sát Trực Tiếp — Offline)</summary>
    <div class="ref-grid">
      <div class="ref-item">
        <strong>1. Bầu trời &amp; Xanh dương (Dấu ấn số 1 của Sony FL)</strong>
        Chuyển từ xanh cobalt/tím (ST) sang xanh <em>cyan-aqua</em> sáng trong, đậm chất phim Nhật (dH -11°..-15°), sáng đều tự nhiên — không dìm đen thành xanh navy nặng nề như FL v4.
      </div>
      <div class="ref-item">
        <strong>2. Da chân dung nữ sáng, sạch &amp; tự nhiên</strong>
        Ảnh mẫu Sony FL giữ da mẫu nữ sáng, trong trẻo và dịu bớt sắc đỏ gắt — tuyệt đối không dìm tối mặt (-5..-6.6 L*) như bản FL v4 bị loại.
      </div>
      <div class="ref-item">
        <strong>3. Tán lá xanh olive-emerald / sage điềm tĩnh</strong>
        Lá cây dịu chroma vừa phải (-15%..-18%), dịch hue nhẹ sang olive-emerald (+7°..+11°) và tối rất nhẹ — sửa triệt để lỗi lá dìm tối -8.1 L* / lệch +34.5° thành xanh teal tối của FL v4.
      </div>
      <div class="ref-item">
        <strong>4. Nắng ấm, sắc vàng gỗ &amp; vùng trắng sạch</strong>
        Giữ trọn sắc nắng ấm, nâu gỗ, sắc đỏ thổ cẩm có chiều sâu; áo trắng/mây trắng sạch hoặc ngả kem rất nhẹ (ΔC ≤ 1.68), loại bỏ hoàn toàn lớp ám xanh xám vùng tối.
      </div>
      <div class="ref-item">
        <strong>5. Đường cong phim tương phản vừa, Fade = 0</strong>
        Tương phản rõ khối nhưng thoáng sáng, highlight chuyển mượt không cháy kênh xanh (S07 clip = 0), bóng tối gọn sạch không bết đen (0 px crush), không thêm grain/halation giả.
      </div>
    </div>
    <div class="honest-note">
      <strong>Ghi chú trung thực về giới hạn khoa học:</strong> Phân tích dựa trên 10 ảnh mẫu chính thức Sony Asia (ST vs FL &amp; Alpha 7C II FL trên trang Creative Look, Alpha Recipes và Alpha Universe VN). Hiện không có bộ dữ liệu mở ghép cặp <code>ARW + OOC FL JPEG</code> từ máy thật làm ground truth tuyệt đối, nên 3 ứng viên vẫn mang nhãn trung thực <strong>FL-inspired v5</strong> và không tuyên bố phần trăm giống Sony FL chính hãng.
    </div>
  </details>

  <div class="table-wrap">
    <h2>Bảng Tổng Hợp 10 Cảnh Thực Tế Sony A7C &amp; Độ Khớp Mô Phỏng BIONZ X (a7c_203 — Có Điều Kiện)</h2>
    <table>
      <thead>
        <tr>
          <th>Màu / Phiên bản</th>
          <th>Cổng</th>
          <th>Smoothness<br>(min_d / step)</th>
          <th>BIONZ X<br>(9³ / 33³ / rail)</th>
          <th>ΔE vs Gốc<br>(Id / Sim)</th>
          <th>Da dL*<br>(Id / Sim)</th>
          <th>Trời dH°<br>(Id / Sim)</th>
          <th>Lá (Id)<br>(dL / dC% / dH°)</th>
          <th>Ám trắng ΔC<br>(Id / Sim)</th>
          <th>S07 Clip / Crush</th>
        </tr>
      </thead>
      <tbody id="summaryBody"></tbody>
    </table>
  </div>
</main>

<script>
const DATA = {data_json};

const state = {{
  mode: "grid",       // "grid" | "ab"
  src: "ideal",       // "ideal" | "sim"
  framing: "full",    // "full" | "crop"
  sceneIdx: 0,
  abLeft: "orig",
  abRight: "fl_v5_sony_ref",
  abPos: 50,
}};

const el = {{
  btnModeGrid: document.getElementById("btnModeGrid"),
  btnModeAB: document.getElementById("btnModeAB"),
  btnSrcIdeal: document.getElementById("btnSrcIdeal"),
  btnSrcSim: document.getElementById("btnSrcSim"),
  btnFrameFull: document.getElementById("btnFrameFull"),
  btnFrameCrop: document.getElementById("btnFrameCrop"),
  btnPrev: document.getElementById("btnPrev"),
  btnNext: document.getElementById("btnNext"),
  sceneSelect: document.getElementById("sceneSelect"),
  sceneLabel: document.getElementById("sceneLabel"),
  sceneCategory: document.getElementById("sceneCategory"),
  sceneCropHint: document.getElementById("sceneCropHint"),
  activeSrcBadge: document.getElementById("activeSrcBadge"),
  activeFrameBadge: document.getElementById("activeFrameBadge"),
  gridView: document.getElementById("gridView"),
  abView: document.getElementById("abView"),
  abLeftSel: document.getElementById("abLeftSel"),
  abRightSel: document.getElementById("abRightSel"),
  btnSwapAB: document.getElementById("btnSwapAB"),
  abStage: document.getElementById("abStage"),
  abImgLeft: document.getElementById("abImgLeft"),
  abImgRight: document.getElementById("abImgRight"),
  abOverlay: document.getElementById("abOverlay"),
  abDivider: document.getElementById("abDivider"),
  abKnob: document.getElementById("abKnob"),
  abLabelLeft: document.getElementById("abLabelLeft"),
  abLabelRight: document.getElementById("abLabelRight"),
  abRange: document.getElementById("abRange"),
  abPctLabel: document.getElementById("abPctLabel"),
  abMetricLeft: document.getElementById("abMetricLeft"),
  abMetricRight: document.getElementById("abMetricRight"),
  summaryBody: document.getElementById("summaryBody"),
}};

function panelByKey(key) {{
  return DATA.panels.find((p) => p.key === key) || DATA.panels[0];
}}

function assetUrl(scene, key, src, framing) {{
  const actualSrc = key === "orig" ? "orig" : src;
  return scene.assets[key][actualSrc][framing];
}}

function fmtSigned(v, suffix) {{
  if (v === null || v === undefined) return "N/A";
  const sign = v > 0 ? "+" : "";
  return sign + v.toFixed(suffix === "°" ? 1 : 2) + (suffix || "");
}}

function skinClass(v) {{
  if (v === null || v === undefined) return "";
  if (v < -0.5) return "m-neg";
  if (v >= 0.3) return "m-pos";
  return "m-warn";
}}

function formatMetricsHtml(scene, panel, src) {{
  if (panel.key === "orig") {{
    return `<div class="metrics-row"><span>Mốc gốc: ΔE = 0.00</span><span>Da dL* = 0.00</span><span>Cố định khi đổi Lý Tưởng / BIONZ X</span></div>`;
  }}
  const m = scene.metrics[panel.key];
  const isSim = src === "sim";
  const deOrig = isSim ? m.de_orig_sim : m.de_orig_ideal;
  const skinDL = isSim ? m.skin_dL_sim : m.skin_dL_ideal;
  const skyDH = isSim ? m.sky_dH_sim : m.sky_dH_ideal;
  const clipS07 = isSim ? m.s07_clip_sim : m.s07_clip_ideal;
  return `<div class="metrics-row">
    <span>ΔE vs Gốc: <strong>${{deOrig.toFixed(2)}}</strong></span>
    <span class="${{skinClass(skinDL)}}">Da dL*: <strong>${{fmtSigned(skinDL, "")}}</strong></span>
    <span>Trời dH: <strong>${{fmtSigned(skyDH, "°")}}</strong></span>
    <span>BIONZ 33³ ΔE: <strong>${{m.l33_de.toFixed(3)}}</strong></span>
    <span>Clip S07: <strong>${{clipS07}}</strong></span>
  </div>`;
}}

function buildSummaryTable() {{
  el.summaryBody.innerHTML = DATA.summary.filter((r) => !r.is_orig).map((r) => {{
    const gateHtml = r.all_gates
      ? `<span class="m-pos"><strong>PASS</strong></span>`
      : `<span class="m-neg"><strong>FAIL</strong></span>`;
    const skIdCls = skinClass(r.skin_dL_id);
    const skSmCls = skinClass(r.skin_dL_sim);
    return `<tr>
      <td><strong>${{r.title}}</strong></td>
      <td>${{gateHtml}}</td>
      <td class="num">${{r.min_d.toFixed(4)}} / ${{r.max_step.toFixed(2)}}x</td>
      <td class="num">${{r.bionz_9.toFixed(3)}} / ${{r.bionz_33.toFixed(3)}} / ${{r.rail}}</td>
      <td class="num">${{r.de_orig_id.toFixed(2)}} / ${{r.de_orig_sim.toFixed(2)}}</td>
      <td class="num"><span class="${{skIdCls}}">${{fmtSigned(r.skin_dL_id, "")}}</span> / <span class="${{skSmCls}}">${{fmtSigned(r.skin_dL_sim, "")}}</span></td>
      <td class="num">${{fmtSigned(r.sky_dH_id, "°")}} / ${{fmtSigned(r.sky_dH_sim, "°")}}</td>
      <td class="num">${{fmtSigned(r.fol_dL_id, "")}} / ${{fmtSigned(r.fol_dC_id, "%")}} / ${{fmtSigned(r.fol_dH_id, "°")}}</td>
      <td class="num">${{r.wht_id.toFixed(2)}} / ${{r.wht_sim.toFixed(2)}}</td>
      <td class="num">${{r.s07_id}}/${{r.s07_sim}} px · crush ${{r.crush_id}}/${{r.crush_sim}}</td>
    </tr>`;
  }}).join("");
}}

function updateABPosition(pct) {{
  state.abPos = Math.max(0, Math.min(100, pct));
  el.abOverlay.style.clipPath = `inset(0 ${{100 - state.abPos}}% 0 0)`;
  el.abDivider.style.left = state.abPos + "%";
  el.abKnob.style.left = state.abPos + "%";
  el.abRange.value = String(Math.round(state.abPos));
  el.abPctLabel.textContent = Math.round(state.abPos) + "%";
}}

function render() {{
  const scene = DATA.scenes[state.sceneIdx];

  el.btnModeGrid.classList.toggle("active", state.mode === "grid");
  el.btnModeAB.classList.toggle("active", state.mode === "ab");

  el.btnSrcIdeal.classList.toggle("active", state.src === "ideal");
  el.btnSrcSim.classList.toggle("active-sim", state.src === "sim");

  el.btnFrameFull.classList.toggle("active", state.framing === "full");
  el.btnFrameCrop.classList.toggle("active", state.framing === "crop");

  el.sceneSelect.value = String(state.sceneIdx);
  el.sceneLabel.textContent = `${{state.sceneIdx + 1}}/${{DATA.scenes.length}} · ${{scene.label}}`;
  el.sceneCategory.textContent = `[${{scene.category}}]`;
  el.sceneCropHint.textContent = `crop_hint=${{scene.crop_hint}}`;

  if (state.src === "ideal") {{
    el.activeSrcBadge.className = "tag-mode tag-ideal";
    el.activeSrcBadge.textContent = "Đang xem: Màu Lý Tưởng (33³ LUT)";
  }} else {{
    el.activeSrcBadge.className = "tag-mode tag-sim";
    el.activeSrcBadge.textContent = "Đang xem: Mô Phỏng BIONZ X (a7c_203 — Có Điều Kiện)";
  }}
  el.activeFrameBadge.textContent = state.framing === "full" ? "Khung: Toàn cảnh (1200px)" : "Khung: Crop 1:1 (440×440 PNG)";

  if (state.mode === "grid") {{
    el.gridView.classList.remove("hidden");
    el.abView.classList.remove("active");
    el.gridView.innerHTML = DATA.panels.map((p) => {{
      const imgSrc = assetUrl(scene, p.key, state.src, state.framing);
      const srcNote = p.key === "orig" ? "" : (state.src === "sim" ? " [BIONZ X Sim]" : " [Ideal 33³]");
      return `<article class="card tone-${{p.badge_tone}}">
        <div class="card-head">
          <span class="card-title">${{p.title}}${{srcNote}}</span>
          <span class="badge badge-${{p.badge_tone}}">${{p.badge}}</span>
        </div>
        <div class="img-wrap">
          <img src="${{imgSrc}}" alt="${{p.title}} — ${{scene.id}}" loading="eager">
        </div>
        <div class="card-foot">
          ${{formatMetricsHtml(scene, p, state.src)}}
          <div>${{p.desc}}</div>
        </div>
      </article>`;
    }}).join("");
  }} else {{
    el.gridView.classList.add("hidden");
    el.abView.classList.add("active");
    const pL = panelByKey(state.abLeft);
    const pR = panelByKey(state.abRight);
    el.abLeftSel.value = pL.key;
    el.abRightSel.value = pR.key;
    el.abImgLeft.src = assetUrl(scene, pL.key, state.src, state.framing);
    el.abImgRight.src = assetUrl(scene, pR.key, state.src, state.framing);
    const sTag = state.src === "sim" ? " [BIONZ X Sim]" : " [Ideal 33³]";
    el.abLabelLeft.textContent = "A: " + pL.short + (pL.key === "orig" ? "" : sTag);
    el.abLabelRight.textContent = "B: " + pR.short + (pR.key === "orig" ? "" : sTag);
    el.abMetricLeft.innerHTML = `<strong>Trái (A) — ${{pL.title}}</strong>${{formatMetricsHtml(scene, pL, state.src)}}`;
    el.abMetricRight.innerHTML = `<strong>Phải (B) — ${{pR.title}}</strong>${{formatMetricsHtml(scene, pR, state.src)}}`;
    updateABPosition(state.abPos);
  }}
}}

function init() {{
  DATA.scenes.forEach((sc, idx) => {{
    const opt = document.createElement("option");
    opt.value = String(idx);
    opt.textContent = `${{idx + 1}}. ${{sc.id}} — ${{sc.label}}`;
    el.sceneSelect.appendChild(opt);
  }});
  DATA.panels.forEach((p) => {{
    const optL = document.createElement("option");
    optL.value = p.key;
    optL.textContent = p.title;
    el.abLeftSel.appendChild(optL);
    const optR = document.createElement("option");
    optR.value = p.key;
    optR.textContent = p.title;
    el.abRightSel.appendChild(optR);
  }});

  el.btnModeGrid.addEventListener("click", () => {{ state.mode = "grid"; render(); }});
  el.btnModeAB.addEventListener("click", () => {{ state.mode = "ab"; render(); }});
  el.btnSrcIdeal.addEventListener("click", () => {{ state.src = "ideal"; render(); }});
  el.btnSrcSim.addEventListener("click", () => {{ state.src = "sim"; render(); }});
  el.btnFrameFull.addEventListener("click", () => {{ state.framing = "full"; render(); }});
  el.btnFrameCrop.addEventListener("click", () => {{ state.framing = "crop"; render(); }});
  el.btnPrev.addEventListener("click", () => {{
    state.sceneIdx = (state.sceneIdx - 1 + DATA.scenes.length) % DATA.scenes.length;
    render();
  }});
  el.btnNext.addEventListener("click", () => {{
    state.sceneIdx = (state.sceneIdx + 1) % DATA.scenes.length;
    render();
  }});
  el.sceneSelect.addEventListener("change", (e) => {{
    state.sceneIdx = Number(e.target.value);
    render();
  }});
  el.abLeftSel.addEventListener("change", (e) => {{ state.abLeft = e.target.value; render(); }});
  el.abRightSel.addEventListener("change", (e) => {{ state.abRight = e.target.value; render(); }});
  el.btnSwapAB.addEventListener("click", () => {{
    const tmp = state.abLeft;
    state.abLeft = state.abRight;
    state.abRight = tmp;
    render();
  }});
  document.querySelectorAll(".ab-preset").forEach((btn) => {{
    btn.addEventListener("click", () => {{
      state.abLeft = btn.getAttribute("data-l");
      state.abRight = btn.getAttribute("data-r");
      render();
    }});
  }});
  el.abRange.addEventListener("input", (e) => updateABPosition(Number(e.target.value)));

  let dragging = false;
  function setFromPointer(clientX) {{
    const rect = el.abStage.getBoundingClientRect();
    if (rect.width <= 0) return;
    const pct = ((clientX - rect.left) / rect.width) * 100;
    updateABPosition(pct);
  }}
  el.abStage.addEventListener("pointerdown", (e) => {{
    dragging = true;
    el.abStage.setPointerCapture(e.pointerId);
    setFromPointer(e.clientX);
  }});
  el.abStage.addEventListener("pointermove", (e) => {{
    if (dragging) setFromPointer(e.clientX);
  }});
  el.abStage.addEventListener("pointerup", () => {{ dragging = false; }});
  el.abStage.addEventListener("pointercancel", () => {{ dragging = false; }});

  document.addEventListener("keydown", (e) => {{
    if (e.target && (e.target.tagName === "SELECT" || e.target.tagName === "INPUT")) return;
    const k = e.key.toLowerCase();
    if (k === "m") {{
      state.src = state.src === "ideal" ? "sim" : "ideal";
      render();
    }} else if (k === "c") {{
      state.framing = state.framing === "full" ? "crop" : "full";
      render();
    }} else if (k === "g") {{
      state.mode = "grid";
      render();
    }} else if (k === "s") {{
      state.mode = "ab";
      render();
    }} else if (e.key === "ArrowLeft") {{
      state.sceneIdx = (state.sceneIdx - 1 + DATA.scenes.length) % DATA.scenes.length;
      render();
    }} else if (e.key === "ArrowRight") {{
      state.sceneIdx = (state.sceneIdx + 1) % DATA.scenes.length;
      render();
    }}
  }});

  buildSummaryTable();
  render();
}}

init();
</script>
</body>
</html>
"""


def build_gallery() -> dict[str, Any]:
    if not METRICS_JSON.exists():
        raise FileNotFoundError(f"Missing Phase 14 metrics JSON: {METRICS_JSON}")
    report = json.loads(METRICS_JSON.read_text(encoding="utf-8"))
    profile = load_oracle_profile()

    luts: dict[str, tuple[int, np.ndarray]] = {}
    presets: dict[str, dict[str, Any]] = {}
    for p in PANEL_SPECS:
        if p["key"] == "orig":
            continue
        size, tbl_bgr = load_cube_array(REPO_ROOT / p["cube_rel"])
        luts[p["key"]] = (size, tbl_bgr.reshape(-1, 3).astype(np.float32))
        tdoc = json.loads(Path(p["tables_path"]).read_text(encoding="utf-8"))
        presets[p["key"]] = tdoc["oracle_preset"]

    priority_scenes = [sc for sc in PHASE11_SCENES if str(sc["id"]) in KEY_VISUAL_SCENE_IDS]
    scenes_payload: list[dict[str, Any]] = []
    asset_count = 0

    for sc in priority_scenes:
        sid = str(sc["id"])
        orig = _load_png_float(DATASET_DIR / f"{sid}.png")
        crop_box = _find_smart_crop_box(orig, str(sc["crop_hint"]), crop_size=440)
        sc_dir = ASSETS_DIR / sid

        orig_full_rel = f"assets/{sid}/orig_full.jpg"
        orig_crop_rel = f"assets/{sid}/orig_crop.png"
        _save_jpeg_1200_q94(orig, REVIEW_DIR / orig_full_rel, max_dim=1200)
        _save_crop_png(orig, crop_box, REVIEW_DIR / orig_crop_rel)
        asset_count += 2

        assets_map: dict[str, Any] = {
            "orig": {"orig": {"full": orig_full_rel, "crop": orig_crop_rel}},
        }
        metrics_map: dict[str, Any] = {}

        for p in PANEL_SPECS:
            key = p["key"]
            metrics_map[key] = _extract_scene_metrics(report, p["slug"], sid)
            if key == "orig":
                continue
            size, tbl_f32 = luts[key]
            ideal = _apply_lut_fast_f32(orig, tbl_f32, size)
            sim = apply_bionz_oracle_np(orig, presets[key], profile).astype(np.float32)

            id_full = f"assets/{sid}/{key}_ideal_full.jpg"
            id_crop = f"assets/{sid}/{key}_ideal_crop.png"
            sm_full = f"assets/{sid}/{key}_sim_full.jpg"
            sm_crop = f"assets/{sid}/{key}_sim_crop.png"

            _save_jpeg_1200_q94(ideal, REVIEW_DIR / id_full, max_dim=1200)
            _save_crop_png(ideal, crop_box, REVIEW_DIR / id_crop)
            _save_jpeg_1200_q94(sim, REVIEW_DIR / sm_full, max_dim=1200)
            _save_crop_png(sim, crop_box, REVIEW_DIR / sm_crop)
            asset_count += 4

            assets_map[key] = {
                "ideal": {"full": id_full, "crop": id_crop},
                "sim": {"full": sm_full, "crop": sm_crop},
            }

        scenes_payload.append(
            {
                "id": sid,
                "label": str(sc["label"]),
                "category": str(sc["category"]),
                "crop_hint": str(sc["crop_hint"]),
                "assets": assets_map,
                "metrics": metrics_map,
            }
        )

    payload = {
        "panels": [
            {
                "key": p["key"],
                "slug": p["slug"],
                "title": p["title"],
                "short": p["short"],
                "badge": p["badge"],
                "badge_tone": p["badge_tone"],
                "desc": p["desc"],
            }
            for p in PANEL_SPECS
        ],
        "scenes": scenes_payload,
        "summary": [_extract_summary_row(report, p) for p in PANEL_SPECS],
    }

    html_text = _render_html(payload)
    if re.search(r"https?://", html_text, re.IGNORECASE):
        raise RuntimeError("Offline violation: external http(s):// URL detected in generated index.html!")

    index_path = REVIEW_DIR / "index.html"
    index_path.write_text(html_text, encoding="utf-8", newline="\n")
    print(f"Built offline gallery: {index_path} ({asset_count} assets, {len(scenes_payload)} scenes, 0 external URLs)")
    return {"index_path": str(index_path), "asset_count": asset_count, "scene_count": len(scenes_payload)}


if __name__ == "__main__":
    build_gallery()
