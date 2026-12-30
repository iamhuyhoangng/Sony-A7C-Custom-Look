# 06 — Hướng dẫn Testing & QA (HOANG A7C, kiểm kê VM 29/12/2026)

> **Khóa bắt buộc:** COLOR FREEZE ACTIVE · FIRMWARE FROZEN · REAL CAMERA **NO-GO** ·
> `isp_sync_gate=0` · BODY VERIFIED **0/18** · GATE-02 **NO-GO** · Yichen hibernated.
> Mọi PASS trong tài liệu này là PASS offline/synthetic/simulator trừ khi ghi rõ khác.
> Không PASS nào ở đây mở khóa máy thật, GATE-02 hay nâng BODY VERIFIED.
> Kiểm kê chỉ trên VM workspace; không đụng PC/Adobe/catalog/ảnh khách. Không xóa gì.

## 0. Nguyên tắc verdict (fail-closed)

- **PASS** chỉ khi: đúng candidate/checkpoint đã pin hash, đủ số case *executed* thật
  (bool `True`, không truthiness), mọi tiêu chí định trước đạt, manifest khớp trước/sau.
- **FAIL**: đủ dữ liệu hợp lệ, đã chạy thật, không đạt tiêu chí. FAIL thật không được
  che thành BLOCKED và ngược lại.
- **BLOCKED / NOT_RUN / UNVERIFIED**: thiếu candidate, thiếu nền tảng (vd Windows
  locking chạy trên Linux), thiếu frozen asset, schema sai, `python -O`, executed
  không phải bool thật. BLOCKED không bao giờ cộng thành PASS.
- **Self-test/mock PASS ≠ candidate PASS.** Reference mock, synthetic adapter,
  adversarial/mutant chỉ chứng minh harness tự nhất quán.
- Số đo màu: thiếu ROI/thành phần bắt buộc → INCONCLUSIVE hoặc
  RELATIVE_TO_BASELINE_ONLY; không renormalize trọng số để tạo điểm chính thức;
  ROI giả/sai nguồn/sai scene → INVALID (xem Color QA Toolkit).
- Mọi kết quả phải kèm provenance: candidate id + SHA-256 gói + checkpoint khai báo,
  số executed/total, platform/Python, manifest verify trước/sau.

## 1. Bản đồ tài sản QA mới nhất (phân loại)

Đường dẫn dưới đây tương đối so với `~/workspace/` trên VM (không stage đường dẫn cá nhân).

