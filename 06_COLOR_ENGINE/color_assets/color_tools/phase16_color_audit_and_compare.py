"""Phase 16 Deep 3-Column Color Audit, Aligned 1:1 Crops, CSV Export & Offline 3-Way Viewer.

Evaluates HOANG CLEAR v5 Commercial and HOANG FL-inspired v5 Soft Film vs JPEG STOCK
across 10 real independent Sony ILCE-7C scenes (read-only PNG/JPG from phase11-dataset
and phase9-dataset), answering all Codex diagnostic items:
  1. Clip254% vs STOCK + per-channel R, G, B clipping % & delta vs STOCK (whites mask & full frame)
  2. Skin cast audit: L*, a*, b*, C*, Hue (deg), dL*, da*, db*, dHue, dE00
  3. Tenengrad attribution: raw Tenengrad, local RMS contrast, P95-P05 tonal span,
     contrast-normalized Tenengrad (Tenengrad / RMS_contrast & sqrt(Tenengrad) / RMS_contrast)
  4. FL shadow softness & depth: L* P05/P10/P20, shadow slope ratio vs STOCK, black-crush % (L* < 2)
  5. Off-grid Tetrahedral vs Phase 15 renderer parity (20k pts + 50k XMP parity) from
     phase16_stress_and_state_audit.py / offgrid_xmp_lut_parity.csv
  6. Synthetic neutral & sky ramp smoothness + gamut boundary stability + CLEAR<->FL separation

Exports:
  - work/HANDOFF_PHASE16_COMPLETE/03_Offline_3Way_Viewer/index.html (+ media 3-col & 1:1 crops)
  - work/HANDOFF_PHASE16_COMPLETE/04_CSV_Verification/per_scene_metrics.csv
  - work/HANDOFF_PHASE16_COMPLETE/04_CSV_Verification/per_region_metrics.csv
  - docs/phase16_verification/per_scene_metrics.csv & per_region_metrics.csv (clean CSV mirror)
  - work/REVIEW_PHASE16_DUAL_LOOK/ (backward-compatible synced review folder)

Pure numpy + Pillow + Python stdlib (zero rawpy, zero CDN links, zero console.log).
REAL CAMERA DEPLOYMENT: NO-GO (ILCE-7C FW 2.03 — PC Simulation Only).
"""
from __future__ import annotations

import csv
import html
import json
import math
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageOps

REPO_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = REPO_ROOT.parent.parent / "work"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.hoang_dual_look_engine import (  # noqa: E402
    CAMERA_FIRMWARE_STATUS,
    HOANGDualLookEngine,
    REAL_CAMERA_DEPLOYMENT,
    sha256_file,
    verify_clear_v5_xmp,
    verify_freeze_integrity,
)

HANDOFF_DIR = WORK_ROOT / "HANDOFF_PHASE16_COMPLETE"
VIEWER_DIR = HANDOFF_DIR / "03_Offline_3Way_Viewer"
VIEWER_MEDIA_DIR = VIEWER_DIR / "media"
VIEWER_CROPS_DIR = VIEWER_MEDIA_DIR / "crops"
CSV_DIR = HANDOFF_DIR / "04_CSV_Verification"
DOCS_VERIF_DIR = REPO_ROOT / "docs" / "phase16_verification"

REVIEW_DIR = WORK_ROOT / "REVIEW_PHASE16_DUAL_LOOK"
PHASE15_METRICS_PATH = WORK_ROOT / "phase15-bzlook-trial" / "bzlook_closeout_metrics.json"
OFFGRID_CSV_PATH = CSV_DIR / "offgrid_xmp_lut_parity.csv"
STRESS_JSON_PATH = CSV_DIR / "stress_10k_and_events.json"

FIRMWARE_CONTEXT = "ILCE-7C PC Simulation Only (target FW 2.03 locked NO-GO; historical OOC dataset)"

SCENES: tuple[dict[str, str], ...] = (
    {
        "id": "S01",
        "title": "Portrait & Pine Forest (V85)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S01_Portrait_Pine_V85.png",
        "domains": "Skin · Hair · Pine forest",
    },
    {
        "id": "S02",
        "title": "Backlit Portrait & Rim Hair (V85)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S02_Backlit_Portrait_V85.png",
        "domains": "Skin · Hair & rim · Foliage",
    },
    {
        "id": "S05",
        "title": "Sunrise Clouds & Valley (T2875)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S05_Sunrise_Clouds_T2875.png",
        "domains": "Sky · Whites · Blue-violet",
    },
    {
        "id": "S06",
        "title": "White Dress & Grass (T2875)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S06_WhiteDress_Grass_T2875.png",
        "domains": "Whites · Skin · Greens",
    },
    {
        "id": "S07",
        "title": "Harsh Sun Sky & Flowers (T2875)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S07_HarshSun_SkyFlowers_T2875.png",
        "domains": "Sky · Highlight roll-off · Flowers",
    },
    {
        "id": "S08",
        "title": "Flower Garden Lace Dress (V85)",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S08_FlowerGarden_LaceDress_V85.png",
        "domains": "Skin · Whites · Blue-violet",
    },
    {
        "id": "S10",
        "title": "Standard Ao Dai & Red Flower",
        "dataset": "phase11-dataset/ooc_jpeg",
        "data_type": "real_sony_a7c_ooc_jpeg_derived_png",
        "rel_path": "phase11-dataset/ooc_jpeg/S10_Standard_AoDai_RedFlower.png",
        "domains": "Skin · Whites · Standard baseline",
    },
    {
        "id": "T05",
        "title": "Ethnic Attire & Foliage (T2875)",
        "dataset": "phase9-dataset/tuning",
        "data_type": "real_sony_a7c_ooc_jpeg",
        "rel_path": "phase9-dataset/tuning/T05.jpg",
        "domains": "Hair/Dark · Foliage · Skin · Indigo attire",
    },
    {
        "id": "V06",
        "title": "Pastel Sunset & Blue Mountains (T2875)",
        "dataset": "phase9-dataset/validation",
        "data_type": "real_sony_a7c_ooc_jpeg",
        "rel_path": "phase9-dataset/validation/V06.jpg",
        "domains": "Sky gradient · Whites · Blue-violet ridges",
    },
    {
        "id": "V11",
        "title": "Golden-Hour Portrait & Blue Sky (V85)",
        "dataset": "phase9-dataset/validation",
        "data_type": "real_sony_a7c_ooc_jpeg",
        "rel_path": "phase9-dataset/validation/V11.jpg",
        "domains": "Skin · Sky · Blue-violet",
    },
)

# Exact aligned 1:1 crop zones (identical (x, y, w, h) across STOCK | CLEAR v5 | FL v5)
DOMAIN_CROP_TARGETS: tuple[dict[str, Any], ...] = (
    {
        "domain": "cheek_forehead_lips",
        "label": "Má, trán và môi (Cheek / Forehead / Lips)",
        "scene_id": "S01",
        "box_xywh": (510, 420, 310, 310),
    },
    {
        "domain": "hair_and_rim",
        "label": "Tóc và viền tóc (Hair & Backlit Rim)",
        "scene_id": "S02",
        "box_xywh": (560, 500, 300, 300),
    },
    {
        "domain": "white_shirt_highlights",
        "label": "Áo trắng và vùng highlight (White Dress Highlights)",
        "scene_id": "S06",
        "box_xywh": (690, 760, 300, 300),
    },
    {
        "domain": "pine_forest_greens",
        "label": "Rừng thông, cây xanh (Pine Forest Greens)",
        "scene_id": "S01",
        "box_xywh": (680, 20, 300, 300),
    },
    {
        "domain": "sky",
        "label": "Bầu trời (Sky Gradient)",
        "scene_id": "V11",
        "box_xywh": (60, 40, 300, 300),
    },
    {
        "domain": "blue_violet_indigo",
        "label": "Lam tím và áo chàm (Blue-Violet Ridge / Indigo)",
        "scene_id": "V06",
        "box_xywh": (760, 560, 300, 300),
    },
)

# Section 5 Community Cross-Comparison Table (exact 4-column matrix)
COMMUNITY_MATRIX: tuple[dict[str, str], ...] = (
    {
        "project": "Sony A7C Open Plugin v1.0 (waisiwei17 · PolyForm NC 1.0.0)",
        "proven": (
            "Chạy trên ILCE-7C FW 2.00 gốc (/version.txt 39119_05.2021111501); có khóa cứng FW 2.00 "
            "và tài liệu/Issue #4 xác nhận FW 2.03 làm gãy offset bộ nhớ của FW 2.00."
        ),
        "unproven": (
            "Không hỗ trợ FW 2.03; chưa có bằng chứng kiểm định thương mại sạch (bị khóa PolyForm NC 1.0.0); "
            "lỗi D-cache 4/5 hook sites & fallback /dev/mmca* trong audit Phase 4/5."
        ),
        "pc_applicable": (
            "Không tái sử dụng mã/binary cho sản phẩm thương mại. Chỉ dùng làm tài liệu cảnh báo "
            "bất tương thích offset FW 2.00 ≠ FW 2.03."
        ),
        "missing": (
            "Giấy phép thương mại (MIT/BSD/Apache), bản đồ offset FW 2.03 sạch, "
            "và kiến trúc userspace không cướp syscall."
        ),
    },
    {
        "project": "AlphaPrism Research · E0888, #1533 & LCC1 (MIT)",
        "proven": (
            "E0888 ghi nhận biên lai phần cứng ILCE-7C FW 2.03 cho FilmSimulations.mod / ModsTabLook; "
            "định dạng .bzlook (BZLK v1, 2,555 B, CRC32) đóng gói sạch 2 look của chúng ta ở mức L1 offline."
        ),
        "unproven": (
            "LCC1 (commit 69cbf6918) vẫn còn Open Items cho BIONZ_CC_CH_COEF8 & BIONZ_CC_CH_LUT3D (lỗi chroma); "
            "#1533 chưa có bằng chứng công khai đóng kín toàn bộ sync Still/ARW độc lập cho dự án chúng ta (isp_sync_gate=0)."
        ),
        "pc_applicable": (
            "Tái sử dụng chuẩn định dạng .bzlook & bionz-cli preset-eval --lint-only để kiểm định ngoại tuyến "
            "(giấy phép MIT sạch thương mại)."
        ),
        "missing": (
            "Đóng dứt điểm coef8/lut3d_hw trên LCC1, kiểm chứng độc lập đồng bộ Still ARW+JPEG "
            "trên thân máy test riêng, và quy trình cứu máy soft-brick A7C."
        ),
    },
    {
        "project": "BIONZ Look Lab (apps/isp-studio · f41c54f · MIT)",
        "proven": (
            "Mô phỏng số nguyên 16 tầng trên PC + phân rã .cube -> EC/FC + CCM Q10 + RefAdr 5x9x9 "
            "(9³ mean ΔE00 0.979 CLEAR / 0.762 FL; 33³ mean 0.974 / 0.793; 0/0 rail hits)."
        ),
        "unproven": (
            "5/16 tầng pipeline (tầng 4, 7, 10, 14, 15) vẫn được ghi nhãn 'assumptions'; "
            "tham số Still (cam_to_srgb, STILL_STANDARD_FC, dcv_psf) hiệu chuẩn chính trên ILCE-6400, chưa hiệu chuẩn trên cặp ARW+JPG A7C của ta."
        ),
        "pc_applicable": (
            "Dùng ngay trên PC làm bộ đối chứng ngoại tuyến (bionz-cli still-eval / preset-eval) "
            "để so sánh sai số lượng tử hóa so với LUT 33³ chuẩn."
        ),
        "missing": (
            "Bộ cặp ảnh kỹ thuật ARW+JPEG chuẩn (ColorChecker, trung tính, WB cố định) từ A7C FW 2.03 "
            "để hiệu chuẩn lại cam_to_srgb / STILL_STANDARD_FC."
        ),
    },
    {
        "project": "ABayCine (tinthien7918 · FW 2.02/2.03 LUT Studio & LookPicker)",
        "proven": (
            "Kho gốc gắn nhãn MIT và cung cấp công cụ web LUT Studio / quản lý FW 2.02/2.03; "
            "audit Phase 5 xác nhận trên FW 2.03 fw203_manager.py chủ động bỏ qua .ko (-EBADF, 0% tác dụng màu)."
        ),
        "unproven": (
            "Không chứng minh được áp 3D LUT sạch trên A7C FW 2.03 thật; "
            "lưu ý kiểm toán pháp lý Phase 4/5 phát hiện xung đột giấy phép (gắn nhãn MIT ở gốc nhưng chứa mã dẫn xuất PolyForm NC / blob GPL thiếu nguồn)."
        ),
        "pc_applicable": (
            "Không khuyến nghị nhập mã trực tiếp. Toàn bộ engine PC của chúng ta tự viết sạch 100% "
            "(numpy + Pillow, nội suy tứ diện 6-simplex không dính lỗi zvlook.js)."
        ),
        "missing": (
            "Xác minh chuỗi giấy phép nguồn sạch (provenance) và bằng chứng áp LUT phần cứng thực tế trên FW 2.03."
        ),
    },
    {
        "project": "Báo cáo chính thức A7C FW 2.03 (pmca-console / service shell)",
        "proven": (
            "pmca-console truy cập được service shell chỉ-đọc trên ILCE-7C FW 2.03; "
            "các RAM mod biên dịch cho FW 2.00 không tương thích nhị phân với FW 2.03."
        ),
        "unproven": (
            "Service shell không chứng minh an toàn ghi RAM/Flash, không giải bài toán PA shift theo thân máy, "
            "và không cung cấp cơ chế cứu máy soft-brick."
        ),
        "pc_applicable": (
            "Không chạy lệnh USB/camera trong pipeline PC Phase 16. Giữ tách biệt tuyệt đối: "
            "PC xử lý bằng Lightroom/ACR (CLEAR v5 XMP) + Python Dual Look Engine."
        ),
        "missing": (
            "Thân máy test tách biệt, hướng dẫn khôi phục soft-brick A7C đã kiểm chứng độc lập, "
            "và hoàn tất Gate A–F trước khi xem xét bất kỳ thử nghiệm nào."
        ),
    },
)


