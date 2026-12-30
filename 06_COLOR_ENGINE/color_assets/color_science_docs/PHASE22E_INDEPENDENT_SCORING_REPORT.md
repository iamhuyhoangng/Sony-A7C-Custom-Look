# PHASE 22E.2 — INDEPENDENT SCORING REPORT
> **CANDIDATE — LEVEL B OFFLINE SIMULATION. REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate=0.** Ảnh 1200px không đại diện độ nét/chi tiết/nhiễu 24MP gốc. Hold-out chỉ chẩn đoán, không dùng tuning lại.
## 1. Kiểm toán chống rò rỉ / WB / AWB
- **Hold-out leakage: PASS trong bằng chứng code/data.** `phase22e_matrix_search.py` chỉ load/score/rank/lock trên TUNING_IDS S01,S02,S03,S05,S06, có assert loại S04,S07,S08; CSV 11.276 dòng, worst_scene_id chỉ S01/S02/S03/S05; candidates locked 02:00:27 UTC trước render hold-out từ 02:00:28 UTC; hold-out chỉ render sau khóa, không metrics trong JSON/report Antigravity. Giới hạn: audit tĩnh + dữ liệu, không chứng minh lịch sử thao tác ngoài code.
- **WB: PASS bước hợp lệ + không cộng kép trong mô hình.** Matrix B/A bước 0.5, G/M bước 0.25; mọi c1/c2/c3 hợp lệ. `simulate_native_relative` dùng gain tương đối g(candidate)/g(shot MakerNote 0x2026), nên WB baked không bị áp lại tuyệt đối. Đây là tính nhất quán simulator Level B, không phải bằng chứng BIONZ X/AWB thật.
- **AWB/Tamron G2: giữ UNVERIFIED (REAL CAMERA REQUIRED).** Báo cáo AWB gắn nhãn rõ dynamic AWB, Memory Recall, Tamron warmth là giả thuyết chưa đo gray-card/ColorChecker.
- **FL Aux: MISSING_RENDER.** renders_22e có 12 role × 8 cảnh = 96, không có fl_aux; không chấm FL Aux trên nền 1200px và không chế số.

## 2. Coverage / byte-check / harness
- Tải tuần tự **96/96 PNG**, cache VM; SHA-256 + kích thước khớp render_manifest **96/96**; long edge 1200 (1200×800 hoặc 800×1200), RGB 8-bit, orientation 1, ICC nhúng **sRGB IEC61966-2.1** 3.144 byte **96/96**, 0 PNG text chunk. Không watermark theo code render sạch + 0 text chunk; kiểm tra thị giác toàn bộ 96 không thực hiện, nên tuyên bố watermark dựa code/metadata.
- Manifest tái dùng **chính xác ROI chuẩn hóa Phase 22C**, preprocessing auto_exposure=false, auto_wb=false, histogram_stretch=false, resize=false; harness validate PASS; metrics 720 dòng, cross-scene 170 dòng, evidence_level=B.
- Scorer nguyên khóa weights **35/20/15/10/10/5/5**, self-test PASS. Shadow clipping của harness/scorer là % pixel min(R,G,B)≤1; khác định nghĩa Antigravity max(R,G,B)≤1 nên S06 CLEAR 22B là 8,118% ở harness so với 7,184% đã báo trước—cùng kết luận clipping nặng, không so trực tiếp tuyệt đối.