| Nhóm | Nguồn VM (mới nhất) | Trạng thái / kết quả đã ghi | Stage? |
|---|---|---|---|
| Independent harness v2 (35 case) | `HOANG_A7C_QA_FIX_DEC29/harness_v2/` (bản sửa truthiness P0; tiền thân `HOANG_A7C_QA_CONTINUE_DEC29/`, v1 `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/harness/`) | Self-test: mock 35/35, CLI 12/12, adversarial 41/41, mutant 35/35, schema negative 96/96; candidate acceptance từng BLOCKED/NOT_RUN 0/35 khi chưa có candidate | ✅ `staging_qa/06_QA_TOOLS/harness_v2/` + fixture ở `07_TEST_FIXTURES/harness_v2_fixtures/` |
| Contract / adapter | `harness_v2/CONTRACT.md`, `adapter.py` (ProductAdapter/CliAdapter/ValidatingAdapter), `envelope.py`, `checks.py` | Contract oracle `expected_results.json`; adapter kiểm field/capability/digest/side-effect | ✅ trong harness_v2 |
| Adapter candidate mới nhất | `HOANG_A7C_RC21_QA_DEC29/partA/qa_harness/rc21_adapter.py` + `run_candidate_qa.py` (tiền thân RC2/RC1 adapter) | RC2.1: executed 35/35 PASS 35 (offline) | ✅ `06_QA_TOOLS/rc21_adapter/` |
| RC1 color adapter skeleton | `HOANG_A7C_QA_FIX_DEC29/rc1_color/` | 10/10 test; intake gate bool chặt | ✅ `06_QA_TOOLS/rc1_color_adapter_skeleton/` |
| Regression 17 | `HOANG_A7C_RC2_REGRESSION_PREP_DEC29/` (từ 17 probe FAIL của RC1 `qa_part2`: A0, A0b, A10–A16, B7, C4, C7, C11, C19, D2, D7, D8) | RC2: 16 PASS/1 FAIL (A16); RC2.1: 17/17 PASS theo matrix | ✅ `06_QA_TOOLS/rc2_regression_17/` + synthetic ở `07_TEST_FIXTURES/rc2_synthetic/` |
| Negative tests | `harness_v2/test_runner_schema.py` (96), adversarial 41, mutant 35, sign-off negative 5/5 cô lập (RC2.1), ICC impostor tests (9) | Đều fail-closed; xem §3 | ✅ (schema/adversarial/mutant/ICC); sign-off probe chỉ kiểm kê |
| Fault injection / fuzz / soak (lịch sử, trong candidate) | `…/candidate/s8_integration/staging_integrated/fault_injection.py`, `lcd_fuzz.py`, `recovery_drill.py`, `tests/test_event_soak_2000.py`, S2 fault-injection results trong các cây `a7c-s*` | Thuộc source candidate/Anti + bằng chứng lịch sử; không phải công cụ QA độc lập của Muse | ❌ Không stage (bảo toàn Anti; chỉ kiểm kê) |
| Historical probes | `tests/old_g1/qa_probes_new_g1.py`, `qa_probes_v2_adapted.py` (36/74 probe), RC1 `qa_staging/qa_part2.py` (85 check: 68 PASS/17 FAIL), RC2 `independent_probes_b.py` (25: 22/3), RC2.1 `independent_probes_a.py` (36: 33/3) | Probe RC1/RC2/RC2.1 là bằng chứng vòng đó; không chạy lại để tuyên bố vòng mới | ❌ Không stage (chứa đường dẫn/API candidate cụ thể; giữ tại VM làm evidence) |
| TIFF16 Patch04 Stable | `HOANG_A7C_QA_FIX_DEC29/tiff16_patch04/` + ZIP `HOANG_A7C_TIFF16_PATCH04_STABLE.zip` | 55 test OK (1 skip RAM env-gated); sửa phân loại ICC sRGB wtpt D50/D65, tolerance không nới; rollback Patch03 nguyên byte | ✅ `06_QA_TOOLS/tiff16_patch04_stable/` (trừ evidence ICC Adobe + report chứa tên máy) |
| Color QA Toolkit (Phase 22E) | `PHASE22E_MUSE_RESEARCH/qa_toolkit_package/` (= `qa_workspace/` + đóng gói) | 15/15 synthetic, Sharma34 max err ≈4.9e-5, 14/14 mutant ΔE00 bị diệt | ✅ `06_QA_TOOLS/color_qa_toolkit/` |
| Verified ROI (metadata only) | `phase22e-acceptance/qa/verified_roi/` (manifest LOCKED, 8 scene, recalc 1008 dòng) | Diagnostic trên render có sẵn, **không phải điểm số**; retraction ở doc 07 | ⚠️ Chỉ metadata tổng hợp `06_QA_TOOLS/verified_roi_metadata/METADATA_ONLY.json`; **không** stage tọa độ ROI/crop/overlay/ảnh mặt/RAW |
| Color ROI auditor | `sandbox_post_dec28_prep/tools/color_roi_auditor.py` + test | 9/9 synthetic; đo ROI neutral/skin, ΔE76/ΔE00, chỉ-đọc ảnh nguồn | ✅ `06_QA_TOOLS/color_roi_auditor/` |
| Synthetic color audit | `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/color/synthetic_color_audit.py` | Công cụ phân tích synthetic; output CSV/JSON lớn không stage | ✅ chỉ `.py` ở `06_QA_TOOLS/synthetic_color_audit/` |
| Analysis/evidence khác | `HOANG_A7C_RC*_QA_DEC29/{qa_harness,regression_features,partA,partB,final}/`, readiness Patch01–03, LR parity, Adobe acceptance | Bằng chứng theo vòng; có log/đường dẫn/ảnh evidence | ❌ Kiểm kê, không stage |

## 2. Cách chạy (bản staged, đã kiểm chứng ghép trên VM 29/12)