def srgb_to_lab_d65(rgb: np.ndarray) -> np.ndarray:
    """Vectorized sRGB [0..1] -> CIELAB (D65) in float32."""
    c = np.clip(np.asarray(rgb, dtype=np.float32), 0.0, 1.0)
    lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = lin[..., 0], lin[..., 1], lin[..., 2]
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / np.float32(0.95047)
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / np.float32(1.08883)

    eps = np.float32((6.0 / 29.0) ** 3)
    kappa = np.float32((29.0 / 6.0) ** 2 / 3.0)
    off = np.float32(4.0 / 29.0)

    def f(t: np.ndarray) -> np.ndarray:
        return np.where(t > eps, np.cbrt(np.maximum(t, 0.0)), kappa * t + off)

    fx, fy, fz = f(x), f(y), f(z)
    L = 116.0 * fy - 16.0
    a = 500.0 * (fx - fy)
    bb = 200.0 * (fy - fz)
    return np.stack([L, a, bb], axis=-1).astype(np.float32)


def delta_e_2000(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """Vectorized CIEDE2000 (kL=kC=kH=1)."""
    l1 = lab1[..., 0].astype(np.float64)
    a1 = lab1[..., 1].astype(np.float64)
    b1 = lab1[..., 2].astype(np.float64)
    l2 = lab2[..., 0].astype(np.float64)
    a2 = lab2[..., 1].astype(np.float64)
    b2 = lab2[..., 2].astype(np.float64)

    c1_raw = np.hypot(a1, b1)
    c2_raw = np.hypot(a2, b2)
    cmean = 0.5 * (c1_raw + c2_raw)
    cmean7 = cmean ** 7
    p25_7 = 25.0 ** 7
    g = 0.5 * (1.0 - np.sqrt(cmean7 / (cmean7 + p25_7 + 1e-30)))

    a1p = (1.0 + g) * a1
    a2p = (1.0 + g) * a2
    c1p = np.hypot(a1p, b1)
    c2p = np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360.0
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360.0

    cprod = c1p * c2p
    dh = h2p - h1p
    dhp = np.where(
        cprod == 0.0,
        0.0,
        np.where(np.abs(dh) <= 180.0, dh, np.where(dh > 180.0, dh - 360.0, dh + 360.0)),
    )
    hsum = h1p + h2p
    hbar = np.where(
        cprod == 0.0,
        hsum,
        np.where(np.abs(dh) <= 180.0, 0.5 * hsum, np.where(hsum < 360.0, 0.5 * (hsum + 360.0), 0.5 * (hsum - 360.0))),
    )

    t = (
        1.0
        - 0.17 * np.cos(np.radians(hbar - 30.0))
        + 0.24 * np.cos(np.radians(2.0 * hbar))
        + 0.32 * np.cos(np.radians(3.0 * hbar + 6.0))
        - 0.20 * np.cos(np.radians(4.0 * hbar - 63.0))
    )
    lbar = 0.5 * (l1 + l2)
    cbar = 0.5 * (c1p + c2p)
    cbar7 = cbar ** 7
    sl = 1.0 + (0.015 * (lbar - 50.0) ** 2) / np.sqrt(20.0 + (lbar - 50.0) ** 2)
    sc = 1.0 + 0.045 * cbar
    sh = 1.0 + 0.015 * cbar * t
    theta = 30.0 * np.exp(-((hbar - 275.0) / 25.0) ** 2)
    rt = -2.0 * np.sqrt(cbar7 / (cbar7 + p25_7 + 1e-30)) * np.sin(np.radians(2.0 * theta))

    dl = (l2 - l1) / sl
    dc = (c2p - c1p) / sc
    dh_term = (2.0 * np.sqrt(np.maximum(cprod, 0.0)) * np.sin(np.radians(0.5 * dhp))) / sh
    return np.sqrt(np.maximum(0.0, dl * dl + dc * dc + dh_term * dh_term + rt * dc * dh_term)).astype(np.float32)


def circular_mean_deg(angles_deg: np.ndarray) -> float:
    rad = np.radians(angles_deg.astype(np.float64))
    return float(math.degrees(math.atan2(float(np.mean(np.sin(rad))), float(np.mean(np.cos(rad))))) % 360.0)


def wrap_hue_diff(h_to: np.ndarray | float, h_from: np.ndarray | float) -> Any:
    return ((h_to - h_from + 180.0) % 360.0) - 180.0


def lch_from_lab(lab: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    L = lab[..., 0]
    C = np.hypot(lab[..., 1], lab[..., 2])
    h = np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360.0
    return L, C, h


def luma_rec709(rgb: np.ndarray) -> np.ndarray:
    return (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]).astype(np.float32)


def tenengrad_map(rgb: np.ndarray) -> np.ndarray:
    """Sobel gradient energy map on Rec.709 encoded luma."""
    y = luma_rec709(rgb)
    p = np.pad(y, 1, mode="edge")
    gx = (p[:-2, 2:] + 2.0 * p[1:-1, 2:] + p[2:, 2:]) - (p[:-2, :-2] + 2.0 * p[1:-1, :-2] + p[2:, :-2])
    gy = (p[2:, :-2] + 2.0 * p[2:, 1:-1] + p[2:, 2:]) - (p[:-2, :-2] + 2.0 * p[:-2, 1:-1] + p[:-2, 2:])
    return gx * gx + gy * gy


def build_domain_masks(lab_orig: np.ndarray) -> dict[str, np.ndarray]:
    H, W = lab_orig.shape[:2]
    L, C, h = lch_from_lab(lab_orig)
    upper = np.zeros((H, W), dtype=bool)
    upper[: int(H * 0.55), :] = True
    return {
        "skin": (h >= 15.0) & (h <= 52.0) & (L >= 32.0) & (L <= 86.0) & (C >= 8.0) & (C <= 45.0),
        "whites": (L >= 80.0) & (C <= 6.0),
        "hair_dark": (L >= 4.0) & (L <= 30.0) & (C <= 20.0),
        "pine_forest": (h >= 85.0) & (h <= 165.0) & (L >= 12.0) & (L <= 72.0) & (C >= 8.0),
        "sky": upper & (h >= 195.0) & (h <= 275.0) & (L >= 45.0) & (L <= 96.0) & (C >= 5.0),
        "blue_violet": (h >= 255.0) & (h <= 325.0) & (L >= 20.0) & (L <= 92.0) & (C >= 8.0),
    }


def _r(val: float, digits: int = 3) -> float:
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"Non-finite metric value: {fv!r}")
    return round(fv, digits)


def _clip_stats(arr_flat: np.ndarray) -> dict[str, float]:
    """Compute any-channel and per-channel R/G/B clipping % at >= 254/255."""
    th = np.float32(254.0 / 255.0)
    pure = np.float32(254.5 / 255.0)
    return {
        "any254_pct": _r(100.0 * float(np.mean(np.any(arr_flat >= th, axis=-1))), 3),
        "r254_pct": _r(100.0 * float(np.mean(arr_flat[..., 0] >= th)), 3),
        "g254_pct": _r(100.0 * float(np.mean(arr_flat[..., 1] >= th)), 3),
        "b254_pct": _r(100.0 * float(np.mean(arr_flat[..., 2] >= th)), 3),
        "pure255_pct": _r(100.0 * float(np.mean(np.all(arr_flat >= pure, axis=-1))), 3),
    }


def _save_preview_jpg(arr: np.ndarray, path: Path, max_edge: int = 1120) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray(np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8), mode="RGB")
    if max(im.size) > max_edge:
        im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
    im.save(path, format="JPEG", quality=90, subsampling=0)