## 3. Xếp hạng 7 trọng số + Stability
| Look | Split | Config | Total | Skin35 | Cons20 | White15 | Eyes10 | Foliage10 | Sky5 | Atm5 | Core mean/SD/worst(scene) | Shadow mean/worst% | Highlight mean/worst% | Skin Δh abs | Skin ΔC abs | Warnings |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|
| CLEAR | holdout | clear_22b | 57.55 | 56.4 | 58.6 | 60.1 | 62.2 | 46.2 | 67.1 | nan | 1.792/0.286/2.059 (S04) | 0.987/2.157 | 0.639/1.860 | 2.45° | 0.35 | LOW_COVERAGE |
| CLEAR | holdout | clear_22e_c1 | 56.97 | 57.1 | 56.3 | 61.6 | 60.3 | 42.7 | 66.7 | nan | 1.859/0.319/2.256 (S04) | 0.253/0.498 | 0.544/1.623 | 2.55° | 0.21 | LOW_COVERAGE |
| CLEAR | holdout | clear_22e_c2 | 42.43 | 42.9 | 42.6 | 48.1 | 43.8 | 30.0 | 43.6 | nan | 3.016/0.272/3.398 (S04) | 0.683/1.397 | 0.563/1.678 | 2.42° | 0.06 | LOW_COVERAGE |
| CLEAR | holdout | clear_22e_c3 | 36.09 | 38.7 | 33.0 | 43.7 | 35.7 | 22.8 | 34.8 | nan | 3.705/0.509/4.390 (S04) | 0.000/0.000 | 0.534/1.599 | 1.79° | 0.64 | WORST_CASE_COLLAPSE;LOW_COVERAGE |
| CLEAR | holdout | baseline_william | 34.56 | 36.2 | 33.4 | 36.9 | 36.3 | 21.0 | 44.7 | nan | 3.867/0.440/4.239 (S04) | 0.426/0.766 | 0.585/1.748 | 3.99° | 0.42 | WORST_CASE_COLLAPSE;LOW_COVERAGE |
| CLEAR | tuning | clear_22e_c1 | 52.60 | 57.1 | 55.6 | 44.1 | 56.0 | 44.4 | 50.7 | 45.5 | 2.013/0.260/2.287 (S03) | 0.187/0.920 | 2.737/12.531 | 5.61° | 0.74 | HIGHLIGHT_CLIPPING_EXCESS |
| CLEAR | tuning | clear_22b | 52.56 | 55.8 | 56.8 | 42.3 | 57.0 | 45.8 | 53.1 | 48.0 | 2.013/0.185/2.232 (S03) | 1.771/8.118 | 3.095/13.773 | 6.37° | 0.81 | SHADOW_CLIPPING;HIGHLIGHT_CLIPPING_EXCESS |
| CLEAR | tuning | clear_22e_c2 | 41.58 | 47.1 | 44.0 | 29.2 | 44.5 | 35.7 | 45.2 | 32.9 | 2.862/0.295/3.270 (S01) | 0.823/2.989 | 2.780/12.729 | 5.85° | 1.13 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS |
| CLEAR | tuning | baseline_william | 34.49 | 41.6 | 34.0 | 21.1 | 39.4 | 29.8 | 38.2 | 22.3 | 3.525/0.508/4.344 (S05) | 0.514/1.737 | 2.770/12.857 | 5.03° | 0.81 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS |
| CLEAR | tuning | clear_22e_c3 | 33.90 | 40.7 | 32.0 | 26.6 | 33.3 | 27.0 | 40.2 | 24.3 | 3.730/0.597/4.492 (S01) | 0.002/0.006 | 2.813/12.504 | 8.15° | 0.82 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| FL | holdout | fl_22e_c1 | 61.96 | 68.1 | 59.7 | 54.6 | 67.3 | 47.4 | 68.4 | nan | 1.847/0.147/2.055 (S08) | 0.003/0.010 | 0.526/1.577 | 1.20° | 1.30 | LOW_COVERAGE |
| FL | holdout | fl_22b | 59.23 | 69.2 | 53.2 | 55.6 | 63.3 | 33.3 | 67.8 | nan | 2.054/0.354/2.462 (S08) | 0.167/0.500 | 0.557/1.663 | 0.57° | 0.73 | LOW_COVERAGE |
| FL | holdout | fl_22e_c2 | 53.72 | 53.2 | 53.0 | 57.5 | 56.4 | 41.5 | 68.2 | nan | 2.197/0.247/2.517 (S04) | 0.000/0.000 | 0.511/1.531 | 0.62° | 1.72 | LOW_COVERAGE |
| FL | holdout | fl_22e_c3 | 52.53 | 50.5 | 54.3 | 57.3 | 53.6 | 44.8 | 58.8 | nan | 2.300/0.118/2.405 (S08) | 0.000/0.000 | 0.499/1.494 | 1.68° | 1.74 | LOW_COVERAGE |
| FL | holdout | baseline_william | 51.60 | 56.9 | 51.7 | 51.6 | 57.1 | 21.6 | 62.9 | nan | 2.428/0.189/2.570 (S08) | 0.426/0.766 | 0.585/1.748 | 1.21° | 0.04 | LOW_COVERAGE |
| FL | tuning | fl_22b | 45.16 | 51.3 | 38.5 | 43.3 | 52.3 | 35.7 | 44.1 | 40.4 | 2.510/0.826/3.885 (S05) | 0.001/0.001 | 2.690/12.327 | 7.60° | 0.94 | HIGHLIGHT_CLIPPING_EXCESS |
| FL | tuning | fl_22e_c1 | 44.82 | 45.7 | 37.6 | 47.5 | 54.5 | 47.2 | 40.4 | 39.6 | 2.426/0.881/4.068 (S05) | 0.002/0.007 | 2.515/11.648 | 8.46° | 1.72 | HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| FL | tuning | baseline_william | 40.44 | 48.8 | 31.6 | 35.1 | 51.6 | 30.7 | 38.5 | 32.6 | 2.859/1.019/4.823 (S05) | 0.514/1.737 | 2.770/12.857 | 8.15° | 0.34 | WORST_CASE_COLLAPSE;HIGHLIGHT_CLIPPING_EXCESS;SKIN_HUE_DRIFT |
| FL | tuning | fl_22e_c2 | 40.40 | 42.1 | 32.5 | 43.6 | 47.6 | 41.9 | 37.2 | 36.4 | 2.834/0.966/4.708 (S05) | 0.001/0.004 | 2.428/11.250 | 9.63° | 1.78 | WORST_CASE_COLLAPSE;SKIN_HUE_DRIFT |
| FL | tuning | fl_22e_c3 | 39.98 | 40.1 | 33.1 | 44.5 | 46.5 | 44.4 | 36.3 | 34.8 | 2.898/0.871/4.634 (S05) | 0.001/0.005 | 2.405/11.149 | 9.58° | 1.88 | WORST_CASE_COLLAPSE;SKIN_HUE_DRIFT |