Môi trường đã kiểm: Python 3.12.3, numpy 1.26.4, Pillow 10.2.0 (VM).
Harness v2 / regression 17 / Color QA Toolkit: **stdlib only, Python ≥3.10**, không pip/mạng/GUI.
TIFF16 + color ROI auditor + rc21 adapter: cần `numpy` (TIFF16/ROI thêm `Pillow` cho một số đường).

```bash
# Ghép fixture vào tools (bản copy làm việc, không sửa bản staged gốc)
cp -r staging_qa/06_QA_TOOLS /tmp/qa_tools
mkdir -p /tmp/qa_tools/harness_v2/fixtures
cp staging_qa/07_TEST_FIXTURES/harness_v2_fixtures/* /tmp/qa_tools/harness_v2/fixtures/
mkdir -p /tmp/qa_tools/rc2_regression_17/fixtures_synthetic
cp staging_qa/07_TEST_FIXTURES/rc2_synthetic/* /tmp/qa_tools/rc2_regression_17/fixtures_synthetic/
cd /tmp/qa_tools

# 1) Harness v2 self-test (mock/CLI/adversarial/mutant) — KHÔNG phải candidate PASS
python3 -m harness_v2.selftest            # kỳ vọng PASS harness-validation; candidate BLOCKED/NOT_RUN nếu không cấp adapter
python3 -O -m harness_v2.selftest         # kỳ vọng BLOCKED, exit 3, không ghi results.json
PYTHONPATH=/tmp/qa_tools/rc1_color_adapter_skeleton \
  python3 -m harness_v2.test_runner_schema  # kỳ vọng 96/96 (cần skeleton trên PYTHONPATH)

# 2) Regression 17 self-test (synthetic) và candidate thật
python3 rc2_regression_17/harness/rc2_regression_runner.py --self-test
python3 rc2_regression_17/harness/rc2_regression_runner.py \
  --candidate <root-candidate> --checkpoint <commit> --out rc2_regression_result.json
python3 rc2_regression_17/harness/rc2_regression_runner.py --validate rc2_regression_result.json
# exit 0 chỉ khi 17/17 executed+PASS; 1=FAIL/ERROR/BLOCKED; 2=usage/schema/blocked-trước-khi-chạy

# 3) Color QA Toolkit / RC1 skeleton / TIFF16 Patch04 / ROI auditor
(cd color_qa_toolkit && python3 -m unittest)                 # 15 tests
(cd rc1_color_adapter_skeleton && python3 -m unittest)       # 10 tests
(cd tiff16_patch04_stable && python3 -m unittest discover -s tests)  # 55 tests, 1 skip
(cd color_roi_auditor && PYTHONPATH=tools python3 -m unittest discover -s tests)  # 9 tests
```

Kết quả kiểm chứng bản staged (ghép ở `/tmp`, 29/12): harness self-test PASS
(candidate BLOCKED/NOT_RUN 0/35 đúng thiết kế), `-O` BLOCKED exit 3, schema 96/96,
regression-17 SELFTEST PASS, toolkit 15/15, skeleton 10/10, TIFF16 55 OK (1 skip),
ROI auditor 9/9. Đây là kiểm chứng *công cụ*, không phải nghiệm thu candidate mới.

Lưu ý ghép manifest: `rc2_regression_17/MANIFEST.sha256` là manifest gốc của gói
regression (gồm `fixtures_synthetic/…`) nên chỉ khớp sau khi ghép fixture như trên.
Manifest của chính staging nằm ở `06_QA_TOOLS/MANIFEST.sha256` và
`07_TEST_FIXTURES/MANIFEST.sha256` (không tự hash chính nó).

## 3. Điều kiện PASS/FAIL/BLOCKED theo cổng

