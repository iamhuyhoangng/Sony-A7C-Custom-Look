# PHASE 22E.4 — KIỂM TOÁN ĐỘC LẬP CUỐI CÙNG `antigravity_field_kit_v2/`

**Phán quyết: CONDITIONAL — CHƯA PASS 0 BLOCKER.**  
Field kit tài liệu/QuickCard V2 **sẵn sàng đi chụp 24–28/12**. Pipeline Level C chạy nối chuỗi thật C1/C2 và 6/6 nhóm fail-closed đều đúng, nhưng còn **2 BLOCKER nhãn/ROI** phải vá hoặc khóa quy trình trước khi chấm chính thức ngày 29/12 và trước khi Neon tuyên bố `PASS — 0 BLOCKER` với Astra.

**Rào chắn:** `CANDIDATE — LEVEL B OFFLINE SIMULATION` cho recipe; `REAL CAMERA DEPLOYMENT: NO-GO`; `isp_sync_gate = 0`; AWB động/Memory Recall/Tamron G2 vẫn `UNVERIFIED (REAL CAMERA REQUIRED)`. E2E trong báo cáo này là ảnh tổng hợp tempfile, **không phải bằng chứng máy thật**.

## 1. Phạm vi và phương pháp

- Tải tuần tự từng tệp một **8/8** từ `phase22e/antigravity_field_kit_v2/` về VM; ghi byte + SHA-256.
- Không GUI/PC-control, không mở/đóng app, không Git write, không cài gói, không sửa Antigravity hay Phase 20–22E.3.
- Đối chiếu audit 22E.3 phần 1, `LEVEL_C_CONTRACT_V2.md`, scorer/harness Muse đã khóa và kết quả chốt 22E.3 phần 2.
- E2E độc lập bằng CLI thật, không dựa self-test Antigravity, không adapter:
  `run_level_c_dec29_v2.py → color_qa_harness_v2_1.py validate → run → phase22e_portrait_scorer_v1_1.py`.

## 2. Tám tệp đầu vào

| Tệp | Byte | SHA-256 |
|---|---:|---|
| `ZIP_HASH_VERIFICATION_REDACTED.txt` | 479 | `d28f7696ce8ec94bf3058f6d5bbc62bb5aba6fc50e3887d8a81e757a568ef655` |
| `A7C_FIELD_TEST_KIT_DEC24_28_V2.md` | 5.805 | `03e4734993049b3e79b0b9e8eabd30f71b82ee261053f798dfd567df3147c9a6` |
| `NW_VIETNAM_AWB_SCENARIO_MATRIX_V2.md` | 5.897 | `0e59123691350539e00ad3311ebbaad2b98f943296f086a96b752ce1411c5b28` |
| `TUNING_DRO_SAT_TRADEOFF_MAP_V2.md` | 5.011 | `14be96c1f18caebde018bd295bee346f50f5baeb0e9f9d466b22a69162e311de` |
| `A7C_MOBILE_QUICKCARD_V2.html` | 11.172 | `bc3654daa5fef1012e1a24c3488a4f6c3c223fcb2fbfd0035fd64095117f1f0c` |
| `phase22e_level_c_intake_v2.py` | 23.019 | `50e7431b911f1b6ced27e4c908d81a2b36507ff9459341432daee6882028c226` |
| `phase22e_level_c_analyzer_v2.py` | 15.377 | `cd4d21882b693765901ac5b82410526774ce6e5ba54483b340ac82d1fc6d8878` |
| `run_level_c_dec29_v2.py` | 19.862 | `b7fb2563cfeab70ac91e20f26b445e8eeafba64aed68cbccbe1b39ca7c9e5153` |

## 3. Tài liệu/HTML và hygiene

### DOC-1 — CLOSED

Cả field kit, NW matrix và QuickCard đều cập nhật:

- **CLEAR `clear_22e_c1`:** Light `0/+2/-2`, AWB `B2.5/M1.5`, DRO Lv3; rescue DRO Lv2, đánh đổi S06 shadow clip `0.920% → 1.625%`, không chữa highlight.
- **FL `fl_aux_m15`:** Light `0/+1/-2`, AWB `B2.5/M1.5`, DRO Auto; gỡ bảo lưu chính Level B nhưng giữ S05 worst, trời yếu hơn 22B, `HIGHLIGHT_CLIPPING_EXCESS`, S08 shadow `0.422%`, và ghi rõ không ngang hàng CLEAR.

NW matrix gọi `CLEAR c1` thay vì lặp ID `clear_22e_c1` ở phần đầu, nhưng thông số và rescue khớp; không phải lỗi nội dung.

### DOC-2 — CLOSED

QuickCard V2 UTF-8 sạch, 0 mojibake/replacement character, 0 URL/CDN/font/script/img ngoài, 0 `<canvas>`/simulator màu. Có đủ `CANDIDATE — LEVEL B`, `REAL CAMERA DEPLOYMENT: NO-GO`, `isp_sync_gate = 0`, `UNVERIFIED (REAL CAMERA REQUIRED)`, và nhắc bấm **Bỏ tick** đầu buổi.

### DOC-3 — CLOSED