def _save_3col_strip(orig: np.ndarray, clear: np.ndarray, fl: np.ndarray, path: Path, max_panel_edge: int = 800, is_png: bool = False) -> None:
    def _panel(a: np.ndarray) -> Image.Image:
        im = Image.fromarray(np.clip(np.rint(a * 255.0), 0, 255).astype(np.uint8), mode="RGB")
        if max_panel_edge > 0 and max(im.size) > max_panel_edge:
            im.thumbnail((max_panel_edge, max_panel_edge), Image.Resampling.LANCZOS)
        return im

    panels = [
        ("JPEG STOCK", _panel(orig)),
        ("CLEAR v5", _panel(clear)),
        ("FL v5 SOFT FILM", _panel(fl)),
    ]
    pw, ph = panels[0][1].size
    bar_h = 28
    gap = 6
    canvas = Image.new("RGB", (pw * 3 + gap * 2, ph + bar_h), (16, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for i, (label, pim) in enumerate(panels):
        x0 = i * (pw + gap)
        canvas.paste(pim, (x0, bar_h))
        draw.text((x0 + 8, 8), label, fill=(238, 240, 245))
    path.parent.mkdir(parents=True, exist_ok=True)
    if is_png:
        canvas.save(path, format="PNG")
    else:
        canvas.save(path, format="JPEG", quality=90, subsampling=0)


def _save_png(arr: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    im = Image.fromarray(np.clip(np.rint(arr * 255.0), 0, 255).astype(np.uint8), mode="RGB")
    im.save(path, format="PNG")


def _tenengrad_and_contrast_stats(rgb_sub: np.ndarray, ten_sub: np.ndarray, L_sub: np.ndarray) -> dict[str, float]:
    y_sub = luma_rec709(rgb_sub) if rgb_sub.ndim == 3 else (
        0.2126 * rgb_sub[:, 0] + 0.7152 * rgb_sub[:, 1] + 0.0722 * rgb_sub[:, 2]
    )
    ten_mean = float(np.mean(ten_sub))
    rms = float(np.std(y_sub))
    p95 = float(np.percentile(L_sub, 95))
    p05 = float(np.percentile(L_sub, 5))
    span = p95 - p05
    ten_over_rms = ten_mean / max(rms, 1e-6)
    sqrt_ten_over_rms = math.sqrt(max(ten_mean, 0.0)) / max(rms, 1e-6)
    ten_over_rms2 = ten_mean / max(rms * rms, 1e-6)
    return {
        "tenengrad": _r(ten_mean, 6),
        "rms_contrast": _r(rms, 5),
        "tonal_span_p95_p05": _r(span, 2),
        "tenengrad_over_rms": _r(ten_over_rms, 6),
        "sqrt_tenengrad_over_rms": _r(sqrt_ten_over_rms, 4),
        "tenengrad_over_rms2": _r(ten_over_rms2, 4),
    }


def measure_scene_6domains(
    orig: np.ndarray,
    clear: np.ndarray,
    fl: np.ndarray,
) -> dict[str, Any]:
    lab_o = srgb_to_lab_d65(orig)
    lab_c = srgb_to_lab_d65(clear)
    lab_f = srgb_to_lab_d65(fl)

    Lo, Co, ho = lch_from_lab(lab_o)
    Lc, Cc, hc = lch_from_lab(lab_c)
    Lf, Cf, hf = lch_from_lab(lab_f)

    de_oc = delta_e_2000(lab_o, lab_c)
    de_of = delta_e_2000(lab_o, lab_f)
    de_cf = delta_e_2000(lab_c, lab_f)

    ten_o = tenengrad_map(orig)
    ten_c = tenengrad_map(clear)
    ten_f = tenengrad_map(fl)

    # Full-frame clipping stats + delta vs STOCK
    fc_o = _clip_stats(orig.reshape(-1, 3))
    fc_c = _clip_stats(clear.reshape(-1, 3))
    fc_f = _clip_stats(fl.reshape(-1, 3))

    masks = build_domain_masks(lab_o)
    out: dict[str, Any] = {
        "global_de00_clear_vs_orig": _r(np.mean(de_oc)),
        "global_de00_fl_vs_orig": _r(np.mean(de_of)),
        "global_de00_clear_vs_fl": _r(np.mean(de_cf)),
        "frame_clip": {
            "orig": fc_o,
            "clear": fc_c,
            "fl": fc_f,
            "clear_dR_clip_pct": _r(fc_c["r254_pct"] - fc_o["r254_pct"], 3),
            "clear_dG_clip_pct": _r(fc_c["g254_pct"] - fc_o["g254_pct"], 3),
            "clear_dB_clip_pct": _r(fc_c["b254_pct"] - fc_o["b254_pct"], 3),
            "fl_dR_clip_pct": _r(fc_f["r254_pct"] - fc_o["r254_pct"], 3),
            "fl_dG_clip_pct": _r(fc_f["g254_pct"] - fc_o["g254_pct"], 3),
            "fl_dB_clip_pct": _r(fc_f["b254_pct"] - fc_o["b254_pct"], 3),
        },
    }

    # 1. Skin (Q2: L*, a*, b*, C*, Hue, ΔL*, Δa*, Δb*, Δh, ΔE00)
    m = masks["skin"]
    n = int(np.sum(m))
    if n >= 500:
        oh, ch, fh = circular_mean_deg(ho[m]), circular_mean_deg(hc[m]), circular_mean_deg(hf[m])
        oLab = [float(np.mean(Lo[m])), float(np.mean(lab_o[..., 1][m])), float(np.mean(lab_o[..., 2][m]))]
        cLab = [float(np.mean(Lc[m])), float(np.mean(lab_c[..., 1][m])), float(np.mean(lab_c[..., 2][m]))]
        fLab = [float(np.mean(Lf[m])), float(np.mean(lab_f[..., 1][m])), float(np.mean(lab_f[..., 2][m]))]
        out["skin"] = {
            "valid": True, "n_px": n,
            "orig_Lab": [_r(v, 2) for v in oLab],
            "clear_Lab": [_r(v, 2) for v in cLab],
            "fl_Lab": [_r(v, 2) for v in fLab],
            "clear_dL": _r(cLab[0] - oLab[0], 2), "clear_da": _r(cLab[1] - oLab[1], 2), "clear_db": _r(cLab[2] - oLab[2], 2),
            "fl_dL": _r(fLab[0] - oLab[0], 2), "fl_da": _r(fLab[1] - oLab[1], 2), "fl_db": _r(fLab[2] - oLab[2], 2),
            "orig_hue_deg": _r(oh, 2), "clear_hue_deg": _r(ch, 2), "fl_hue_deg": _r(fh, 2),
            "clear_dHue_deg": _r(wrap_hue_diff(ch, oh), 2), "fl_dHue_deg": _r(wrap_hue_diff(fh, oh), 2),
            "orig_C": _r(np.mean(Co[m]), 2), "clear_C": _r(np.mean(Cc[m]), 2), "fl_C": _r(np.mean(Cf[m]), 2),
            "clear_de00": _r(np.mean(de_oc[m])), "fl_de00": _r(np.mean(de_of[m])),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["skin"] = {"valid": False, "n_px": n}

    # 2. Whites / Highlights (Q1: per-channel R, G, B clip + delta vs STOCK)
    m = masks["whites"]
    n = int(np.sum(m))
    if n >= 500:
        wc_o = _clip_stats(orig[m])
        wc_c = _clip_stats(clear[m])
        wc_f = _clip_stats(fl[m])
        out["whites"] = {
            "valid": True, "n_px": n,
            "orig_C": _r(np.mean(Co[m]), 2), "clear_C": _r(np.mean(Cc[m]), 2), "fl_C": _r(np.mean(Cf[m]), 2),
            "orig_clip254_pct": wc_o["any254_pct"],
            "clear_clip254_pct": wc_c["any254_pct"],
            "fl_clip254_pct": wc_f["any254_pct"],
            "orig_r_clip254_pct": wc_o["r254_pct"], "orig_g_clip254_pct": wc_o["g254_pct"], "orig_b_clip254_pct": wc_o["b254_pct"],
            "clear_r_clip254_pct": wc_c["r254_pct"], "clear_g_clip254_pct": wc_c["g254_pct"], "clear_b_clip254_pct": wc_c["b254_pct"],
            "fl_r_clip254_pct": wc_f["r254_pct"], "fl_g_clip254_pct": wc_f["g254_pct"], "fl_b_clip254_pct": wc_f["b254_pct"],
            "clear_dR_clip_pct": _r(wc_c["r254_pct"] - wc_o["r254_pct"], 3),
            "clear_dG_clip_pct": _r(wc_c["g254_pct"] - wc_o["g254_pct"], 3),
            "clear_dB_clip_pct": _r(wc_c["b254_pct"] - wc_o["b254_pct"], 3),
            "fl_dR_clip_pct": _r(wc_f["r254_pct"] - wc_o["r254_pct"], 3),
            "fl_dG_clip_pct": _r(wc_f["g254_pct"] - wc_o["g254_pct"], 3),
            "fl_dB_clip_pct": _r(wc_f["b254_pct"] - wc_o["b254_pct"], 3),
            "orig_pure255_pct": wc_o["pure255_pct"],
            "clear_pure255_pct": wc_c["pure255_pct"],
            "fl_pure255_pct": wc_f["pure255_pct"],
            "orig_rolloff_p99_p90": _r(float(np.percentile(Lo[m], 99) - np.percentile(Lo[m], 90)), 2),
            "clear_rolloff_p99_p90": _r(float(np.percentile(Lc[m], 99) - np.percentile(Lc[m], 90)), 2),
            "fl_rolloff_p99_p90": _r(float(np.percentile(Lf[m], 99) - np.percentile(Lf[m], 90)), 2),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["whites"] = {"valid": False, "n_px": n}

    # 3. Hair / Dark detail (Q3: Tenengrad vs RMS contrast + Q4: L* P05/P10/P20, slope, crush L*<2)
    m = masks["hair_dark"]
    n = int(np.sum(m))
    if n >= 500:
        to_stats = _tenengrad_and_contrast_stats(orig[m], ten_o[m], Lo[m])
        tc_stats = _tenengrad_and_contrast_stats(clear[m], ten_c[m], Lc[m])
        tf_stats = _tenengrad_and_contrast_stats(fl[m], ten_f[m], Lf[m])
        o_p05, o_p10, o_p20 = float(np.percentile(Lo[m], 5)), float(np.percentile(Lo[m], 10)), float(np.percentile(Lo[m], 20))
        c_p05, c_p10, c_p20 = float(np.percentile(Lc[m], 5)), float(np.percentile(Lc[m], 10)), float(np.percentile(Lc[m], 20))
        f_p05, f_p10, f_p20 = float(np.percentile(Lf[m], 5)), float(np.percentile(Lf[m], 10)), float(np.percentile(Lf[m], 20))
        o_slope = max(o_p20 - o_p05, 1e-6)
        crush_th = np.float32(2.0 / 255.0)
        out["hair_dark"] = {
            "valid": True, "n_px": n,
            "orig_tenengrad": to_stats["tenengrad"],
            "clear_tenengrad": tc_stats["tenengrad"],
            "fl_tenengrad": tf_stats["tenengrad"],
            "orig_rms_contrast": to_stats["rms_contrast"],
            "clear_rms_contrast": tc_stats["rms_contrast"],
            "fl_rms_contrast": tf_stats["rms_contrast"],
            "orig_tonal_span_p95_p05": to_stats["tonal_span_p95_p05"],
            "clear_tonal_span_p95_p05": tc_stats["tonal_span_p95_p05"],
            "fl_tonal_span_p95_p05": tf_stats["tonal_span_p95_p05"],
            "orig_tenengrad_over_rms": to_stats["tenengrad_over_rms"],
            "clear_tenengrad_over_rms": tc_stats["tenengrad_over_rms"],
            "fl_tenengrad_over_rms": tf_stats["tenengrad_over_rms"],
            "orig_sqrt_tenengrad_over_rms": to_stats["sqrt_tenengrad_over_rms"],
            "clear_sqrt_tenengrad_over_rms": tc_stats["sqrt_tenengrad_over_rms"],
            "fl_sqrt_tenengrad_over_rms": tf_stats["sqrt_tenengrad_over_rms"],
            "clear_sharpness_retention_pct": _r(100.0 * tc_stats["tenengrad"] / max(to_stats["tenengrad"], 1e-9), 2),
            "fl_sharpness_retention_pct": _r(100.0 * tf_stats["tenengrad"] / max(to_stats["tenengrad"], 1e-9), 2),
            "clear_norm_sharpness_retention_pct": _r(100.0 * tc_stats["tenengrad_over_rms"] / max(to_stats["tenengrad_over_rms"], 1e-9), 2),
            "fl_norm_sharpness_retention_pct": _r(100.0 * tf_stats["tenengrad_over_rms"] / max(to_stats["tenengrad_over_rms"], 1e-9), 2),
            "clear_sqrt_norm_retention_pct": _r(100.0 * tc_stats["sqrt_tenengrad_over_rms"] / max(to_stats["sqrt_tenengrad_over_rms"], 1e-9), 2),
            "fl_sqrt_norm_retention_pct": _r(100.0 * tf_stats["sqrt_tenengrad_over_rms"] / max(to_stats["sqrt_tenengrad_over_rms"], 1e-9), 2),
            "orig_shadow_floor_L_p05": _r(o_p05, 2), "orig_shadow_L_p10": _r(o_p10, 2), "orig_shadow_L_p20": _r(o_p20, 2),
            "clear_shadow_floor_L_p05": _r(c_p05, 2), "clear_shadow_L_p10": _r(c_p10, 2), "clear_shadow_L_p20": _r(c_p20, 2),
            "fl_shadow_floor_L_p05": _r(f_p05, 2), "fl_shadow_L_p10": _r(f_p10, 2), "fl_shadow_L_p20": _r(f_p20, 2),
            "clear_shadow_slope_ratio": _r((c_p20 - c_p05) / o_slope, 3),
            "fl_shadow_slope_ratio": _r((f_p20 - f_p05) / o_slope, 3),
            "orig_black_crush_L_lt_2_pct": _r(100.0 * float(np.mean(Lo[m] < 2.0)), 3),
            "clear_black_crush_L_lt_2_pct": _r(100.0 * float(np.mean(Lc[m] < 2.0)), 3),
            "fl_black_crush_L_lt_2_pct": _r(100.0 * float(np.mean(Lf[m] < 2.0)), 3),
            "orig_black_crush_pct": _r(100.0 * float(np.mean(np.all(orig[m] <= crush_th, axis=-1))), 3),
            "clear_black_crush_pct": _r(100.0 * float(np.mean(np.all(clear[m] <= crush_th, axis=-1))), 3),
            "fl_black_crush_pct": _r(100.0 * float(np.mean(np.all(fl[m] <= crush_th, axis=-1))), 3),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["hair_dark"] = {"valid": False, "n_px": n}

    # 4. Pine Forest / Greens
    m = masks["pine_forest"]
    n = int(np.sum(m))
    if n >= 500:
        oh, ch, fh = circular_mean_deg(ho[m]), circular_mean_deg(hc[m]), circular_mean_deg(hf[m])
        oc, cc, fc = float(np.mean(Co[m])), float(np.mean(Cc[m])), float(np.mean(Cf[m]))
        out["pine_forest"] = {
            "valid": True, "n_px": n,
            "orig_hue_deg": _r(oh, 2), "clear_hue_deg": _r(ch, 2), "fl_hue_deg": _r(fh, 2),
            "clear_dHue_deg": _r(wrap_hue_diff(ch, oh), 2), "fl_dHue_deg": _r(wrap_hue_diff(fh, oh), 2),
            "orig_C": _r(oc, 2), "clear_C": _r(cc, 2), "fl_C": _r(fc, 2),
            "clear_dC_pct": _r(100.0 * (cc - oc) / max(oc, 1e-6), 2),
            "fl_dC_pct": _r(100.0 * (fc - oc) / max(oc, 1e-6), 2),
            "clear_de00": _r(np.mean(de_oc[m])), "fl_de00": _r(np.mean(de_of[m])),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["pine_forest"] = {"valid": False, "n_px": n}

    # 5. Sky & gradient smoothness
    m = masks["sky"]
    n = int(np.sum(m))
    if n >= 500:
        oh, ch, fh = circular_mean_deg(ho[m]), circular_mean_deg(hc[m]), circular_mean_deg(hf[m])
        pair_m = m[:, :-1] & m[:, 1:]
        if int(np.sum(pair_m)) >= 100:
            step_o = delta_e_2000(lab_o[:, :-1], lab_o[:, 1:])
            smooth_p = pair_m & (step_o <= 1.5)
            if int(np.sum(smooth_p)) >= 50:
                step_c = delta_e_2000(lab_c[:, :-1], lab_c[:, 1:])
                step_f = delta_e_2000(lab_f[:, :-1], lab_f[:, 1:])
                op95 = max(float(np.percentile(step_o[smooth_p], 95)), 1e-6)
                cp95 = float(np.percentile(step_c[smooth_p], 95))
                fp95 = float(np.percentile(step_f[smooth_p], 95))
                cmax = float(np.max(step_c[smooth_p]))
                fmax = float(np.max(step_f[smooth_p]))
            else:
                op95 = cp95 = fp95 = cmax = fmax = 0.0
        else:
            op95 = cp95 = fp95 = cmax = fmax = 0.0
        b_th = np.float32(254.0 / 255.0)
        out["sky"] = {
            "valid": True, "n_px": n,
            "orig_hue_deg": _r(oh, 2), "clear_hue_deg": _r(ch, 2), "fl_hue_deg": _r(fh, 2),
            "clear_dHue_deg": _r(wrap_hue_diff(ch, oh), 2), "fl_dHue_deg": _r(wrap_hue_diff(fh, oh), 2),
            "orig_C": _r(np.mean(Co[m]), 2), "clear_C": _r(np.mean(Cc[m]), 2), "fl_C": _r(np.mean(Cf[m]), 2),
            "orig_b_clip254_pct": _r(100.0 * float(np.mean(orig[m][..., 2] >= b_th)), 3),
            "clear_b_clip254_pct": _r(100.0 * float(np.mean(clear[m][..., 2] >= b_th)), 3),
            "fl_b_clip254_pct": _r(100.0 * float(np.mean(fl[m][..., 2] >= b_th)), 3),
            "smooth_step_p95_orig": _r(op95, 3),
            "smooth_step_p95_clear": _r(cp95, 3),
            "smooth_step_p95_fl": _r(fp95, 3),
            "smooth_step_ratio_clear": _r(cp95 / max(op95, 1e-6), 3) if op95 > 0 else 1.0,
            "smooth_step_ratio_fl": _r(fp95 / max(op95, 1e-6), 3) if op95 > 0 else 1.0,
            "smooth_step_max_clear": _r(cmax, 3),
            "smooth_step_max_fl": _r(fmax, 3),
            "clear_de00": _r(np.mean(de_oc[m])), "fl_de00": _r(np.mean(de_of[m])),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["sky"] = {"valid": False, "n_px": n}

    # 6. Blue-violet / purple
    m = masks["blue_violet"]
    n = int(np.sum(m))
    if n >= 300:
        oh, ch, fh = circular_mean_deg(ho[m]), circular_mean_deg(hc[m]), circular_mean_deg(hf[m])
        dh_c = wrap_hue_diff(hc[m], ho[m])
        dh_f = wrap_hue_diff(hf[m], ho[m])
        clip_th = np.float32(254.0 / 255.0)
        clip_c = np.any(clear[m] >= clip_th, axis=-1)
        clip_f = np.any(fl[m] >= clip_th, axis=-1)
        out["blue_violet"] = {
            "valid": True, "n_px": n,
            "orig_hue_deg": _r(oh, 2), "clear_hue_deg": _r(ch, 2), "fl_hue_deg": _r(fh, 2),
            "clear_abs_dHue_mean": _r(np.mean(np.abs(dh_c)), 2),
            "fl_abs_dHue_mean": _r(np.mean(np.abs(dh_f)), 2),
            "clear_max_dHue_abs": _r(np.max(np.abs(dh_c)), 2),
            "fl_max_dHue_abs": _r(np.max(np.abs(dh_f)), 2),
            "orig_C": _r(np.mean(Co[m]), 2), "clear_C": _r(np.mean(Cc[m]), 2), "fl_C": _r(np.mean(Cf[m]), 2),
            "clear_clip254_pct": _r(100.0 * float(np.mean(clip_c)), 3),
            "fl_clip254_pct": _r(100.0 * float(np.mean(clip_f)), 3),
            "clear_purple_cast_guard_pct": _r(100.0 * float(np.mean((dh_c > 10.0) | clip_c)), 3),
            "fl_purple_cast_guard_pct": _r(100.0 * float(np.mean((dh_f > 10.0) | clip_f)), 3),
            "clear_de00": _r(np.mean(de_oc[m])), "fl_de00": _r(np.mean(de_of[m])),
            "clear_vs_fl_de00": _r(np.mean(de_cf[m])),
        }
    else:
        out["blue_violet"] = {"valid": False, "n_px": n}

    return out


def measure_crop_region(orig_crop: np.ndarray, clear_crop: np.ndarray, fl_crop: np.ndarray) -> dict[str, dict[str, Any]]:
    lab_o = srgb_to_lab_d65(orig_crop)
    lab_c = srgb_to_lab_d65(clear_crop)
    lab_f = srgb_to_lab_d65(fl_crop)
    Lo, Co, ho = lch_from_lab(lab_o)
    Lc, Cc, hc = lch_from_lab(lab_c)
    Lf, Cf, hf = lch_from_lab(lab_f)

    de_oc = delta_e_2000(lab_o, lab_c)
    de_of = delta_e_2000(lab_o, lab_f)
    de_cf = delta_e_2000(lab_c, lab_f)
    mean_cf = _r(np.mean(de_cf), 3)

    to = _tenengrad_and_contrast_stats(orig_crop, tenengrad_map(orig_crop), Lo)
    tc = _tenengrad_and_contrast_stats(clear_crop, tenengrad_map(clear_crop), Lc)
    tf = _tenengrad_and_contrast_stats(fl_crop, tenengrad_map(fl_crop), Lf)

    co = _clip_stats(orig_crop.reshape(-1, 3))
    cc = _clip_stats(clear_crop.reshape(-1, 3))
    cf = _clip_stats(fl_crop.reshape(-1, 3))

    oh_m = circular_mean_deg(ho.reshape(-1))
    ch_m = circular_mean_deg(hc.reshape(-1))
    fh_m = circular_mean_deg(hf.reshape(-1))

    o_p05, o_p10, o_p20 = float(np.percentile(Lo, 5)), float(np.percentile(Lo, 10)), float(np.percentile(Lo, 20))
    c_p05, c_p10, c_p20 = float(np.percentile(Lc, 5)), float(np.percentile(Lc, 10)), float(np.percentile(Lc, 20))
    f_p05, f_p10, f_p20 = float(np.percentile(Lf, 5)), float(np.percentile(Lf, 10)), float(np.percentile(Lf, 20))
    o_slope = max(o_p20 - o_p05, 1e-6)

    oLab = [float(np.mean(Lo)), float(np.mean(lab_o[..., 1])), float(np.mean(lab_o[..., 2]))]
    cLab = [float(np.mean(Lc)), float(np.mean(lab_c[..., 1])), float(np.mean(lab_c[..., 2]))]
    fLab = [float(np.mean(Lf)), float(np.mean(lab_f[..., 1])), float(np.mean(lab_f[..., 2]))]

    def _entry(
        lab_m: list[float], C_arr: np.ndarray, h_m: float, de_vs_o: float,
        cl: dict[str, float], tstat: dict[str, float], p05: float, p10: float, p20: float, L_arr: np.ndarray,
    ) -> dict[str, Any]:
        return {
            "mean_L": _r(lab_m[0], 2), "mean_a": _r(lab_m[1], 2), "mean_b": _r(lab_m[2], 2),
            "mean_C": _r(float(np.mean(C_arr)), 2), "mean_hue_deg": _r(h_m, 2),
            "dL": _r(lab_m[0] - oLab[0], 2), "da": _r(lab_m[1] - oLab[1], 2), "db": _r(lab_m[2] - oLab[2], 2),
            "dHue_deg": _r(wrap_hue_diff(h_m, oh_m), 2),
            "de00_vs_stock": _r(de_vs_o, 3),
            "clear_vs_fl_de00": mean_cf,
            "clip254_any_pct": cl["any254_pct"],
            "r_clip254_pct": cl["r254_pct"], "g_clip254_pct": cl["g254_pct"], "b_clip254_pct": cl["b254_pct"],
            "dR_clip_pct": _r(cl["r254_pct"] - co["r254_pct"], 3),
            "dG_clip_pct": _r(cl["g254_pct"] - co["g254_pct"], 3),
            "dB_clip_pct": _r(cl["b254_pct"] - co["b254_pct"], 3),
            "tenengrad": tstat["tenengrad"],
            "rms_contrast": tstat["rms_contrast"],
            "tonal_span_p95_p05": tstat["tonal_span_p95_p05"],
            "tenengrad_over_rms": tstat["tenengrad_over_rms"],
            "sqrt_tenengrad_over_rms": tstat["sqrt_tenengrad_over_rms"],
            "tenengrad_ratio_vs_stock": _r(tstat["tenengrad"] / max(to["tenengrad"], 1e-9), 3),
            "tenengrad_norm_ratio_vs_stock": _r(tstat["tenengrad_over_rms"] / max(to["tenengrad_over_rms"], 1e-9), 3),
            "sqrt_norm_ratio_vs_stock": _r(tstat["sqrt_tenengrad_over_rms"] / max(to["sqrt_tenengrad_over_rms"], 1e-9), 3),
            "L_p05": _r(p05, 2), "L_p10": _r(p10, 2), "L_p20": _r(p20, 2),
            "shadow_slope_ratio_vs_stock": _r((p20 - p05) / o_slope, 3),
            "black_crush_L_lt_2_pct": _r(100.0 * float(np.mean(L_arr < 2.0)), 3),
        }

    return {
        "stock": _entry(oLab, Co, oh_m, 0.0, co, to, o_p05, o_p10, o_p20, Lo),
        "clear_v5": _entry(cLab, Cc, ch_m, float(np.mean(de_oc)), cc, tc, c_p05, c_p10, c_p20, Lc),
        "fl_v5": _entry(fLab, Cf, fh_m, float(np.mean(de_of)), cf, tf, f_p05, f_p10, f_p20, Lf),
    }


def measure_synthetic_ramps(engine: HOANGDualLookEngine) -> dict[str, Any]:
    t = np.linspace(0.0, 1.0, 256, dtype=np.float32)
    neutral = np.stack([t, t, t], axis=-1)
    sky_ramp = np.stack([0.38 + 0.44 * t, 0.60 + 0.28 * t, np.full_like(t, 0.96)], axis=-1).astype(np.float32)

    out: dict[str, Any] = {}
    for look_id in ("clear_v5", "fl_v5"):
        n_out = engine.apply_to_array(neutral, look_id, strength=1.0, domain="jpeg")
        n_lab = srgb_to_lab_d65(n_out)
        n_C = np.hypot(n_lab[:, 1], n_lab[:, 2])
        n_u8_luma = np.rint(luma_rec709(n_out) * 255.0).astype(np.int32)
        monotone_luma = bool(np.all(np.diff(n_lab[:, 0]) >= -1e-4))

        s_in_lab = srgb_to_lab_d65(sky_ramp)
        s_out = engine.apply_to_array(sky_ramp, look_id, strength=1.0, domain="jpeg")
        s_out_lab = srgb_to_lab_d65(s_out)
        in_step = delta_e_2000(s_in_lab[:-1], s_in_lab[1:])
        out_step = delta_e_2000(s_out_lab[:-1], s_out_lab[1:])
        out[look_id] = {
            "neutral_max_C_star": _r(float(np.max(n_C)), 4),
            "neutral_mean_C_star": _r(float(np.mean(n_C)), 4),
            "neutral_luma_monotone": monotone_luma,
            "neutral_unique_u8_luma": int(len(np.unique(n_u8_luma))),
            "sky_ramp_in_max_step_de00": _r(float(np.max(in_step)), 4),
            "sky_ramp_out_max_step_de00": _r(float(np.max(out_step)), 4),
            "sky_ramp_out_p95_step_de00": _r(float(np.percentile(out_step, 95)), 4),
            "sky_ramp_ratio_max_to_input": _r(float(np.max(out_step) / max(float(np.max(in_step)), 1e-6)), 4),
        }
    return out


def aggregate_domains(scene_results: list[dict[str, Any]]) -> dict[str, Any]:
    def mean_field(domain: str, field: str, digits: int = 3) -> float:
        vals = [
            float(s["metrics"][domain][field])
            for s in scene_results
            if s["metrics"][domain].get("valid") and field in s["metrics"][domain]
        ]
        return _r(sum(vals) / len(vals), digits) if vals else 0.0

    def valid_count(domain: str) -> int:
        return sum(1 for s in scene_results if s["metrics"][domain].get("valid"))

    def mean_frame_clip(group: str, key: str) -> float:
        if group in ("orig", "clear", "fl"):
            vals = [float(s["metrics"]["frame_clip"][group][key]) for s in scene_results]
        else:
            vals = [float(s["metrics"]["frame_clip"][key]) for s in scene_results]
        return _r(sum(vals) / len(vals), 3)

    return {
        "frame_clip": {
            "orig_any254_pct": mean_frame_clip("orig", "any254_pct"),
            "orig_r254_pct": mean_frame_clip("orig", "r254_pct"),
            "orig_g254_pct": mean_frame_clip("orig", "g254_pct"),
            "orig_b254_pct": mean_frame_clip("orig", "b254_pct"),
            "clear_any254_pct": mean_frame_clip("clear", "any254_pct"),
            "clear_r254_pct": mean_frame_clip("clear", "r254_pct"),
            "clear_g254_pct": mean_frame_clip("clear", "g254_pct"),
            "clear_b254_pct": mean_frame_clip("clear", "b254_pct"),
            "fl_any254_pct": mean_frame_clip("fl", "any254_pct"),
            "fl_r254_pct": mean_frame_clip("fl", "r254_pct"),
            "fl_g254_pct": mean_frame_clip("fl", "g254_pct"),
            "fl_b254_pct": mean_frame_clip("fl", "b254_pct"),
            "clear_dR_clip_pct": mean_frame_clip("delta", "clear_dR_clip_pct"),
            "clear_dG_clip_pct": mean_frame_clip("delta", "clear_dG_clip_pct"),
            "clear_dB_clip_pct": mean_frame_clip("delta", "clear_dB_clip_pct"),
            "fl_dR_clip_pct": mean_frame_clip("delta", "fl_dR_clip_pct"),
            "fl_dG_clip_pct": mean_frame_clip("delta", "fl_dG_clip_pct"),
            "fl_dB_clip_pct": mean_frame_clip("delta", "fl_dB_clip_pct"),
        },
        "skin": {
            "valid_scenes": valid_count("skin"),
            "orig_hue_deg": mean_field("skin", "orig_hue_deg", 2),
            "clear_hue_deg": mean_field("skin", "clear_hue_deg", 2),
            "fl_hue_deg": mean_field("skin", "fl_hue_deg", 2),
            "clear_dHue_deg": mean_field("skin", "clear_dHue_deg", 2),
            "fl_dHue_deg": mean_field("skin", "fl_dHue_deg", 2),
            "clear_dL": mean_field("skin", "clear_dL", 2),
            "clear_da": mean_field("skin", "clear_da", 2),
            "clear_db": mean_field("skin", "clear_db", 2),
            "fl_dL": mean_field("skin", "fl_dL", 2),
            "fl_da": mean_field("skin", "fl_da", 2),
            "fl_db": mean_field("skin", "fl_db", 2),
            "orig_C": mean_field("skin", "orig_C", 2),
            "clear_C": mean_field("skin", "clear_C", 2),
            "fl_C": mean_field("skin", "fl_C", 2),
            "clear_de00": mean_field("skin", "clear_de00"),
            "fl_de00": mean_field("skin", "fl_de00"),
            "clear_vs_fl_de00": mean_field("skin", "clear_vs_fl_de00"),
        },
        "whites": {
            "valid_scenes": valid_count("whites"),
            "orig_C": mean_field("whites", "orig_C", 2),
            "clear_C": mean_field("whites", "clear_C", 2),
            "fl_C": mean_field("whites", "fl_C", 2),
            "orig_clip254_pct": mean_field("whites", "orig_clip254_pct"),
            "clear_clip254_pct": mean_field("whites", "clear_clip254_pct"),
            "fl_clip254_pct": mean_field("whites", "fl_clip254_pct"),
            "orig_r_clip254_pct": mean_field("whites", "orig_r_clip254_pct"),
            "orig_g_clip254_pct": mean_field("whites", "orig_g_clip254_pct"),
            "orig_b_clip254_pct": mean_field("whites", "orig_b_clip254_pct"),
            "clear_r_clip254_pct": mean_field("whites", "clear_r_clip254_pct"),
            "clear_g_clip254_pct": mean_field("whites", "clear_g_clip254_pct"),
            "clear_b_clip254_pct": mean_field("whites", "clear_b_clip254_pct"),
            "fl_r_clip254_pct": mean_field("whites", "fl_r_clip254_pct"),
            "fl_g_clip254_pct": mean_field("whites", "fl_g_clip254_pct"),
            "fl_b_clip254_pct": mean_field("whites", "fl_b_clip254_pct"),
            "clear_dR_clip_pct": mean_field("whites", "clear_dR_clip_pct"),
            "clear_dG_clip_pct": mean_field("whites", "clear_dG_clip_pct"),
            "clear_dB_clip_pct": mean_field("whites", "clear_dB_clip_pct"),
            "fl_dR_clip_pct": mean_field("whites", "fl_dR_clip_pct"),
            "fl_dG_clip_pct": mean_field("whites", "fl_dG_clip_pct"),
            "fl_dB_clip_pct": mean_field("whites", "fl_dB_clip_pct"),
            "orig_rolloff_p99_p90": mean_field("whites", "orig_rolloff_p99_p90", 2),
            "clear_rolloff_p99_p90": mean_field("whites", "clear_rolloff_p99_p90", 2),
            "fl_rolloff_p99_p90": mean_field("whites", "fl_rolloff_p99_p90", 2),
            "clear_vs_fl_de00": mean_field("whites", "clear_vs_fl_de00"),
        },
        "hair_dark": {
            "valid_scenes": valid_count("hair_dark"),
            "orig_rms_contrast": mean_field("hair_dark", "orig_rms_contrast", 5),
            "clear_rms_contrast": mean_field("hair_dark", "clear_rms_contrast", 5),
            "fl_rms_contrast": mean_field("hair_dark", "fl_rms_contrast", 5),
            "orig_tonal_span_p95_p05": mean_field("hair_dark", "orig_tonal_span_p95_p05", 2),
            "clear_tonal_span_p95_p05": mean_field("hair_dark", "clear_tonal_span_p95_p05", 2),
            "fl_tonal_span_p95_p05": mean_field("hair_dark", "fl_tonal_span_p95_p05", 2),
            "clear_sharpness_retention_pct": mean_field("hair_dark", "clear_sharpness_retention_pct", 2),
            "fl_sharpness_retention_pct": mean_field("hair_dark", "fl_sharpness_retention_pct", 2),
            "clear_norm_sharpness_retention_pct": mean_field("hair_dark", "clear_norm_sharpness_retention_pct", 2),
            "fl_norm_sharpness_retention_pct": mean_field("hair_dark", "fl_norm_sharpness_retention_pct", 2),
            "clear_sqrt_norm_retention_pct": mean_field("hair_dark", "clear_sqrt_norm_retention_pct", 2),
            "fl_sqrt_norm_retention_pct": mean_field("hair_dark", "fl_sqrt_norm_retention_pct", 2),
            "orig_shadow_floor_L_p05": mean_field("hair_dark", "orig_shadow_floor_L_p05", 2),
            "orig_shadow_L_p10": mean_field("hair_dark", "orig_shadow_L_p10", 2),
            "orig_shadow_L_p20": mean_field("hair_dark", "orig_shadow_L_p20", 2),
            "clear_shadow_floor_L_p05": mean_field("hair_dark", "clear_shadow_floor_L_p05", 2),
            "clear_shadow_L_p10": mean_field("hair_dark", "clear_shadow_L_p10", 2),
            "clear_shadow_L_p20": mean_field("hair_dark", "clear_shadow_L_p20", 2),
            "fl_shadow_floor_L_p05": mean_field("hair_dark", "fl_shadow_floor_L_p05", 2),
            "fl_shadow_L_p10": mean_field("hair_dark", "fl_shadow_L_p10", 2),
            "fl_shadow_L_p20": mean_field("hair_dark", "fl_shadow_L_p20", 2),
            "clear_shadow_slope_ratio": mean_field("hair_dark", "clear_shadow_slope_ratio", 3),
            "fl_shadow_slope_ratio": mean_field("hair_dark", "fl_shadow_slope_ratio", 3),
            "orig_black_crush_L_lt_2_pct": mean_field("hair_dark", "orig_black_crush_L_lt_2_pct"),
            "clear_black_crush_L_lt_2_pct": mean_field("hair_dark", "clear_black_crush_L_lt_2_pct"),
            "fl_black_crush_L_lt_2_pct": mean_field("hair_dark", "fl_black_crush_L_lt_2_pct"),
            "orig_black_crush_pct": mean_field("hair_dark", "orig_black_crush_pct"),
            "clear_black_crush_pct": mean_field("hair_dark", "clear_black_crush_pct"),
            "fl_black_crush_pct": mean_field("hair_dark", "fl_black_crush_pct"),
            "clear_vs_fl_de00": mean_field("hair_dark", "clear_vs_fl_de00"),
        },
        "pine_forest": {
            "valid_scenes": valid_count("pine_forest"),
            "orig_hue_deg": mean_field("pine_forest", "orig_hue_deg", 2),
            "clear_hue_deg": mean_field("pine_forest", "clear_hue_deg", 2),
            "fl_hue_deg": mean_field("pine_forest", "fl_hue_deg", 2),
            "clear_dHue_deg": mean_field("pine_forest", "clear_dHue_deg", 2),
            "fl_dHue_deg": mean_field("pine_forest", "fl_dHue_deg", 2),
            "orig_C": mean_field("pine_forest", "orig_C", 2),
            "clear_C": mean_field("pine_forest", "clear_C", 2),
            "fl_C": mean_field("pine_forest", "fl_C", 2),
            "clear_dC_pct": mean_field("pine_forest", "clear_dC_pct", 2),
            "fl_dC_pct": mean_field("pine_forest", "fl_dC_pct", 2),
            "clear_de00": mean_field("pine_forest", "clear_de00"),
            "fl_de00": mean_field("pine_forest", "fl_de00"),
            "clear_vs_fl_de00": mean_field("pine_forest", "clear_vs_fl_de00"),
        },
        "sky": {
            "valid_scenes": valid_count("sky"),
            "orig_hue_deg": mean_field("sky", "orig_hue_deg", 2),
            "clear_hue_deg": mean_field("sky", "clear_hue_deg", 2),
            "fl_hue_deg": mean_field("sky", "fl_hue_deg", 2),
            "orig_C": mean_field("sky", "orig_C", 2),
            "clear_C": mean_field("sky", "clear_C", 2),
            "fl_C": mean_field("sky", "fl_C", 2),
            "orig_b_clip254_pct": mean_field("sky", "orig_b_clip254_pct"),
            "clear_b_clip254_pct": mean_field("sky", "clear_b_clip254_pct"),
            "fl_b_clip254_pct": mean_field("sky", "fl_b_clip254_pct"),
            "smooth_step_ratio_clear": mean_field("sky", "smooth_step_ratio_clear"),
            "smooth_step_ratio_fl": mean_field("sky", "smooth_step_ratio_fl"),
            "clear_de00": mean_field("sky", "clear_de00"),
            "fl_de00": mean_field("sky", "fl_de00"),
            "clear_vs_fl_de00": mean_field("sky", "clear_vs_fl_de00"),
        },
        "blue_violet": {
            "valid_scenes": valid_count("blue_violet"),
            "orig_hue_deg": mean_field("blue_violet", "orig_hue_deg", 2),
            "clear_hue_deg": mean_field("blue_violet", "clear_hue_deg", 2),
            "fl_hue_deg": mean_field("blue_violet", "fl_hue_deg", 2),
            "clear_abs_dHue_mean": mean_field("blue_violet", "clear_abs_dHue_mean", 2),
            "fl_abs_dHue_mean": mean_field("blue_violet", "fl_abs_dHue_mean", 2),
            "orig_C": mean_field("blue_violet", "orig_C", 2),
            "clear_C": mean_field("blue_violet", "clear_C", 2),
            "fl_C": mean_field("blue_violet", "fl_C", 2),
            "clear_clip254_pct": mean_field("blue_violet", "clear_clip254_pct"),
            "fl_clip254_pct": mean_field("blue_violet", "fl_clip254_pct"),
            "clear_purple_cast_guard_pct": mean_field("blue_violet", "clear_purple_cast_guard_pct"),
            "fl_purple_cast_guard_pct": mean_field("blue_violet", "fl_purple_cast_guard_pct"),
            "clear_de00": mean_field("blue_violet", "clear_de00"),
            "fl_de00": mean_field("blue_violet", "fl_de00"),
            "clear_vs_fl_de00": mean_field("blue_violet", "clear_vs_fl_de00"),
        },
    }


def extract_phase15_parity() -> dict[str, Any]:
    raw = json.loads(PHASE15_METRICS_PATH.read_text(encoding="utf-8"))
    summary: dict[str, Any] = {
        "schema_version": raw["schema_version"],
        "upstream_commit": raw["alphaprism_toolchain"]["git_commit_short"],
        "warning": raw["warning"],
        "deployment_guard": raw["deployment_guard"],
        "presets": {},
    }
    for key, look_id in (("HOANG_CLEAR_v5_Commercial", "clear_v5"), ("HOANG_FL_v5_SoftFilm", "fl_v5")):
        p = raw["presets"][key]
        summary["presets"][look_id] = {
            "display_name": p["display_name"],
            "bzlook_file": p["container"]["bzlook_file"],
            "zip_bytes": p["container"]["zip_bytes"],
            "bzlk_v1_bytes": p["container"]["bzlk_v1_bytes"],
            "bzlk_crc32": p["container"]["bzlk_crc32"],
            "bzlk_crc32_valid": p["container"]["bzlk_crc32_valid"],
            "cube_matches_frozen_sha256": p["container"]["cube_matches_frozen_sha256"],
            "fit_9x9x9_mean_de00": p["fit_9x9x9_crosscheck"]["bionz_fit_json"]["mean_de00"],
            "fit_9x9x9_p95_de00": p["fit_9x9x9_crosscheck"]["bionz_fit_json"]["p95_de00"],
            "fit_9x9x9_max_de00": p["fit_9x9x9_crosscheck"]["bionz_fit_json"]["max_de00"],
            "full_33x33x33_de00": p["full_33x33x33_de00"],
            "skin_lattice_mean_de00": p["semantic_regions_de00"]["skin_tones_lattice"]["mean"],
            "neutral_ramp_max_C_sim": p["semantic_regions_de00"]["neutral_ramp_256"]["sim_max_C_star"],
            "greens_lattice_mean_de00": p["semantic_regions_de00"]["greens_lattice"]["mean"],
            "sky_blues_lattice_mean_de00": p["semantic_regions_de00"]["sky_blues_lattice"]["mean"],
            "worst_error_node": p["worst_error_analysis"]["max_error_node"],
            "refadr_exact_rail_entries": p["gamut_and_clipping"]["hardware_table_bounds"]["refadr_exact_rail_entries"],
            "refadr_near_rail_ge_56": p["gamut_and_clipping"]["hardware_table_bounds"]["refadr_near_rail_ge_56_entries"],
        }
    return summary


def export_csv_tables(scene_results: list[dict[str, Any]], domain_crops: list[dict[str, Any]]) -> None:
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    DOCS_VERIF_DIR.mkdir(parents=True, exist_ok=True)

    look_meta = (
        ("stock", "orig", "JPEG STOCK"),
        ("clear_v5", "clear", "HOANG CLEAR v5 Commercial"),
        ("fl_v5", "fl", "HOANG FL-inspired v5 Soft Film"),
    )

    scene_rows: list[dict[str, Any]] = []
    for s in scene_results:
        m = s["metrics"]
        fc = m["frame_clip"]
        for look_id, pfx, label in look_meta:
            w = m["whites"]
            sk = m["skin"]
            hr = m["hair_dark"]
            pf = m["pine_forest"]
            sky = m["sky"]
            bv = m["blue_violet"]
            row: dict[str, Any] = {
                "scene_id": s["id"],
                "look_id": look_id,
                "look_label": label,
                "data_type": s["data_type"],
                "firmware_context": FIRMWARE_CONTEXT,
                "width": s["width"],
                "height": s["height"],
                "global_de00_vs_stock": 0.0 if pfx == "orig" else m[f"global_de00_{pfx}_vs_orig"],
                "clear_vs_fl_de00": m["global_de00_clear_vs_fl"],
                "frame_clip254_any_pct": fc[pfx]["any254_pct"],
                "frame_r_clip254_pct": fc[pfx]["r254_pct"],
                "frame_g_clip254_pct": fc[pfx]["g254_pct"],
                "frame_b_clip254_pct": fc[pfx]["b254_pct"],
                "frame_dR_clip_pct": 0.0 if pfx == "orig" else fc[f"{pfx}_dR_clip_pct"],
                "frame_dG_clip_pct": 0.0 if pfx == "orig" else fc[f"{pfx}_dG_clip_pct"],
                "frame_dB_clip_pct": 0.0 if pfx == "orig" else fc[f"{pfx}_dB_clip_pct"],
                "whites_valid": w["valid"],
                "whites_clip254_any_pct": w.get(f"{pfx}_clip254_pct", ""),
                "whites_r_clip254_pct": w.get(f"{pfx}_r_clip254_pct", ""),
                "whites_g_clip254_pct": w.get(f"{pfx}_g_clip254_pct", ""),
                "whites_b_clip254_pct": w.get(f"{pfx}_b_clip254_pct", ""),
                "whites_dR_clip_pct": "" if not w["valid"] else (0.0 if pfx == "orig" else w[f"{pfx}_dR_clip_pct"]),
                "whites_dG_clip_pct": "" if not w["valid"] else (0.0 if pfx == "orig" else w[f"{pfx}_dG_clip_pct"]),
                "whites_dB_clip_pct": "" if not w["valid"] else (0.0 if pfx == "orig" else w[f"{pfx}_dB_clip_pct"]),
                "whites_C": w.get(f"{pfx}_C", ""),
                "whites_rolloff_p99_p90": w.get(f"{pfx}_rolloff_p99_p90", ""),
                "skin_valid": sk["valid"],
                "skin_L": "" if not sk["valid"] else sk[f"{pfx}_Lab"][0],
                "skin_a": "" if not sk["valid"] else sk[f"{pfx}_Lab"][1],
                "skin_b": "" if not sk["valid"] else sk[f"{pfx}_Lab"][2],
                "skin_C": sk.get(f"{pfx}_C", ""),
                "skin_hue_deg": sk.get(f"{pfx}_hue_deg", ""),
                "skin_dL": "" if not sk["valid"] else (0.0 if pfx == "orig" else sk[f"{pfx}_dL"]),
                "skin_da": "" if not sk["valid"] else (0.0 if pfx == "orig" else sk[f"{pfx}_da"]),
                "skin_db": "" if not sk["valid"] else (0.0 if pfx == "orig" else sk[f"{pfx}_db"]),
                "skin_dHue_deg": "" if not sk["valid"] else (0.0 if pfx == "orig" else sk[f"{pfx}_dHue_deg"]),
                "skin_de00_vs_stock": "" if not sk["valid"] else (0.0 if pfx == "orig" else sk[f"{pfx}_de00"]),
                "hair_valid": hr["valid"],
                "hair_tenengrad": hr.get(f"{pfx}_tenengrad", ""),
                "hair_rms_contrast": hr.get(f"{pfx}_rms_contrast", ""),
                "hair_tonal_span_p95_p05": hr.get(f"{pfx}_tonal_span_p95_p05", ""),
                "hair_tenengrad_over_rms": hr.get(f"{pfx}_tenengrad_over_rms", ""),
                "hair_sqrt_tenengrad_over_rms": hr.get(f"{pfx}_sqrt_tenengrad_over_rms", ""),
                "hair_tenengrad_retention_pct": "" if not hr["valid"] else (100.0 if pfx == "orig" else hr[f"{pfx}_sharpness_retention_pct"]),
                "hair_tenengrad_norm_retention_pct": "" if not hr["valid"] else (100.0 if pfx == "orig" else hr[f"{pfx}_norm_sharpness_retention_pct"]),
                "hair_shadow_L_p05": hr.get(f"{pfx}_shadow_floor_L_p05", ""),
                "hair_shadow_L_p10": hr.get(f"{pfx}_shadow_L_p10", ""),
                "hair_shadow_L_p20": hr.get(f"{pfx}_shadow_L_p20", ""),
                "hair_shadow_slope_ratio_vs_stock": "" if not hr["valid"] else (1.0 if pfx == "orig" else hr[f"{pfx}_shadow_slope_ratio"]),
                "hair_black_crush_L_lt_2_pct": hr.get(f"{pfx}_black_crush_L_lt_2_pct", ""),
                "hair_black_crush_rgb_le_2_pct": hr.get(f"{pfx}_black_crush_pct", ""),
                "pine_valid": pf["valid"],
                "pine_hue_deg": pf.get(f"{pfx}_hue_deg", ""),
                "pine_dHue_deg": "" if not pf["valid"] else (0.0 if pfx == "orig" else pf[f"{pfx}_dHue_deg"]),
                "pine_C": pf.get(f"{pfx}_C", ""),
                "pine_dC_pct": "" if not pf["valid"] else (0.0 if pfx == "orig" else pf[f"{pfx}_dC_pct"]),
                "pine_de00_vs_stock": "" if not pf["valid"] else (0.0 if pfx == "orig" else pf[f"{pfx}_de00"]),
                "sky_valid": sky["valid"],
                "sky_hue_deg": sky.get(f"{pfx}_hue_deg", ""),
                "sky_C": sky.get(f"{pfx}_C", ""),
                "sky_b_clip254_pct": sky.get(f"{pfx}_b_clip254_pct", ""),
                "sky_smooth_step_ratio": "" if not sky["valid"] else (1.0 if pfx == "orig" else sky[f"smooth_step_ratio_{pfx}"]),
                "sky_de00_vs_stock": "" if not sky["valid"] else (0.0 if pfx == "orig" else sky[f"{pfx}_de00"]),
                "bv_valid": bv["valid"],
                "bv_hue_deg": bv.get(f"{pfx}_hue_deg", ""),
                "bv_abs_dHue_mean": "" if not bv["valid"] else (0.0 if pfx == "orig" else bv[f"{pfx}_abs_dHue_mean"]),
                "bv_C": bv.get(f"{pfx}_C", ""),
                "bv_clip254_pct": "" if not bv["valid"] else ("" if pfx == "orig" else bv[f"{pfx}_clip254_pct"]),
                "bv_purple_cast_guard_pct": "" if not bv["valid"] else (0.0 if pfx == "orig" else bv[f"{pfx}_purple_cast_guard_pct"]),
                "bv_de00_vs_stock": "" if not bv["valid"] else (0.0 if pfx == "orig" else bv[f"{pfx}_de00"]),
            }
            scene_rows.append(row)

    region_rows: list[dict[str, Any]] = []
    for crop in domain_crops:
        x, y, w, h = crop["box_xywh"]
        for look_id in ("stock", "clear_v5", "fl_v5"):
            rm = crop["region_metrics"][look_id]
            rrow: dict[str, Any] = {
                "zone_id": crop["domain"],
                "zone_label": crop["label"],
                "scene_id": crop["scene_id"],
                "data_type": crop["data_type"],
                "firmware_context": FIRMWARE_CONTEXT,
                "crop_x": x,
                "crop_y": y,
                "crop_w": w,
                "crop_h": h,
                "look_id": look_id,
            }
            rrow.update(rm)
            region_rows.append(rrow)

    scene_csv = CSV_DIR / "per_scene_metrics.csv"
    with scene_csv.open("w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(scene_rows[0].keys()))
        wr.writeheader()
        wr.writerows(scene_rows)

    region_csv = CSV_DIR / "per_region_metrics.csv"
    with region_csv.open("w", encoding="utf-8", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(region_rows[0].keys()))
        wr.writeheader()
        wr.writerows(region_rows)

    shutil.copy2(scene_csv, DOCS_VERIF_DIR / scene_csv.name)
    shutil.copy2(region_csv, DOCS_VERIF_DIR / region_csv.name)


def _load_offgrid_rows() -> list[dict[str, Any]]:
    if not OFFGRID_CSV_PATH.is_file():
        return []
    with OFFGRID_CSV_PATH.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _load_stress_summary() -> dict[str, Any]:
    if not STRESS_JSON_PATH.is_file():
        return {}
    return json.loads(STRESS_JSON_PATH.read_text(encoding="utf-8"))


def build_offline_html(payload: dict[str, Any]) -> str:
    agg = payload["aggregate_6domains"]
    p15 = payload["phase15_bzlook_parity"]["presets"]
    xmp = payload["clear_v5_xmp"]
    freeze = payload["freeze_integrity"]
    offgrid_global = [r for r in payload.get("offgrid_parity_rows", []) if str(r.get("region", "")).startswith("global_")]
    stress = payload.get("stress_summary", {}).get("stress_10k", {})
    ev_pass = payload.get("stress_summary", {}).get("event_simulation_matrix", {}).get("all_passed", False)
    ev_count = payload.get("stress_summary", {}).get("event_simulation_matrix", {}).get("scenario_count", 0)
    data_json = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")

    scene_buttons = "\n".join(
        f'<button type="button" class="scene-btn{" active" if i == 0 else ""}" '
        f'data-scene="{html.escape(s["id"])}">'
        f'<strong>{html.escape(s["id"])}</strong><span>{html.escape(s["title"])}</span></button>'
        for i, s in enumerate(payload["scenes"])
    )

    crop_cards = "\n".join(
        f'<div class="crop-card">'
        f'<div class="crop-head">{html.escape(c["label"])} '
        f'<span class="tag">{html.escape(c["scene_id"])} · ({c["box_xywh"][0]},{c["box_xywh"][1]},{c["box_xywh"][2]}×{c["box_xywh"][3]})</span></div>'
        f'<div class="crop-grid">'
        f'<figure><img src="{html.escape(c["orig_rel"])}" alt="{html.escape(c["label"])} JPEG STOCK"><figcaption>JPEG STOCK</figcaption></figure>'
        f'<figure><img src="{html.escape(c["clear_rel"])}" alt="{html.escape(c["label"])} CLEAR v5"><figcaption>CLEAR v5</figcaption></figure>'
        f'<figure><img src="{html.escape(c["fl_rel"])}" alt="{html.escape(c["label"])} FL v5 SOFT FILM"><figcaption>FL v5 SOFT FILM</figcaption></figure>'
        f'</div></div>'
        for c in payload["domain_crops"]
    )

    offgrid_rows_html = "\n".join(
        f'<tr><td class="mono">{html.escape(r["comparison_group"])}</td>'
        f'<td>{html.escape(r["look_id"])}</td>'
        f'<td class="mono">{html.escape(r["candidate_method"])}</td>'
        f'<td class="num">{html.escape(str(r["n_points"]))}</td>'
        f'<td class="num">{html.escape(str(r["de00_mean"]))} / {html.escape(str(r["de00_median"]))} / {html.escape(str(r["de00_p95"]))} / {html.escape(str(r["de00_p99"]))} / {html.escape(str(r["de00_max"]))}</td>'
        f'<td class="num">{html.escape(str(r["rgb255_mean"]))} / {html.escape(str(r["rgb255_max"]))}</td></tr>'
        for r in offgrid_global
    )

    comm_rows_html = "\n".join(
        f'<tr><td><strong>{html.escape(c["project"])}</strong></td>'
        f'<td>{html.escape(c["proven"])}</td>'
        f'<td>{html.escape(c["unproven"])}</td>'
        f'<td>{html.escape(c["pc_applicable"])}</td>'
        f'<td>{html.escape(c["missing"])}</td></tr>'
        for c in COMMUNITY_MATRIX
    )

    fc = agg["frame_clip"]
    w = agg["whites"]
    sk = agg["skin"]
    hr = agg["hair_dark"]
    pf = agg["pine_forest"]
    sky = agg["sky"]
    bv = agg["blue_violet"]

    stress_kpi = (
        f'{stress.get("total_switches", 0):,} switches'
        if stress
        else "Pending"
    )
    stress_note = (
        f'reads={stress.get("lut_disk_read_count", 0)} · err={stress.get("state_errors", 0)} · '
        f'stock_diff={stress.get("stock_exact_diff_f32", 0)} · events={ev_count} ({"PASS" if ev_pass else "FAIL"})'
        if stress
        else "Run phase16_stress_and_state_audit.py"
    )

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>HOANG Creative Look — Phase 16 Complete 3-Way Viewer</title>
<style>
:root {{
  --bg: #0f1115; --panel: #171a21; --panel2: #1e222b; --line: #2a303c;
  --text: #eceff4; --muted: #9aa4b2; --accent: #68b5ff; --warn: #f0b44b;
  --danger: #ef6161; --ok: #4cc38a;
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0; font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
  background: var(--bg); color: var(--text); line-height: 1.45;
}}
.banner {{
  background: #2b1416; border-bottom: 1px solid #6b262c; color: #ffd9d9;
  padding: 10px 20px; font-size: 12.5px; display: flex; flex-wrap: wrap; gap: 10px; align-items: center;
}}
.pill {{
  display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700;
  letter-spacing: 0.03em; background: var(--panel2); border: 1px solid var(--line);
}}
.pill.danger {{ background: #6b1d24; border-color: #aa3b45; color: #fff; }}
.pill.ok {{ background: #143926; border-color: #2f7d57; color: #c7ffe0; }}
.pill.warn {{ background: #3b2d12; border-color: #8f6b24; color: #ffe5ad; }}
.wrap {{ max-width: 1480px; margin: 0 auto; padding: 18px 20px 48px; }}
h1 {{ margin: 0 0 6px; font-size: 22px; }}
h2 {{ margin: 26px 0 10px; font-size: 16.5px; border-bottom: 1px solid var(--line); padding-bottom: 6px; }}
.sub {{ color: var(--muted); font-size: 13px; margin-bottom: 16px; }}
.kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 10px; margin-bottom: 18px; }}
.kpi {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; }}
.kpi .label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }}
.kpi .val {{ font-size: 19px; font-weight: 700; margin-top: 4px; }}
.kpi .note {{ font-size: 11px; color: var(--muted); margin-top: 3px; }}
.studio {{ display: grid; grid-template-columns: 270px 1fr; gap: 14px; align-items: start; }}
@media (max-width: 980px) {{ .studio {{ grid-template-columns: 1fr; }} }}
.sidebar {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px; display: flex; flex-direction: column; gap: 6px; max-height: 760px; overflow: auto; }}
.scene-btn {{
  text-align: left; background: var(--panel2); border: 1px solid var(--line); color: var(--text);
  padding: 8px 10px; border-radius: 8px; cursor: pointer; display: flex; flex-direction: column; gap: 2px;
}}
.scene-btn span {{ font-size: 11px; color: var(--muted); }}
.scene-btn.active {{ border-color: var(--accent); background: #1c2838; }}
.viewer {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px; }}
.toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; justify-content: space-between; align-items: center; margin-bottom: 10px; }}
.tabs {{ display: flex; flex-wrap: wrap; gap: 6px; }}
.tab-btn {{
  background: var(--panel2); border: 1px solid var(--line); color: var(--text);
  padding: 6px 12px; border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 600;
}}
.tab-btn.active {{ background: var(--accent); color: #0a1019; border-color: var(--accent); }}
.stage-single img {{ width: 100%; max-height: 620px; object-fit: contain; display: block; margin: 0 auto; background: #0a0b0e; border-radius: 8px; }}
.stage-triptych {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }}
@media (max-width: 900px) {{ .stage-triptych {{ grid-template-columns: 1fr; }} }}
.stage-triptych figure {{ margin: 0; background: #0a0b0e; border-radius: 8px; overflow: hidden; border: 1px solid var(--line); }}
.stage-triptych img {{ width: 100%; height: 460px; object-fit: contain; display: block; }}
.stage-triptych figcaption {{ padding: 6px 8px; font-size: 12px; color: var(--muted); text-align: center; }}
.scene-metrics {{ margin-top: 10px; font-size: 12px; color: var(--muted); background: var(--panel2); padding: 8px 10px; border-radius: 7px; }}
.crops {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(400px, 1fr)); gap: 12px; }}
.crop-card {{ background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 10px; }}
.crop-head {{ font-size: 12.5px; font-weight: 700; margin-bottom: 8px; display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
.tag {{ font-size: 11px; color: var(--muted); font-weight: 400; }}
.crop-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }}
.crop-grid figure {{ margin: 0; background: #0a0b0e; border: 1px solid var(--line); border-radius: 6px; overflow: hidden; }}
.crop-grid img {{ width: 100%; height: auto; display: block; image-rendering: pixelated; }}
.crop-grid figcaption {{ font-size: 10px; text-align: center; color: var(--muted); padding: 3px 0; }}
table {{ width: 100%; border-collapse: collapse; font-size: 12px; background: var(--panel); border: 1px solid var(--line); border-radius: 8px; overflow: hidden; margin-bottom: 14px; }}
th, td {{ padding: 7px 9px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }}
th {{ background: var(--panel2); color: #d6dde8; font-weight: 600; }}
tr:last-child td {{ border-bottom: none; }}
.num {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
.mono {{ font-family: Consolas, "Cascadia Mono", monospace; font-size: 11px; }}
</style>
</head>
<body>
<div class="banner">
  <span class="pill danger">REAL CAMERA DEPLOYMENT: {html.escape(payload["real_camera_deployment"])}</span>
  <span class="pill warn">{html.escape(payload["camera_firmware_status"])}</span>
  <span class="pill ok">FREEZE {freeze["verified_count"]}/{freeze["expected_count"]} VERIFIED</span>
  <span class="pill ok">isp_sync_gate = 0 · 0 .mod</span>
  <span>Offline 3-Way Viewer · CLEAR v5 = RAW XMP + JPEG · FL-inspired v5 = STRICT JPEG-ONLY</span>
</div>
<div class="wrap">
  <h1>HOANG Creative Look — Phase 16 Complete 3-Way Viewer</h1>
  <div class="sub">10 cảnh Sony ILCE-7C thật (read-only) · <strong>JPEG STOCK | CLEAR v5 | FL v5 SOFT FILM</strong> · 6 vùng crop 1:1 cùng tọa độ (x, y, w, h) · Phím tắt: 1=STOCK · 2=CLEAR v5 · 3=FL v5 · 4=3-Cột · ←/→ chuyển cảnh.</div>

  <div class="kpis">
    <div class="kpi"><div class="label">Frozen Assets</div><div class="val">{freeze["verified_count"]}/{freeze["expected_count"]} SHA-256</div><div class="note">mod_files={len(freeze["mod_files_in_frozen"])} · Color Design Freeze Active</div></div>
    <div class="kpi"><div class="label">CLEAR v5 RAW XMP</div><div class="val">{xmp["encoded_size"]}³ DNG Table</div><div class="note">node_err={xmp["max_abs_err"]:.2e} · Live GUI: UNVERIFIED (Adobe busy)</div></div>
    <div class="kpi"><div class="label">DualLookSession Stress</div><div class="val">{stress_kpi}</div><div class="note">{html.escape(stress_note)}</div></div>
    <div class="kpi"><div class="label">Whites Clip254 (O / C / F)</div><div class="val">{w["orig_clip254_pct"]:.2f}% / {w["clear_clip254_pct"]:.2f}% / {w["fl_clip254_pct"]:.2f}%</div><div class="note">CLEAR giảm {w["orig_clip254_pct"] - w["clear_clip254_pct"]:.2f}% so với STOCK</div></div>
  </div>

  <div class="studio">
    <div class="sidebar" id="sceneList">
      {scene_buttons}
    </div>
    <div class="viewer">
      <div class="toolbar">
        <div><strong id="activeTitle"></strong> <span class="tag" id="activeDomains"></span></div>
        <div class="tabs">
          <button type="button" class="tab-btn" data-mode="orig">1 · JPEG STOCK</button>
          <button type="button" class="tab-btn" data-mode="clear">2 · CLEAR v5</button>
          <button type="button" class="tab-btn" data-mode="fl">3 · FL v5 SOFT FILM</button>
          <button type="button" class="tab-btn active" data-mode="triptych">4 · 3-Cột (Aligned)</button>
        </div>
      </div>
      <div id="stage"></div>
      <div class="scene-metrics" id="sceneMetrics"></div>
    </div>
  </div>

  <h2>1. Sáu vùng crop 1:1 cùng tọa độ (x, y, w, h) — JPEG STOCK | CLEAR v5 | FL v5 SOFT FILM</h2>
  <div class="crops">{crop_cards}</div>

  <h2>2. Giải đáp chẩn đoán Codex — 6 miền màu &amp; Kênh R/G/B clipping (10 cảnh thật)</h2>
  <table>
    <thead>
      <tr>
        <th>Miền màu / Câu hỏi chẩn đoán</th>
        <th>Cảnh</th>
        <th>JPEG STOCK</th>
        <th>HOANG CLEAR v5 Commercial</th>
        <th>HOANG FL-inspired v5 Soft Film</th>
        <th>CLEAR ↔ FL (ΔE00)</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>Q1a. Full-Frame Clip254 (R/G/B &amp; Δ)</strong></td>
        <td class="num">10/10</td>
        <td class="num">any={fc["orig_any254_pct"]}% (R={fc["orig_r254_pct"]} G={fc["orig_g254_pct"]} B={fc["orig_b254_pct"]})</td>
        <td class="num">any={fc["clear_any254_pct"]}% (ΔR={fc["clear_dR_clip_pct"]:+} ΔG={fc["clear_dG_clip_pct"]:+} ΔB={fc["clear_dB_clip_pct"]:+})</td>
        <td class="num">any={fc["fl_any254_pct"]}% (ΔR={fc["fl_dR_clip_pct"]:+} ΔG={fc["fl_dG_clip_pct"]:+} ΔB={fc["fl_dB_clip_pct"]:+})</td>
        <td class="num">—</td>
      </tr>
      <tr>
        <td><strong>Q1b. Whites Mask Clip254 (R/G/B &amp; Δ)</strong></td>
        <td class="num">{w["valid_scenes"]}/10</td>
        <td class="num">any={w["orig_clip254_pct"]}% (R={w["orig_r_clip254_pct"]} G={w["orig_g_clip254_pct"]} B={w["orig_b_clip254_pct"]})</td>
        <td class="num">any={w["clear_clip254_pct"]}% (ΔR={w["clear_dR_clip_pct"]:+} ΔG={w["clear_dG_clip_pct"]:+} ΔB={w["clear_dB_clip_pct"]:+})</td>
        <td class="num">any={w["fl_clip254_pct"]}% (ΔR={w["fl_dR_clip_pct"]:+} ΔG={w["fl_dG_clip_pct"]:+} ΔB={w["fl_dB_clip_pct"]:+})</td>
        <td class="num"><strong>{w["clear_vs_fl_de00"]}</strong></td>
      </tr>
      <tr>
        <td><strong>Q2. Màu da — Skin Cast (L*,a*,b*,h)</strong></td>
        <td class="num">{sk["valid_scenes"]}/10</td>
        <td class="num">h={sk["orig_hue_deg"]}° · C*={sk["orig_C"]}</td>
        <td class="num">Δh={sk["clear_dHue_deg"]:+}° · ΔL={sk["clear_dL"]:+} Δa={sk["clear_da"]:+} Δb={sk["clear_db"]:+} · ΔE={sk["clear_de00"]}</td>
        <td class="num">Δh={sk["fl_dHue_deg"]:+}° · ΔL={sk["fl_dL"]:+} Δa={sk["fl_da"]:+} Δb={sk["fl_db"]:+} · ΔE={sk["fl_de00"]}</td>
        <td class="num"><strong>{sk["clear_vs_fl_de00"]}</strong></td>
      </tr>
      <tr>
        <td><strong>Q3. Tenengrad vs RMS Contrast (Hair/Dark)</strong></td>
        <td class="num">{hr["valid_scenes"]}/10</td>
        <td class="num">RMS={hr["orig_rms_contrast"]} · span={hr["orig_tonal_span_p95_p05"]}</td>
        <td class="num">raw={hr["clear_sharpness_retention_pct"]}% · Ten/RMS={hr["clear_norm_sharpness_retention_pct"]}% · √Ten/RMS={hr["clear_sqrt_norm_retention_pct"]}% · span={hr["clear_tonal_span_p95_p05"]}</td>
        <td class="num">raw={hr["fl_sharpness_retention_pct"]}% · Ten/RMS={hr["fl_norm_sharpness_retention_pct"]}% · √Ten/RMS={hr["fl_sqrt_norm_retention_pct"]}% · span={hr["fl_tonal_span_p95_p05"]}</td>
        <td class="num"><strong>{hr["clear_vs_fl_de00"]}</strong></td>
      </tr>
      <tr>
        <td><strong>Q4. Shadow Softness &amp; Depth (L* P05/10/20)</strong></td>
        <td class="num">{hr["valid_scenes"]}/10</td>
        <td class="num">{hr["orig_shadow_floor_L_p05"]} / {hr["orig_shadow_L_p10"]} / {hr["orig_shadow_L_p20"]} · crush(L&lt;2)={hr["orig_black_crush_L_lt_2_pct"]}%</td>
        <td class="num">{hr["clear_shadow_floor_L_p05"]} / {hr["clear_shadow_L_p10"]} / {hr["clear_shadow_L_p20"]} · slope×{hr["clear_shadow_slope_ratio"]} · crush={hr["clear_black_crush_L_lt_2_pct"]}%</td>
        <td class="num">{hr["fl_shadow_floor_L_p05"]} / {hr["fl_shadow_L_p10"]} / {hr["fl_shadow_L_p20"]} · slope×{hr["fl_shadow_slope_ratio"]} · crush={hr["fl_black_crush_L_lt_2_pct"]}%</td>
        <td class="num">—</td>
      </tr>
      <tr>
        <td><strong>Rừng thông (Pine Greens)</strong></td>
        <td class="num">{pf["valid_scenes"]}/10</td>
        <td class="num">h={pf["orig_hue_deg"]}° · C*={pf["orig_C"]}</td>
        <td class="num">h={pf["clear_hue_deg"]}° (Δ{pf["clear_dHue_deg"]:+}°) · C*={pf["clear_C"]} ({pf["clear_dC_pct"]:+}%)</td>
        <td class="num">h={pf["fl_hue_deg"]}° (Δ{pf["fl_dHue_deg"]:+}°) · C*={pf["fl_C"]} ({pf["fl_dC_pct"]:+}%)</td>
        <td class="num"><strong>{pf["clear_vs_fl_de00"]}</strong></td>
      </tr>
      <tr>
        <td><strong>Bầu trời (Sky Gradient)</strong></td>
        <td class="num">{sky["valid_scenes"]}/10</td>
        <td class="num">h={sky["orig_hue_deg"]}° · B-clip={sky["orig_b_clip254_pct"]}%</td>
        <td class="num">h={sky["clear_hue_deg"]}° · B-clip={sky["clear_b_clip254_pct"]}% · step×{sky["smooth_step_ratio_clear"]}</td>
        <td class="num">h={sky["fl_hue_deg"]}° · B-clip={sky["fl_b_clip254_pct"]}% · step×{sky["smooth_step_ratio_fl"]}</td>
        <td class="num"><strong>{sky["clear_vs_fl_de00"]}</strong></td>
      </tr>
      <tr>
        <td><strong>Lam tím (Blue-Violet)</strong></td>
        <td class="num">{bv["valid_scenes"]}/10</td>
        <td class="num">h={bv["orig_hue_deg"]}° · C*={bv["orig_C"]}</td>
        <td class="num">|Δh|={bv["clear_abs_dHue_mean"]}° · clip={bv["clear_clip254_pct"]}% · guard={bv["clear_purple_cast_guard_pct"]}%</td>
        <td class="num">|Δh|={bv["fl_abs_dHue_mean"]}° · clip={bv["fl_clip254_pct"]}% · guard={bv["fl_purple_cast_guard_pct"]}%</td>
        <td class="num"><strong>{bv["clear_vs_fl_de00"]}</strong></td>
      </tr>
    </tbody>
  </table>

  <h2>3. Q5 — Off-Grid XMP (50k) &amp; Phase 15 Renderer Parity (20k)</h2>
  <table>
    <thead>
      <tr><th>Nhóm so sánh</th><th>Look</th><th>Thuật toán đối chiếu</th><th>n</th><th>ΔE00 (mean / med / P95 / P99 / max)</th><th>u8 max-ch (mean / max)</th></tr>
    </thead>
    <tbody>
      {offgrid_rows_html}
    </tbody>
  </table>

  <h2>4. Đối chiếu chéo Phase 15 .bzlook (Ideal 33³ vs a7c_203 Sim Oracle — NOT FW 2.00 HW Proof)</h2>
  <table>
    <thead>
      <tr><th>Preset</th><th>Container / CRC32</th><th>bionz-fit 9³ (mean/p95/max)</th><th>Full 33³ (mean/p95/max)</th><th>Worst-Error Node</th><th>RefAdr Rails</th></tr>
    </thead>
    <tbody>
      <tr>
        <td><strong>HOANG CLEAR v5 Commercial</strong></td>
        <td class="mono">{p15["clear_v5"]["bzlk_v1_bytes"]} B · {html.escape(p15["clear_v5"]["bzlk_crc32"])}</td>
        <td class="num">{p15["clear_v5"]["fit_9x9x9_mean_de00"]:.4f} / {p15["clear_v5"]["fit_9x9x9_p95_de00"]:.4f} / {p15["clear_v5"]["fit_9x9x9_max_de00"]:.4f}</td>
        <td class="num">{p15["clear_v5"]["full_33x33x33_de00"]["mean"]:.4f} / {p15["clear_v5"]["full_33x33x33_de00"]["p95"]:.4f} / {p15["clear_v5"]["full_33x33x33_de00"]["max"]:.4f}</td>
        <td class="mono">{html.escape(p15["clear_v5"]["worst_error_node"]["hue_sector"])} RGB={p15["clear_v5"]["worst_error_node"]["in_rgb_u8"]} (ΔE={p15["clear_v5"]["worst_error_node"]["de00"]})</td>
        <td class="num">{p15["clear_v5"]["refadr_exact_rail_entries"]}/{p15["clear_v5"]["refadr_near_rail_ge_56"]}</td>
      </tr>
      <tr>
        <td><strong>HOANG FL-inspired v5 Soft Film</strong></td>
        <td class="mono">{p15["fl_v5"]["bzlk_v1_bytes"]} B · {html.escape(p15["fl_v5"]["bzlk_crc32"])}</td>
        <td class="num">{p15["fl_v5"]["fit_9x9x9_mean_de00"]:.4f} / {p15["fl_v5"]["fit_9x9x9_p95_de00"]:.4f} / {p15["fl_v5"]["fit_9x9x9_max_de00"]:.4f}</td>
        <td class="num">{p15["fl_v5"]["full_33x33x33_de00"]["mean"]:.4f} / {p15["fl_v5"]["full_33x33x33_de00"]["p95"]:.4f} / {p15["fl_v5"]["full_33x33x33_de00"]["max"]:.4f}</td>
        <td class="mono">{html.escape(p15["fl_v5"]["worst_error_node"]["hue_sector"])} RGB={p15["fl_v5"]["worst_error_node"]["in_rgb_u8"]} (ΔE={p15["fl_v5"]["worst_error_node"]["de00"]})</td>
        <td class="num">{p15["fl_v5"]["refadr_exact_rail_entries"]}/{p15["fl_v5"]["refadr_near_rail_ge_56"]}</td>
      </tr>
    </tbody>
  </table>

  <h2>5. Ma trận đối chiếu cộng đồng (Actionable PC vs Camera Matrix)</h2>
  <table>
    <thead>
      <tr>
        <th>Nhánh / Dự án</th>
        <th>Đã chứng minh</th>
        <th>Chưa chứng minh</th>
        <th>Có thể áp dụng trên PC</th>
        <th>Điều kiện còn thiếu</th>
      </tr>
    </thead>
    <tbody>
      {comm_rows_html}
    </tbody>
  </table>
</div>

<script id="reviewData" type="application/json">{data_json}</script>
<script>
(function () {{
  const data = JSON.parse(document.getElementById("reviewData").textContent);
  let activeIdx = 0;
  let activeMode = "triptych";

  const stage = document.getElementById("stage");
  const titleEl = document.getElementById("activeTitle");
  const domainsEl = document.getElementById("activeDomains");
  const metricsEl = document.getElementById("sceneMetrics");
  const sceneBtns = Array.from(document.querySelectorAll(".scene-btn"));
  const tabBtns = Array.from(document.querySelectorAll(".tab-btn"));

  function fmtNum(v, d) {{
    return (typeof v === "number" && Number.isFinite(v)) ? v.toFixed(d) : "n/a";
  }}

  function render() {{
    const s = data.scenes[activeIdx];
    titleEl.textContent = s.id + " — " + s.title;
    domainsEl.textContent = s.domains;
    sceneBtns.forEach((b, i) => b.classList.toggle("active", i === activeIdx));
    tabBtns.forEach((b) => b.classList.toggle("active", b.dataset.mode === activeMode));

    stage.textContent = "";
    if (activeMode === "triptych") {{
      const grid = document.createElement("div");
      grid.className = "stage-triptych";
      [
        ["JPEG STOCK", s.orig_rel],
        ["CLEAR v5", s.clear_rel],
        ["FL v5 SOFT FILM", s.fl_rel]
      ].forEach(([label, src]) => {{
        const fig = document.createElement("figure");
        const img = document.createElement("img");
        img.src = src;
        img.alt = s.id + " " + label;
        const cap = document.createElement("figcaption");
        cap.textContent = label;
        fig.appendChild(img);
        fig.appendChild(cap);
        grid.appendChild(fig);
      }});
      stage.appendChild(grid);
    }} else {{
      const box = document.createElement("div");
      box.className = "stage-single";
      const img = document.createElement("img");
      img.src = activeMode === "orig" ? s.orig_rel : (activeMode === "clear" ? s.clear_rel : s.fl_rel);
      img.alt = s.id + " " + activeMode;
      box.appendChild(img);
      stage.appendChild(box);
    }}

    const m = s.metrics;
    const fc = m.frame_clip;
    const parts = [
      "ΔE00: C=" + fmtNum(m.global_de00_clear_vs_orig, 2) +
      " | F=" + fmtNum(m.global_de00_fl_vs_orig, 2) +
      " | C↔F=" + fmtNum(m.global_de00_clear_vs_fl, 2),
      "Frame clip254% O/C/F=" + fmtNum(fc.orig.any254_pct, 2) + "/" + fmtNum(fc.clear.any254_pct, 2) + "/" + fmtNum(fc.fl.any254_pct, 2)
    ];
    if (m.whites && m.whites.valid) {{
      parts.push("Whites clip254% O/C/F=" + fmtNum(m.whites.orig_clip254_pct, 2) + "/" + fmtNum(m.whites.clear_clip254_pct, 2) + "/" + fmtNum(m.whites.fl_clip254_pct, 2));
    }}
    if (m.skin && m.skin.valid) {{
      parts.push("Skin Δh C/F=" + fmtNum(m.skin.clear_dHue_deg, 1) + "°/" + fmtNum(m.skin.fl_dHue_deg, 1) + "°");
    }}
    if (m.hair_dark && m.hair_dark.valid) {{
      parts.push("Hair Ten/RMS% C/F=" + fmtNum(m.hair_dark.clear_norm_sharpness_retention_pct, 1) + "/" + fmtNum(m.hair_dark.fl_norm_sharpness_retention_pct, 1));
    }}
    metricsEl.textContent = parts.join("  ·  ");
  }}

  sceneBtns.forEach((btn, idx) => {{
    btn.addEventListener("click", () => {{ activeIdx = idx; render(); }});
  }});
  tabBtns.forEach((btn) => {{
    btn.addEventListener("click", () => {{ activeMode = btn.dataset.mode; render(); }});
  }});
  window.addEventListener("keydown", (ev) => {{
    if (ev.key === "1") {{ activeMode = "orig"; render(); }}
    else if (ev.key === "2") {{ activeMode = "clear"; render(); }}
    else if (ev.key === "3") {{ activeMode = "fl"; render(); }}
    else if (ev.key === "4") {{ activeMode = "triptych"; render(); }}
    else if (ev.key === "ArrowRight") {{ activeIdx = (activeIdx + 1) % data.scenes.length; render(); }}
    else if (ev.key === "ArrowLeft") {{ activeIdx = (activeIdx - 1 + data.scenes.length) % data.scenes.length; render(); }}
  }});
  render();
}})();
</script>
</body>
</html>
"""


def run_audit() -> dict[str, Any]:
    freeze = verify_freeze_integrity(REPO_ROOT, strict=True)
    xmp = verify_clear_v5_xmp(REPO_ROOT)
    engine = HOANGDualLookEngine(repo_root=REPO_ROOT, work_root=WORK_ROOT, verify_on_init=True)

    VIEWER_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    VIEWER_CROPS_DIR.mkdir(parents=True, exist_ok=True)

    scene_results: list[dict[str, Any]] = []
    crop_scene_ids = {t["scene_id"] for t in DOMAIN_CROP_TARGETS}
    cached_arrays: dict[str, tuple[np.ndarray, np.ndarray, np.ndarray, str]] = {}

    for spec in SCENES:
        src_path = WORK_ROOT / spec["rel_path"]
        if not src_path.is_file():
            raise FileNotFoundError(f"Missing real A7C scene asset: {src_path}")
        with Image.open(src_path) as raw_im:
            im = ImageOps.exif_transpose(raw_im).convert("RGB")
            orig = np.asarray(im, dtype=np.float32) / np.float32(255.0)
        clear = engine.apply_to_array(orig, "clear_v5", strength=1.0, domain="jpeg")
        fl = engine.apply_to_array(orig, "fl_v5", strength=1.0, domain="jpeg")

        sid = spec["id"]
        _save_preview_jpg(orig, VIEWER_MEDIA_DIR / f"{sid}_orig.jpg")
        _save_preview_jpg(clear, VIEWER_MEDIA_DIR / f"{sid}_clear.jpg")
        _save_preview_jpg(fl, VIEWER_MEDIA_DIR / f"{sid}_fl.jpg")
        _save_3col_strip(orig, clear, fl, VIEWER_MEDIA_DIR / f"{sid}_3col.jpg", max_panel_edge=760, is_png=False)

        metrics = measure_scene_6domains(orig, clear, fl)
        if sid in crop_scene_ids:
            cached_arrays[sid] = (orig, clear, fl, spec["data_type"])

        scene_results.append(
            {
                "id": sid,
                "title": spec["title"],
                "dataset": spec["dataset"],
                "data_type": spec["data_type"],
                "source_file": spec["rel_path"],
                "source_sha256": sha256_file(src_path),
                "width": int(orig.shape[1]),
                "height": int(orig.shape[0]),
                "domains": spec["domains"],
                "orig_rel": f"media/{sid}_orig.jpg",
                "clear_rel": f"media/{sid}_clear.jpg",
                "fl_rel": f"media/{sid}_fl.jpg",
                "strip_3col_rel": f"media/{sid}_3col.jpg",
                "metrics": metrics,
            }
        )

    domain_crops: list[dict[str, Any]] = []
    for target in DOMAIN_CROP_TARGETS:
        dom = target["domain"]
        sid = target["scene_id"]
        x, y, cw, ch = target["box_xywh"]
        orig, clear, fl, data_type = cached_arrays[sid]
        H, W = orig.shape[:2]
        assert 0 <= x and 0 <= y and x + cw <= W and y + ch <= H, f"Crop {dom} out of bounds for {sid} ({W}x{H})"
        o_c = orig[y : y + ch, x : x + cw]
        c_c = clear[y : y + ch, x : x + cw]
        f_c = fl[y : y + ch, x : x + cw]
        _save_png(o_c, VIEWER_CROPS_DIR / f"{dom}_orig.png")
        _save_png(c_c, VIEWER_CROPS_DIR / f"{dom}_clear.png")
        _save_png(f_c, VIEWER_CROPS_DIR / f"{dom}_fl.png")
        _save_3col_strip(o_c, c_c, f_c, VIEWER_CROPS_DIR / f"{dom}_3col.png", max_panel_edge=0, is_png=True)
        rm = measure_crop_region(o_c, c_c, f_c)
        domain_crops.append(
            {
                "domain": dom,
                "label": target["label"],
                "scene_id": sid,
                "data_type": data_type,
                "box_xywh": [x, y, cw, ch],
                "box_xyxy": [x, y, x + cw, y + ch],
                "orig_rel": f"media/crops/{dom}_orig.png",
                "clear_rel": f"media/crops/{dom}_clear.png",
                "fl_rel": f"media/crops/{dom}_fl.png",
                "strip_3col_rel": f"media/crops/{dom}_3col.png",
                "region_metrics": rm,
            }
        )

    export_csv_tables(scene_results, domain_crops)

    payload: dict[str, Any] = {
        "schema_version": "phase16-6domain-audit/1.0",
        "real_camera_deployment": REAL_CAMERA_DEPLOYMENT,
        "camera_firmware_status": CAMERA_FIRMWARE_STATUS,
        "freeze_integrity": {k: v for k, v in freeze.items() if k != "entries"},
        "clear_v5_xmp": xmp,
        "fl_v5_raw_xmp_policy": "FORBIDDEN (PolicyViolationError — STRICT JPEG-ONLY)",
        "synthetic_ramps": measure_synthetic_ramps(engine),
        "phase15_bzlook_parity": extract_phase15_parity(),
        "aggregate_6domains": aggregate_domains(scene_results),
        "domain_crops": domain_crops,
        "scenes": scene_results,
        "offgrid_parity_rows": _load_offgrid_rows(),
        "stress_summary": _load_stress_summary(),
        "community_matrix": list(COMMUNITY_MATRIX),
    }

    html_text = build_offline_html(payload)
    assert "console.log(" not in html_text
    assert "https://" not in html_text
    assert "http://" not in html_text

    # Write unified handoff viewer
    (VIEWER_DIR / "index.html").write_text(html_text, encoding="utf-8")
    (VIEWER_DIR / "phase16_6domain_metrics.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Sync backward-compatible REVIEW_PHASE16_DUAL_LOOK folder
    rev_media = REVIEW_DIR / "media"
    rev_crops = rev_media / "crops"
    rev_media.mkdir(parents=True, exist_ok=True)
    rev_crops.mkdir(parents=True, exist_ok=True)
    for p in VIEWER_MEDIA_DIR.glob("*.*"):
        shutil.copy2(p, rev_media / p.name)
    for p in VIEWER_CROPS_DIR.glob("*.*"):
        shutil.copy2(p, rev_crops / p.name)
    (REVIEW_DIR / "phase16_6domain_metrics.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (REVIEW_DIR / "index.html").write_text(html_text, encoding="utf-8")
    return payload


def main() -> int:
    payload = run_audit()
    agg = payload["aggregate_6domains"]
    print(f"PHASE 16 3-WAY AUDIT COMPLETE -> {VIEWER_DIR}")
    print(f"Scenes: {len(payload['scenes'])} | Aligned 1:1 Crops: {len(payload['domain_crops'])}")
    print(json.dumps(agg, indent=2, ensure_ascii=False))
    print("Synthetic ramps:", json.dumps(payload["synthetic_ramps"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
