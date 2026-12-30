# PHASE 22E.3 — GHI CHÚ VÁ KHE HỞ `FL AUX` / `M1.5` & `DRO` DỰ PHÒNG (TUNING-ONLY)

> **Cấp bằng chứng:** `LEVEL B — OFFLINE SIMULATION CANDIDATE` *(chưa nghiệm thu Cấp C trên thân máy thật)*
> **Rào chắn:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`
> **Chống rò rỉ Hold-out:** Toàn bộ chỉ số dưới đây đo **CHỈ trên 5 cảnh Tuning (`S01, S02, S03, S05, S06`)** ở `900px stride-1`. Danh sách 4 biến thể được khóa tại `2026-12-23T02:38:47.493007+00:00` **TRƯỚC** khi xuất 32 ảnh sạch `1200px` cho Muse chấm độc lập.

## 1. Nhánh `HOANG FL STORYTELLING` (`100%`) — Vá `FL Aux` & Kiểm giả thuyết `M1.25 → M1.5`

| Vai trò | Thiết lập `ILCE-7C FW 2.03` | `stab` | Mean `ΔE00` | Worst `ΔE00` | `skin ΔE00` (`Δh°`) | `S06 ΔL*` | `hiExcMax` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `fl_22e_c1 (22E.1)` | `Light (+0/+0/-2) · B2.5, M1.25 · DRO Auto` | 3.716 | 2.802 | 5.704 (S05) | 2.273 (+3.40°) | +0.744 | 1.87% |
| `fl_22b (22B)` | `Clear (-1/-1/-2) · B2.5, M1.5 · DRO Lv5` | 4.492 | 2.847 | 5.275 (S05) | 1.726 (+2.35°) | +1.171 | 2.58% |
| `**fl_aux_m15 (NEW)**` | `Light (+0/+1/-2) · B2.5, M1.5 · DRO Auto` | 4.069 | 2.774 | 5.580 (S05) | 1.565 (+2.30°) | +0.735 | 2.25% |
| `**fl_22e_c1_m15 (NEW)**` | `Light (+0/+0/-2) · B2.5, M1.5 · DRO Auto` | 3.689 | 2.788 | 5.772 (S05) | 2.071 (+2.32°) | +0.761 | 1.94% |

## 2. Nhánh `HOANG CLEAR EVERYDAY` (`75%`) — So sánh `DRO Lv3` vs `DRO Lv2` & `DRO Auto`

| Vai trò | Thiết lập `ILCE-7C FW 2.03` | `stab` | Mean `ΔE00` | Worst `ΔE00` | `skin ΔE00` (`Δh°`) | `S06 ΔL*` | `hiExcMax` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `clear_22e_c1 (22E.1)` | `Light (+0/+2/-2) · B2.5, M1.5 · DRO Lv3` | 3.868 | 2.574 | 3.545 (S05) | 3.575 (+9.40°) | -0.206 | 2.45% |
| `clear_22b (22B)` | `Light (+0/+3/-1) · B2.5, M1.5 · DRO Lv4` | 3.864 | 2.421 | 3.298 (S05) | 3.302 (+9.48°) | +0.649 | 3.24% |
| `**clear_22e_c1_dro_lv2 (NEW)**` | `Light (+0/+2/-2) · B2.5, M1.5 · DRO Lv2` | 4.032 | 2.802 | 3.651 (S05) | 3.891 (+9.25°) | -1.141 | 2.45% |
| `**clear_22e_c1_dro_auto (NEW)**` | `Light (+0/+2/-2) · B2.5, M1.5 · DRO Auto` | 4.068 | 2.804 | 3.716 (S05) | 3.903 (+9.28°) | -0.527 | 2.45% |

## 3. Gói bàn giao cho Muse chấm độc lập (`renders_22e3/`)

- **Số ảnh sạch:** `32/32` PNG (`4` biến thể × `8` cảnh `S01–S08`), `1200×800` / `800×1200`, RGB 8-bit, Orientation 1, nhúng chuẩn `sRGB IEC61966-2.1`, `0` watermark, `0` PNG text chunk.
- **Manifest & khóa ứng viên:** `render_manifest_22e3.json` (đủ SHA-256 `32/32` ảnh) · `phase22e3_candidates.json`.
- **Toàn vẹn nguồn:** `8/8` ảnh OOC giữ nguyên SHA-256 (`0` sidecar); không chạm `antigravity_field_kit/`, `renders_22e/`, `muse/` hay lịch sử Git.