| Cổng | PASS khi | FAIL khi | BLOCKED/UNVERIFIED khi |
|---|---|---|---|
| Harness 35 | executed 35/35, PASS 35, gate candidate, hash candidate pin | executed đủ nhưng có FAIL/ERROR thật (vd RC1: 32 PASS/2 FAIL/1 ERROR → gate FAIL) | chưa cấp adapter (0/35), schema/truthiness sai, `-O`, duplicate/missing/extra case |
| Regression 17 | 17/17 executed+PASS theo matrix, validator re-evaluate khớp observation | bất kỳ case FAIL thật (vd RC2 A16) | thiếu module/nền tảng (B7 Windows trên Linux = BLOCKED_UNVERIFIED), A16 phụ thuộc A15 chưa chạy |
| Adversarial/mutant | mọi scenario gian lận bị phát hiện (41/41), mọi mutant bị diệt (35/35) | có scenario/mutant sống sót | — (self-test harness) |
| Schema negative | 96/96: `"false"/"true"/0/1/null/[]/{}`… đều bị chặn | bất kỳ truthiness nào lọt | thiếu skeleton trên PYTHONPATH khi chạy rời |
| TIFF16 Patch04 | 55 test OK; ICC sRGB D50/D65 nhận đúng, impostor (primaries/TRC/wtpt D55/desc) bị chặn; số pixel không đổi so Patch03 | phân loại ICC sai hoặc số pixel lệch | RAM-peak test skip theo env (1 skip đã khai); trích ICC trực tiếp từ TIFF Gate B trên PC vẫn chưa làm (hash đã khớp byte-identical qua profile VM) |
| Color QA Toolkit | 15/15 synthetic + Sharma34 trong dung sai — chỉ là harness PASS | mutant sống sót / ΔE lệch oracle | thiếu ROI/target/coverage<1 → INCONCLUSIVE/RELATIVE, không PASS tuyệt đối |
| Verified ROI recalc | Không có PASS: diagnostic only, không trọng số, không tổng điểm | — | Muốn kết luận màu cần holdout tươi chưa chạm + rescore khóa + xử lý overlap/NA định trước |
| Candidate own tests | Chạy trên gói nguyên trạng (packaged tree), không synthetic thay thế | vd clean-zip thiếu frozen: 47 pass/4 fail/1 skip (RC2) — ghi đúng, không che | preflight thiếu frozen → BLOCKED exit 2 không traceback là hành vi đúng đã khai |
| GATE-02 / body | Chỉ William ký owner sign-off + kiểm chứng body thật | — | Hiện **NO-GO, 0/18**; QA offline không thay thế |

## 4. Version / dependency / manifest

- Harness v2: bản QA_FIX 29/12 (envelope/runner đã sửa P0); v1 và QA_CONTINUE là
  lịch sử, không dùng để kết luận mới. Fixture `.cube` deterministic, manifest SHA-256
  trong `07_TEST_FIXTURES/harness_v2_fixtures/manifest.json` (14 file: identity 17³,
  malformed/NaN/±Inf/out-of-range/truncated/grid không hỗ trợ/empty).
- Regression 17: matrix JSON+CSV là tiêu chí khóa; đổi API candidate thì sửa adapter
  theo `adapter_skeleton.py`, giữ nguyên tiêu chí; 3 tiêu chí nới có chủ đích
  (A13/C11/A0b) đã ghi trong matrix.
- TIFF16: Patch04 `tools/tiff16_compare.py` SHA-256
  `9e3e4320bb92c76792953c72203f14932ecad4b51456d7565f8ef8ae43c8cab3`;
  rollback Patch03 `9d39bd607471ffeba413e00af1f48c760e605008ba01e40782eed9211430a299`.
  Baseline thay thế vẫn chờ duyệt; số pixel Gate B không đổi dù dùng bản nào.
- Color QA Toolkit: trọng số scorer khóa 35/20/15/10/10/5/5; Sharma34 là dữ liệu
  oracle công khai có ghi nguồn trong `DEPENDENCIES_AND_LICENSE.md` (không license
  công cộng cho toolkit; dùng nội bộ dự án).
- Mọi gói gốc đều có `MANIFEST.sha256` riêng (trừ chính nó); khi nhận candidate mới:
  verify CRC + manifest trước và sau chạy, pin SHA-256 ZIP, đối chiếu checkpoint
  khai báo ↔ bytes (thiếu `.git` trong gói = UNVERIFIED, không suy).

## 5. Staging đã tạo (số liệu chính xác)