`Priority Set in AWB`, `Shutter AWB Lock`, AWB Lock custom key và DRO Lv2 rescue được tách thành biến kiểm chứng riêng ngoài recipe, đổi từng biến/ghi log. Hành vi AWB/MR/Tamron giữ nhãn unverified.

### DOC-4 — CLOSED

Tradeoff map bỏ “tối ưu tuyệt đối”, nêu tiêu chí bảo thủ clipping/shadow; giải thích `11,276` dòng dữ liệu = `11,210` sweep + `48` confirm + `18` sharpness, cộng header thành `11,277`; bổ sung `fl_aux_m15` và DRO Lv2.

### DOC-5 — OPEN / NOT IN V2 (MINOR)

V2 không kèm bản sửa `LENS_COLOR_CAST_LAB_REVIEW.md`, nên citation homepage/T-stop DSLR cũ của bản V1 chưa được kiểm toán đóng. Đây không chặn field kit V2 vì tài liệu đó không nằm trong bộ 8 tệp, nhưng không được gửi bản lens review cũ cho Astra như bằng chứng lab nếu chưa sửa/retire rõ ràng.

### DOC-6 + hygiene 8/8 — CLOSED

Regex trực tiếp 8/8: **0** `C:\Users\`, 0 đường dẫn máy cá nhân/PII, 0 nội dung LUT/ARW mật. Các chữ `.ARW`/LUT chỉ xuất hiện trong giao thức/cảnh báo, không phải dữ liệu đóng băng. ZIP redacted khớp `32,494,312` byte và SHA-256 `3d512deed34bec2b2438f04329d88c6f06f34175618efcdbd87539ff7a89c8c3`.

## 4. Kiểm toán tĩnh 3 script

PASS:

- Chỉ stdlib + Pillow/NumPy; intake/analyzer/runner không ghi vào source, không sidecar cạnh ảnh nguồn.
- Mapping 12 cột bắt buộc; blank `awb_sequence_id/lens_pair_id/noise_pair_id` tắt phép đo tương ứng; không auto-pair theo folder/sorted filename.
- Không hardcoded `C:\Users\...`; output dùng relative path.
- Analyzer v2 bỏ thumbnail: AWB/lens/noise dùng stored full-res, `resize=false` là trung thực về kích thước; noise crop 1:1.
- Dashboard có NO-GO, C1/C2 badge, source hash status.

Tồn đọng:

1. **BLOCKER B5/ROI — placeholder ROI mặc định.** Nếu không truyền `--rois-json`, intake tự gán 7 ROI cùng `[0.1,0.1,0.9,0.9]`, `sky=null`, chỉ ghi `roi_status=PLACEHOLDER_STORED_FRAME_ROIS` trong manifest. Dashboard không cảnh báo placeholder; harness validate vẫn PASS và scorer có thể xuất điểm chính thức từ ROI giả. Đây là nguy cơ chấm sai im lặng ngày 29/12.
2. **BLOCKER B2/B3 label propagation — C2 badge không đi hết downstream.** `RELATIVE_TO_BASELINE_ONLY` có trong manifest, inventory CSV, dashboard và harness metrics CSV, nhưng **không có** trong scorer CSV, scorer Markdown và harness `comparison_table.html`. Contract yêu cầu mọi report/table C2 mang nhãn này; nếu tách scorer/comparison ra gửi riêng, kết quả tương đối có thể bị đọc như khớp target.
3. **MINOR synthetic label:** dashboard chỉ ghi `SYNTHETIC SELF-TEST` khi chạy nội bộ `--self-test`; chạy CLI trên ảnh tổng hợp độc lập vẫn ghi `REAL LEVEL C`, manifest `run_kind=REAL_LEVEL_C`. Không có cờ CLI `--synthetic`. Đây là lỗi nhãn bằng chứng khi audit/demo, dù ngày 29/12 chạy ảnh thật thì đúng.
4. **MINOR noise crop location:** pair được khai báo explicit nhưng crop vẫn mặc định center; mapping không có tọa độ crop. Contract yêu cầu crop location explicit.
5. **MINOR analyzer colour assumption:** `_load_stored_fullres_rgb` dùng `convert('RGB')` và Lab giả định sRGB, không ICC-convert. `resize=false` đúng, nhưng nếu JPEG thật không phải sRGB thì AWB/lens diagnostic lệch; intake có ghi ICC/color_space nhưng analyzer không gate/cảnh báo.
6. **MINOR pair context validation:** lens/noise pair chỉ kiểm đúng 2 file; không kiểm cùng scene/framing/exposure/WB/dimensions. Explicit ID giảm rủi ro nhưng chưa tự chứng minh cặp hợp lệ.

## 5. E2E độc lập trên VM

Chi tiết đầy đủ trong `phase22e4_e2e_verification_log.txt` (9.611 byte, SHA-256 `305d66710576aff728b11c7693b05eb6778e8715293591c6b491e77839b32945`).

### C1 `C1_SAME_SHOT_RAW_TARGET`

- C01 orientation 6 + C02 orientation 1; CLEAR/FL; explicit AWB/lens/noise IDs; EXIF lens `Viltrox 85mm F2.0 FE | EVO/85`; không MakerNote; custom stored-frame ROIs.
- Runner exit 0: AWB/lens/noise `1/1/1`, `source_hashes_unchanged=true`.
- Harness validate/run và scorer v1.1 đều exit 0, không adapter; metrics 72 rows, summary 36.
- Source hash/list không đổi, 0 sidecar, 0 absolute path trong CSV/JSON/HTML/Markdown output.
- Variant động `clear_22e_c1`/`fl_aux_m15`; scorer CSV/report ghi `LEVEL C REAL CAMERA ILCE-7C FW2.03 JPEG`. Manifest/dashboard không lặp nguyên văn nhãn dài này nhưng có evidence C/reference mode/NO-GO.
- Lens ký tự đặc biệt được giữ nguyên trong inventory; thiếu MakerNote không crash, style/DRO/WB để trống.

### C2 `C2_RELATIVE_TO_BASELINE_ONLY`

- Blank AWB/lens/noise IDs: runner `0/0/0`, không auto-pair.
- Harness validate/run/scorer exit 0; source unchanged; 0 absolute path.
- Nhãn `RELATIVE_TO_BASELINE_ONLY`: manifest/inventory/dashboard/harness metrics **có**; scorer CSV/report và harness comparison HTML **không có** — đây là BLOCKER nhãn nêu trên.

### Fail-closed 6/6 nhóm

Tất cả exit 2:

- (a) Corrupt JPEG: báo đúng `bad_named.jpg`.
- (b) Thư mục trống: reject.
- (c) Mixed orientation 1 vs 6 cùng scene/look: reject `exif_orientation`.
- (d) `expected_orientation` lệch byte thật: reject expected/actual.
- (e) Mapping absolute path Windows `C:\...` và `/tmp/...`: đều reject.
- (f) `--out-dir` lồng trong và bằng `--input-dir`: đều reject.

### Placeholder ROI probe

Không truyền `--rois-json`: runner exit 0, manifest `PLACEHOLDER_STORED_FRAME_ROIS`, dashboard không cảnh báo, harness validate exit 0. Probe này chứng minh BLOCKER B5/ROI.

## 6. Bảng trạng thái lỗi

| Mã | Trạng thái | Kết luận |
|---|---|---|
| DOC-1 | CLOSED | Recipe/cảnh báo 22E.3 đúng, FL không ngang CLEAR |
| DOC-2 | CLOSED | QuickCard sạch/offline/đủ nhãn/Bỏ tick |
| DOC-3 | CLOSED | Biến thực địa tách riêng, đổi từng biến/ghi log |
| DOC-4 | CLOSED | Bảo thủ clipping/shadow, giải thích 11.276 vs 11.210, có aux/Lv2 |
| DOC-5 | OPEN (MINOR) | Lens review V1 không nằm trong V2, chưa sửa/retire |
| DOC-6 | CLOSED | ZIP redacted khớp, 0 path cá nhân |
| B1 | CLOSED | Manifest `phase22c-manifest-v2` nối thẳng harness v2.1 |
| B2 | OPEN (BLOCKER nhãn) | Mapping/C1/C2 đúng, nhưng C2 badge thiếu ở scorer/comparison |
| B3 | OPEN (BLOCKER nhãn) | Variant/evidence động đúng; C2 relative label chưa truyền hết |
| B4 | CLOSED có MINOR | Explicit IDs, blank tắt đo; crop center/pair context còn minor |
| B5 | OPEN (BLOCKER ROI) | Orientation/ICC gate đúng; placeholder ROI mặc định vẫn chấm được |
| MINOR | OPEN | Synthetic CLI label, noise crop center, analyzer sRGB assumption, pair context, DOC-5 |

## 7. Điều kiện để PASS 0 BLOCKER

Chỉ cần vá gộp nhỏ, không đổi recipe/scorer math:

1. Bắt buộc `--rois-json` cho chấm chính thức, hoặc harness/runner fail-closed khi `roi_status=PLACEHOLDER_STORED_FRAME_ROIS`; dashboard phải hiện cảnh báo đỏ nếu còn placeholder.
2. Truyền `reference_mode/comparability_badge` vào scorer CSV/Markdown và harness comparison HTML; C2 mọi output phải có `RELATIVE_TO_BASELINE_ONLY`.
3. Nên thêm `--synthetic`/`--run-kind` cho runner để dashboard/manifest không ghi `REAL LEVEL C` cho dữ liệu tổng hợp.
4. Ghi rõ lens review V1 đã retire hoặc sửa citation; noise crop tọa độ explicit và analyzer ICC gate là minor nên xử lý cùng lượt nếu tiện.

**Kết luận vận hành:** William mang field kit/QuickCard V2 đi chụp 24–28/12 được. Neon chưa nên tuyên bố `PASS — 0 BLOCKER (READY FOR ASTRA)` cho pipeline Level C cho tới khi đóng 2 BLOCKER ROI/C2-label; nếu bắt buộc dùng trước khi vá, phải luôn truyền custom ROIs thật và không tách scorer/comparison C2 khỏi manifest/dashboard có nhãn relative-only.