Hold-out atmosphere MISSING_ROI toàn bộ và LOW_COVERAGE; điểm hold-out đã renormalize trọng số, chỉ chẩn đoán.

## 4. S05 / S06 / S08
- **S05:** CLEAR c1 không còn worst tuning (worst S03), nhưng sky ΔE median 5,273 tệ hơn CLEAR 22B 4,804, ΔC sky −8,94 (mất chroma trời). FL c1 vẫn worst S05, skin Δh tuning abs 8,46° và SKIN_HUE_DRIFT; S05 face Δh +10,99°, sky ΔE 8,670. Bảo thủ **không chữa được S05 FL**, chỉ giảm nhẹ so với FL 22B face Δh +11,50°.
- **S06:** CLEAR c1 dập shadow clipping harness 8,118% → **0,920%** (ref 0,279%), c2 2,989%, c3 0,000%; highlight 13,773% → c1 **12,531%** (ref 9,822%, excess +2,709 điểm %), vẫn HIGHLIGHT_CLIPPING_EXCESS. FL c1 highlight 11,648% (ref 9,610%), shadow 0%.
- **S08:** face/eyes/white/backlight MISSING_ROI theo ROI khóa, không kết luận da/mắt/váy. CLEAR c1 DRO Lv3: full ΔE 1,616, shadow clip 0,251%, shadow ROI ΔE 1,155, gradient ratio 0,895 — tốt hơn CLEAR 22B DRO Lv4 (ΔE 1,690, clip 2,157%, shadow ΔE 1,661). FL c1 DRO Auto: full ΔE 1,404, shadow ΔE 0,694, gradient 0,931 — tốt hơn FL 22B DRO Lv5 (1,606; 1,616; 0,909) trong simulator; không suy ra nhiễu ISO thật từ 1200px.

## 5. Đề xuất chốt (tối đa 2, Level B)
### HOANG CLEAR EVERYDAY — clear_22e_c1 (CANDIDATE — LEVEL B)
Light, Contrast 0, Saturation +2, Sharpness −2, AWB B2.5/M1.5, DRO Lv3. Tuning 52,60 (22B 52,56), hold-out chẩn đoán 56,97 (22B 57,55); đổi lại loại bỏ SHADOW_CLIPPING và S06 clip giảm mạnh. Còn HIGHLIGHT_CLIPPING_EXCESS, sky/foliage yếu hơn 22B. **Đề xuất c1 làm ứng viên bảo thủ CLEAR**, không phải cấu hình máy thật.

### HOANG FL STORYTELLING — fl_22e_c1, BẢO LƯU (CANDIDATE — LEVEL B)
Light, Contrast 0, Saturation 0, Sharpness −2, AWB B2.5/M1.25, DRO Auto. Tuning 44,82 thấp hơn FL 22B 45,16 và thêm SKIN_HUE_DRIFT; hold-out chẩn đoán 61,96 cao hơn 59,23, S08/DRO Auto tốt hơn, foliage/eyes tốt hơn nhưng skin/sky/atmosphere tuning yếu hơn. **Chỉ đề xuất c1 có bảo lưu** nếu ưu tiên bảo thủ DRO/clipping; nếu ưu tiên điểm tuning/skin hue thuần túy, FL 22B vẫn thắng. Không dùng hold-out để tuning lại.

## 6. Giới hạn
- Circularity Level B: candidate render và đo trong cùng mô hình WB/style/DRO tự dựng; kết quả chứng minh nhất quán simulator, không chứng minh BIONZ X, AWB động, AF, RAW, recovery hay ổn định dịch vụ.
- 1200px, ROI hộp chữ nhật Phase 22C, một số ROI thiếu; không đánh giá nét/nhiễu/chi tiết 24MP.
- REAL CAMERA FW 2.03 vẫn **NO-GO / UNVERIFIED**.
