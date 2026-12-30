# PHASE 22E.3 PHẦN 2 — CHẤM ĐỘC LẬP 32 PNG GAP-FIX

> **CANDIDATE — LEVEL B OFFLINE SIMULATION.** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`. Kết quả simulator không suy ra BIONZ X/máy thật; AWB động, Memory Recall và Tamron G2 vẫn `UNVERIFIED (REAL CAMERA REQUIRED)`.

## 1. Kiểm toán chống rò rỉ, WB và byte-check

- Tải tuần tự từng tệp từ PC: 4 tệp text/code trước, sau đó 32/32 PNG theo thứ tự `render_manifest_22e3.json`; không GUI/PC-control/Git/cài gói/sửa nguồn.
- `phase22e3_candidates.json` khóa 4 biến thể lúc `2026-12-23T02:38:47.493007+00:00`; render manifest sinh `2026-12-23T02:39:39.756783+00:00`. File PC `phase22e3_candidates.json` created/modified 02:38:47Z, PNG Hold-out đầu tiên S04 tạo 02:39:08Z, sau khóa.
- Code: variants hard-code là giả thuyết kỹ thuật; metrics/CSV lookup chỉ trên cache Tuning S01/S02/S03/S05/S06, ghi candidates JSON trước vòng render S01–S08. Trong candidates JSON/note, S04/S07/S08 chỉ xuất hiện trong danh sách `holdout_scenes_unscored`/mô tả 32 ảnh; **0 metric Hold-out** của Antigravity. Audit tĩnh không chứng minh lịch sử thao tác ngoài code/data.
- Recipes hợp lệ: cả 4 dùng B2.5/M1.5 (B/A bước 0,5; G/M bước 0,25). Render dùng `simulate_native_relative(ooc, shot_rec, target_recipe)` với shot state MakerNote 0x2026 của ảnh nguồn, tức gain tương đối target-vs-as-shot, không cộng kép WB baked; đây là cùng cơ chế đã audit 22E.2, vẫn Level B.
- Byte-check **32/32 PASS**: SHA-256 và size khớp render manifest 32/32; long edge 1200 (1200×800 hoặc 800×1200), RGB 8-bit, EXIF orientation 1, ICC `sRGB IEC61966-2.1` 3.144 byte, ICC SHA-256 `2b3aa1645779a9e634744faf9b01e9102b0c9b88fd6deced7934df86b949af7e`, 0 PNG text chunk (tEXt/zTXt/iTXt). Không kiểm thị giác riêng từng ảnh để tuyên bố 0 watermark; code render sạch + 0 text chunk là bằng chứng đã có.
- Manifest `phase22e3_manifest.json`: schema `phase22c-manifest-v2`, evidence B, preprocessing toàn false, relative_path, Target cache `renders_22e`, 8 ROI Phase 22C nguyên vẹn. Harness v2.1 self-test PASS, validate exit 0, run exit 0 (720 rows gồm Baseline/22B/c1 cho HTML; metrics xuất riêng 288 rows của 4 biến thể mới, cross-scene 68 rows).
- Ghép metrics mới với 22E.2 không đổi số cũ: scorer v1.1 combined 14 cấu hình × 2 split = 28 dòng; đối chiếu 10 cấu hình cũ × 2 split, 710 ô số, `max_abs_diff = 0`. Weights/formula khóa 35/20/15/10/10/5/5.
- HTML nhúng 348 crop 1:1, 5 vùng da/tóc-mắt/váy trắng/trời/cây xanh, cột Reference | Baseline | 22B | 22E.2 c1 | biến thể 22E.3 theo từng look.

## 2. Bảng xếp hạng hợp nhất 7 trọng số + stability

### CLEAR — tuning

| Hạng | Variant | Total | Core mean | Core SD | Worst scene | Skin Δh abs | Shadow clip mean/worst % | Highlight clip mean/worst % | Coverage % | Warnings |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 1 | `clear_22e_c1` | 52.60 | 2.013 | 0.260 | S03 (2.287) | 5.61° | 0.187/0.920 | 2.737/12.531 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 2 | `clear_22b` | 52.56 | 2.013 | 0.185 | S03 (2.232) | 6.37° | 1.771/8.118 | 3.095/13.773 | 100 | SHADOW_CLIPPING;HIGHLIGHT_CLIPPING_EXCESS |
| 3 | `clear_22e_c1_dro_lv2` | 49.84 | 2.228 | 0.241 | S03 (2.450) | 6.01° | 0.333/1.625 | 2.735/12.526 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 4 | `clear_22e_c1_dro_auto` | 49.58 | 2.238 | 0.300 | S01 (2.525) | 5.90° | 0.255/1.229 | 2.735/12.528 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 5 | `clear_22e_c2` | 41.58 | 2.862 | 0.295 | S01 (3.270) | 5.85° | 0.823/2.989 | 2.780/12.729 | 100 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS |
| 6 | `baseline_william` | 34.49 | 3.525 | 0.508 | S05 (4.344) | 5.03° | 0.514/1.737 | 2.770/12.857 | 100 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS |
| 7 | `clear_22e_c3` | 33.90 | 3.730 | 0.597 | S01 (4.492) | 8.15° | 0.002/0.006 | 2.813/12.504 | 100 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |

### CLEAR — holdout (chỉ chẩn đoán, không tuning lại)

| Hạng | Variant | Total | Core mean | Core SD | Worst scene | Skin Δh abs | Shadow clip mean/worst % | Highlight clip mean/worst % | Coverage % | Warnings |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 1 | `clear_22b` | 57.55 | 1.792 | 0.286 | S04 (2.059) | 2.45° | 0.987/2.157 | 0.639/1.860 | 95 | LOW_COVERAGE |
| 2 | `clear_22e_c1` | 56.97 | 1.859 | 0.319 | S04 (2.256) | 2.55° | 0.253/0.498 | 0.544/1.623 | 95 | LOW_COVERAGE |
| 3 | `clear_22e_c1_dro_lv2` | 53.71 | 2.095 | 0.349 | S04 (2.549) | 2.62° | 0.336/0.504 | 0.544/1.623 | 95 | LOW_COVERAGE |
| 4 | `clear_22e_c1_dro_auto` | 51.36 | 2.296 | 0.296 | S04 (2.642) | 2.50° | 0.386/0.641 | 0.544/1.623 | 95 | LOW_COVERAGE |
| 5 | `clear_22e_c2` | 42.43 | 3.016 | 0.272 | S04 (3.398) | 2.42° | 0.683/1.397 | 0.563/1.678 | 95 | LOW_COVERAGE |
| 6 | `clear_22e_c3` | 36.09 | 3.705 | 0.509 | S04 (4.390) | 1.79° | 0.000/0.000 | 0.534/1.599 | 95 | WORST_CASE_COLLAPSE;LOW_COVERAGE |
| 7 | `baseline_william` | 34.56 | 3.867 | 0.440 | S04 (4.239) | 3.99° | 0.426/0.766 | 0.585/1.748 | 95 | WORST_CASE_COLLAPSE;LOW_COVERAGE |

### FL — tuning

| Hạng | Variant | Total | Core mean | Core SD | Worst scene | Skin Δh abs | Shadow clip mean/worst % | Highlight clip mean/worst % | Coverage % | Warnings |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 1 | `fl_aux_m15` | 46.07 | 2.306 | 0.986 | S05 (4.033) | 7.69° | 0.002/0.007 | 2.636/12.085 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 2 | `fl_22b` | 45.16 | 2.510 | 0.826 | S05 (3.885) | 7.60° | 0.001/0.001 | 2.690/12.327 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 3 | `fl_22e_c1_m15` | 45.16 | 2.383 | 0.924 | S05 (4.122) | 7.92° | 0.002/0.007 | 2.542/11.774 | 100 | HIGHLIGHT_CLIPPING_EXCESS |
| 4 | `fl_22e_c1` | 44.82 | 2.426 | 0.881 | S05 (4.068) | 8.46° | 0.002/0.007 | 2.515/11.648 | 100 | HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| 5 | `baseline_william` | 40.44 | 2.859 | 1.019 | S05 (4.823) | 8.15° | 0.514/1.737 | 2.770/12.857 | 100 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| 6 | `fl_22e_c2` | 40.40 | 2.834 | 0.966 | S05 (4.708) | 9.63° | 0.001/0.004 | 2.428/11.250 | 100 | WORST_CASE_COLLAPSE;SKIN_HUE_DRIFT |
| 7 | `fl_22e_c3` | 39.98 | 2.898 | 0.871 | S05 (4.634) | 9.58° | 0.001/0.005 | 2.405/11.149 | 100 | WORST_CASE_COLLAPSE;SKIN_HUE_DRIFT |

### FL — holdout (chỉ chẩn đoán, không tuning lại)

| Hạng | Variant | Total | Core mean | Core SD | Worst scene | Skin Δh abs | Shadow clip mean/worst % | Highlight clip mean/worst % | Coverage % | Warnings |
|---:|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| 1 | `fl_aux_m15` | 62.25 | 1.935 | 0.330 | S08 (2.401) | 0.56° | 0.141/0.422 | 0.532/1.593 | 95 | LOW_COVERAGE |
| 2 | `fl_22e_c1_m15` | 62.14 | 1.899 | 0.200 | S08 (2.181) | 0.58° | 0.004/0.012 | 0.526/1.574 | 95 | LOW_COVERAGE |
| 3 | `fl_22e_c1` | 61.96 | 1.847 | 0.147 | S08 (2.055) | 1.20° | 0.003/0.010 | 0.526/1.577 | 95 | LOW_COVERAGE |
| 4 | `fl_22b` | 59.23 | 2.054 | 0.354 | S08 (2.462) | 0.57° | 0.167/0.500 | 0.557/1.663 | 95 | LOW_COVERAGE |
| 5 | `fl_22e_c2` | 53.72 | 2.197 | 0.247 | S04 (2.517) | 0.62° | 0.000/0.000 | 0.511/1.531 | 95 | LOW_COVERAGE |
| 6 | `fl_22e_c3` | 52.53 | 2.300 | 0.118 | S08 (2.405) | 1.68° | 0.000/0.000 | 0.499/1.494 | 95 | LOW_COVERAGE |
| 7 | `baseline_william` | 51.60 | 2.428 | 0.189 | S08 (2.570) | 1.21° | 0.426/0.766 | 0.585/1.748 | 95 | LOW_COVERAGE |

## 3. Soi S05 / S06 / S08

### S05 FL (Tuning, worst scene của mọi FL)

| Variant | Full ΔE med | Skin ΔE med | Skin Δh med | Skin ΔL/ΔC med | Sky ΔE med | Sky ΔC med | White ΔE | Greenery ΔE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|

| `baseline_william` | 7.422 | 5.907 | 14.55° | -2.39/0.69 | 10.634 | -2.82 | 0.952 | 1.941 |
| `fl_22b` | 5.384 | 4.421 | 11.50° | 0.99/0.87 | 7.848 | 0.91 | 1.252 | 2.466 |
| `fl_22e_c1` | 6.109 | 4.624 | 10.99° | 2.02/-2.13 | 8.670 | -4.17 | 1.246 | 1.409 |
| `fl_aux_m15` | 6.025 | 4.764 | 11.99° | 2.00/-0.37 | 8.646 | -1.07 | 0.950 | 1.541 |
| `fl_22e_c1_m15` | 6.236 | 4.943 | 11.91° | 2.04/-1.93 | 8.733 | -3.80 | 1.136 | 1.410 |

Nhận xét S05: `fl_aux_m15` cải thiện full-frame (6,025 < c1 6,109), sky ΔE/ΔC (8,646/−1,07 so với c1 8,670/−4,17) và white dress (0,950), nhưng skin ΔE S05 xấu hơn c1 (4,764 > 4,624) và sky vẫn xa 22B (7,848). `fl_22e_c1_m15` không cải thiện S05: full 6,236, skin 4,943, sky 8,733. S05 vẫn worst-case của cả hai biến thể mới.

### S06 CLEAR (Tuning, shadow/highlight)

| Variant | Full ΔE med | Shadow clip % (ref 0,279) | Highlight clip % (ref 9,822) | Shadow ROI ΔE | Shadow ΔL med | Shadow gradient ratio | Highlight ROI ΔE | Skin ΔE |
|---|---:|---:|---:|---:|---:|---:|---:|---:|

| `baseline_william` | 2.150 | 1.737 | 12.857 | 0.792 | -0.333 | 0.951 | 3.973 | 3.360 |
| `clear_22b` | 1.481 | 8.118 | 13.773 | 1.538 | 1.250 | 1.034 | 2.559 | 2.484 |
| `clear_22e_c1` | 1.344 | 0.920 | 12.531 | 0.802 | 0.304 | 0.944 | 2.120 | 2.002 |
| `clear_22e_c1_dro_lv2` | 1.566 | 1.625 | 12.526 | 0.947 | -0.658 | 0.945 | 2.409 | 2.316 |
| `clear_22e_c1_dro_auto` | 1.434 | 1.229 | 12.528 | 1.224 | -0.156 | 0.942 | 2.218 | 2.101 |

S06 FL phụ trợ: aux full ΔE 1,267 (tốt nhất), c1_m15 1,721, c1 1,811, 22B 1,563; shadow clip FL đều 0,000%, highlight aux 12,085% / c1_m15 11,774% / c1 11,648% / 22B 12,327%.

### S08 (Hold-out chẩn đoán; face/eyes/white/backlight MISSING_ROI)

| Look | Variant | Full ΔE med | Shadow clip % | Highlight clip % | Shadow ROI ΔE | Shadow ΔL | Shadow gradient | Sky ΔE | Greenery ΔE |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|

| CLEAR | `clear_22b` | 1.690 | 2.157 (ref 0.000) | 1.860 (ref 1.435) | 1.661 | 1.505 | 0.939 | 1.578 | 2.902 |
| CLEAR | `clear_22e_c1` | 1.616 | 0.251 (ref 0.000) | 1.623 (ref 1.435) | 1.155 | 0.499 | 0.895 | 1.551 | 2.942 |
| CLEAR | `clear_22e_c1_dro_lv2` | 2.131 | 0.494 (ref 0.000) | 1.623 (ref 1.435) | 1.098 | -0.712 | 0.879 | 2.123 | 3.166 |
| CLEAR | `clear_22e_c1_dro_auto` | 2.570 | 0.641 (ref 0.000) | 1.623 (ref 1.435) | 1.553 | -1.383 | 0.901 | 2.613 | 3.360 |
| FL | `fl_22b` | 1.606 | 0.000 (ref 0.017) | 1.663 (ref 1.323) | 1.616 | 1.814 | 0.909 | 1.494 | 4.782 |
| FL | `fl_22e_c1` | 1.404 | 0.000 (ref 0.017) | 1.577 (ref 1.323) | 0.694 | 0.035 | 0.898 | 1.349 | 4.109 |
| FL | `fl_aux_m15` | 1.779 | 0.000 (ref 0.017) | 1.593 (ref 1.323) | 0.955 | 0.114 | 0.921 | 1.701 | 4.848 |
| FL | `fl_22e_c1_m15` | 1.572 | 0.000 (ref 0.017) | 1.574 (ref 1.323) | 0.854 | 0.078 | 0.901 | 1.383 | 4.239 |

## 4. Chẩn đoán và chốt cuối Level B

### FL: thay `fl_22e_c1` bằng `fl_aux_m15`; gỡ bảo lưu chính, giữ cảnh báo S05/highlight

- `fl_aux_m15` = Light, Contrast 0, Saturation +1, Sharpness −2, AWB B2.5/M1.5, DRO Auto.
- Tuning **46,07**, vượt FL 22B 45,16 (+0,91) và c1 44,82 (+1,25); skin Δh abs **7,69° ≤ 8,0°**, cờ `SKIN_HUE_DRIFT` bị triệt trên Tuning. Hold-out chẩn đoán **62,25**, cao nhất FL; DRO Auto sạch shadow clip Tuning (worst 0,007%).
- `fl_22e_c1_m15` cũng triệt cờ sát ngưỡng (7,92°) nhưng Tuning 45,1582, thực chất hòa/thua FL 22B 45,1589 (−0,0007), S05 xấu đi; không chọn.
- Vì hai lý do bảo lưu gốc (Tuning dưới 22B + SKIN_HUE_DRIFT) đã được gỡ ở Level B, **HOANG FL STORYTELLING chốt `fl_aux_m15`, gỡ nhãn bảo lưu chính**. Không phải PASS tuyệt đối: S05 vẫn worst, skin ΔE S05 chưa hơn c1, sky S05 vẫn yếu hơn 22B, `HIGHLIGHT_CLIPPING_EXCESS` còn, S08 full/shadow yếu hơn c1 (full 1,779 so với 1,404; shadow clip 0,422% so với 0,000%) dù tổng Hold-out cao nhất. Thẻ bỏ túi phải ghi các cảnh báo này, không trình bày ngang CLEAR.

### CLEAR: giữ `clear_22e_c1` DRO Lv3; cứu cánh 1 bước = DRO Lv2

- `clear_22e_c1` Lv3 vẫn thắng Tuning 52,60 và Hold-out chẩn đoán 56,97; S06 shadow clip 0,920%, highlight 12,531% (ref 9,822%, còn `HIGHLIGHT_CLIPPING_EXCESS`), S08 full 1,616/shadow clip 0,251%.
- Lv2: Tuning 49,84, Hold-out 53,71; Auto: 49,58 / 51,36. Lv2 thắng Auto ở cả hai split và S08 (full 2,131 so với 2,570; shadow clip 0,494% so với 0,641%), lại là nấc cố định dễ dự đoán hơn DRO Auto trên máy thật chưa kiểm chứng.
- Đánh đổi cứu cánh Lv2: S06 shadow tối hơn (ΔL −0,658), shadow clip tăng 0,920% → 1,625%, highlight gần như không đổi (12,526%). Chỉ dùng khi Lv3 nâng bóng quá/washed hoặc muốn giảm một nấc DRO; không dùng để chữa highlight clipping và không thay cấu hình chính.
- **HOANG CLEAR EVERYDAY chốt giữ nguyên:** Light 0/+2/−2, AWB B2.5/M1.5, DRO Lv3; **rescue ghi trên thẻ: DRO Lv2** (không ghi DRO Auto làm cứu cánh chính).

## 5. Lệnh vá gộp cho Antigravity (Neon lập một lần)

1. QuickCard/field kit: FL đổi sang `fl_aux_m15` Light 0/+1/−2 B2.5/M1.5 DRO Auto, ghi gỡ bảo lưu chính Level B kèm cảnh báo S05 worst/sky yếu/highlight excess/S08 shadow; CLEAR giữ Lv3, rescue Lv2 với điều kiện dùng và đánh đổi shadow clip; bổ sung cảnh báo CLEAR highlight excess còn thiếu ở phần 1.
2. Pipeline Level C v2 bám `LEVEL_C_CONTRACT_V2.md`/mapping/schema và scorer/harness v1.1/v2.1 đã khóa; không auto-pair, không đổi weights/formula.
3. Mọi nhãn giữ `CANDIDATE — LEVEL B`, `REAL CAMERA DEPLOYMENT: NO-GO`, `isp_sync_gate=0`; không suy ra máy thật trước Level C.