| Thư mục | File | Byte | Manifest |
|---|---:|---:|---|
| `staging_qa/06_QA_TOOLS/` | 48 | 567.006 | 45 entries, SHA-256 `18c7af5c4eda37caf83b31cb5686bb8bc05e258289079e849cad1281ad31215f` |
| `staging_qa/07_TEST_FIXTURES/` | 19 | 1.143.061 | 18 entries, SHA-256 `3b3984935794d2e72f49ba6adc47dec12caf309f00b46056383de4a5a2744a6a` |

(06 gồm 46 file copy/generate + README staging + MANIFEST; 07 gồm 17 fixture + README + MANIFEST.
Hash từng file nằm trong hai MANIFEST trên.)

**Loại trừ khỏi staging (có chủ đích):** `harness_v2/results.json` và mọi log/output
evidence; ICC Adobe `adobe_srgb_2b3aa164.icc` + verify script/output (quyền bên thứ ba
chưa rõ + tên máy); `PATCH04_REPORT_VI.md` (chứa tên máy cá nhân — nội dung tóm tắt ở
doc này/doc 07, bản gốc giữ tại VM); overlay/crop/ROI tọa độ/ảnh mặt/RAW/GPS/EXIF;
source candidate/Anti (fault injection, old_g1 probes, simulator); probe vòng cũ gắn
API/đường dẫn candidate; notebook output, base64 blob, secret, hidden file.
Quét staged: không đường dẫn tuyệt đối cá nhân (dạng Unix/Windows tuyệt đối), không tên
máy, không secret/private-key/data-URI/base64 dài, không EXIF, không file ẩn, không
ảnh/RAW/ICC/notebook/log. Chữ "GPS" chỉ xuất hiện trong câu phủ định của README/metadata.
`base64`/`token` trong code là cơ chế payload synthetic của harness, không phải dữ liệu nhúng.

## 6. Dữ liệu thử dư — ứng viên dọn dẹp (chỉ kiểm kê, KHÔNG xóa)

Bảo toàn tuyệt đối: source/checkpoint/backup/rollback/frozen/golden S8/dữ liệu Anti/
ảnh khách/cá nhân. Các mục dưới là bản copy/evidence trùng do Muse tạo, chỉ xét xóa
sau khi nghiệm thu đóng và William duyệt riêng từng mục:

| Ứng viên (tương đối `~/workspace/`) | File | Byte | Ghi chú |
|---|---:|---:|---|
| `HOANG_A7C_RC21_QA_DEC29/candidate/` (trùng `candidate_b/`) | 115 | 5.745.726 | Một trong hai bản trùng byte; giữ 1 bản evidence |
| `HOANG_A7C_RC2_QA_DEC29/candidate/` (gần trùng `candidate_b/`) | 122 | 6.010.882 | `candidate_b` 131 file/6.414.635 B gồm pycache |
| `HOANG_A7C_RC1_QA/acceptance/` (trùng `qa_*` cùng cấp) | 24 | 808.146 | Copy evidence RC1 |
| `HOANG_A7C_QA_CONTINUE_DEC29/` + `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/` | 41 + 68 | 1.509.929 + 2.948.697 | Tiền thân harness; giữ tới khi handover được duyệt |
| `dec29_work/` | 7 | 82.771 | Copy Patch03 |
| `__pycache__` trong các cây A7C/HOANG/phase22 | 4.517 | 81.384.196 | Cache tái tạo được; ứng viên an toàn nhất |
| ZIP gói QA ở gốc workspace (15 file `HOANG_A7C*.zip`) | 15 | ~2,4 MB | Bản đóng gói của thư mục cùng tên; giữ bản checkpoint |
| `.a7c_s8b_soak/` | 3.407 | 140.297.242 | Soak evidence lịch sử S8 — cần duyệt riêng, không tự coi là rác |
| Cây lịch sử lớn: `sandbox_gate02_unblock/`, `phase22e-native-matching/`, `a7c-s7/s9/s9_1/s10/s10_1/` | — | ~2,9 GB tổng | Chứa evidence/checkpoint lẫn dữ liệu thử; **không** xóa hàng loạt, chỉ audit từng cây khi William yêu cầu |

PC-known (không kiểm chứng live trong vòng này): TIFF Adobe ~2,31 GiB đã ở Recycle Bin
chờ William tự dọn; không empty Recycle Bin thay anh.
