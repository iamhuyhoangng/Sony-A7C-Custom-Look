# HOANG A7C — RC2 Regression Prep (29/12/2026)

Gói regression độc lập chuẩn bị cho candidate **RC2 tương lai**, suy ra từ đúng
**17 probe FAIL** của `qa_part2` trong RC1 QA. Gói này **không** chạy lại RC1
acceptance, **không** sửa source Anti, **không** tuyên bố PASS cho RC1 hay RC2,
không dùng Adobe/laptop.

**Khóa giữ nguyên:** REAL CAMERA **NO-GO**, `isp_sync_gate=0`, body **0/18**,
COLOR FREEZE **ACTIVE**, FIRMWARE **FROZEN**, GATE-02 **NO-GO** (gói không tạo
`OWNER_SIGN_OFF`). PASS của gói này (nếu RC2 đạt) không mở GATE-02/body.

## Nguồn và cách xác minh 17 FAIL

- `HOANG_A7C_RC1_QA/qa_staging/qa_part2_results.json`
  (SHA-256 `e844d550…f48956`): **85 check = 68 PASS / 17 FAIL**, đếm trực tiếp
  từ `pass=false`. Bản sao trong `acceptance/qa_staging/` giống hệt byte.
- Đối chiếu `qa_part2_log.txt` (`TOTAL 85 PASS 68 FAIL 17`),
  `REPORT_part2.md` và `acceptance/01_RC1_INDEPENDENT_ACCEPTANCE_VI.md`
  (mục 3: "Probe riêng 85 checks: 68 PASS/17 FAIL"; defects mục 6).
- 17 probe: **A0, A0b, A10, A11, A12, A13, A14, A15, A16, B7, C4, C7, C11,
  C19, D2, D7, D8**.

### Mơ hồ đã ghi nhận (không tự suy)

- RC1 QA còn FAIL ngoài `qa_part2`: harness 35 case FAIL `HELLO-01` +
  `STATE-RECOVERY`, ERROR `STATE-RECOVERY-CORRUPT`; benchmark/visual defects
  (acceptance mục 4–6). **Gói này không bao phủ các mục đó** — xanh gói này
  không đồng nghĩa đạt acceptance.
- A16 là hệ quả dây chuyền của A15 crash ("not run"), không phải defect độc
  lập đã chứng minh; runner ghi BLOCKED khi phụ thuộc chưa chạy được.
- A0b: JSON ghi `staging files=39`, report ghi 38 staging files (khác cách
  đếm thư mục/file); kết luận vắng manifest không đổi.
- Ba tiêu chí được nới có chủ đích so với probe gốc, ghi rõ trong ma trận
  (`criterion_change_from_probe`): A13 (reject hoặc giữ nguyên path),
  C11 (rollback sạch hoặc commit nhất quán), A0b (thêm parse được).
  Ngoài ra giữ nguyên tiêu chí probe.

## Cấu trúc gói

| Đường dẫn | Nội dung |
|---|---|
| `cases/case_matrix.json` / `.csv` | Ma trận 17 case: probe gốc, module/function, severity, expected, RC1 actual, repro, tiêu chí PASS |
| `harness/rc2_regression_runner.py` | Runner + CandidateAdapter thật + validate fail-closed + self-test |
| `harness/adapter_skeleton.py` | Khung adapter khi API RC2 đổi |
| `harness/result_schema.json` | Schema kết quả (bản thực thi là `validate_result()`) |
| `fixtures_synthetic/` | Fixture synthetic **chỉ cho self-test**, tách riêng, không phải candidate |
| `MANIFEST.sha256` | Hash mọi file trong gói, trừ chính nó (và trừ zip ở ngoài gói) |

Severity theo acceptance report: A0/A0b/A15 **Blocker**, A16 **Major**,
A10–A14/C4/C11/C19 **Med**, B7/C7/D2/D7/D8 **Low**.

## Cách chạy trên RC2 tương lai

```bash
# 1) Self-test của chính harness (synthetic, không phải candidate):
python3 harness/rc2_regression_runner.py --self-test

# 2) Chạy candidate RC2 thật (root chứa s8_integration/ + 04_LCD_SIMULATOR/):
python3 harness/rc2_regression_runner.py \
  --candidate /duong/dan/RC2 --checkpoint <commit-cua-RC2> \
  --out rc2_regression_result.json

# 3) Validate lại một file kết quả (fail-closed):
python3 harness/rc2_regression_runner.py --validate rc2_regression_result.json
```

Exit code: `0` = PASS đủ 17/17 executed; `1` = FAIL/ERROR/BLOCKED;
`2` = usage/schema/blocked-trước-khi-chạy.

Điều kiện candidate: root xác định duy nhất (hoặc một thư mục con duy nhất)
chứa `s8_integration/` + `04_LCD_SIMULATOR/`; `--checkpoint` bắt buộc.
Runner ghi provenance gồm root, checkpoint, tree SHA-256 của
`s8_integration/` + `04_LCD_SIMULATOR/`, platform, Python.

## Fail-closed / truthiness

- `executed`/`owner_sign_off`/mọi cờ phải là **bool thật**; `"false"`, `"true"`,
  `1`, `0`, `null` bị reject hoặc chấm FAIL — không truthiness lỏng.
- PASS tổng chỉ khi đủ **17 case, mọi case `executed=true`, mọi status PASS**.
  BLOCKED (thiếu module/nền tảng/phụ thuộc) không bao giờ thành PASS.
- Validate kiểm tra: đúng thứ tự/đủ 17 `case_id` (thiếu/trùng/thừa đều reject),
  counts khớp thật, verdict khớp counts, **status khớp observation**
  (re-evaluate — ghi tay PASS bị bắt), locks nguyên, JSON chứa `NaN`/`Infinity`
  bị reject, observation chứa số không hữu hạn bị reject.
- Candidate mode **từ chối**: path chứa `reference_mock`/`mock`/`synthetic`/
  `fixture`, path RC1 QA cũ (không rerun RC1), checkpoint rỗng/`unknown`,
  root nằm trong chính gói này. `reference_mock` không bao giờ là candidate.
- Candidate mode **không inject stub** thay deps thiếu (khác probe RC1 từng
  phải stub `app.core`): import fail → case BLOCKED, verdict tổng không PASS.
  Dữ liệu đầu vào staging/session là fixture synthetic trong tmp (như probe
  gốc); code dưới test là của candidate.
- B7 chỉ verify trên POSIX/fcntl; Windows `msvcrt` ghi BLOCKED_UNVERIFIED,
  không suy PASS từ Linux.
- Self-test dùng `fixtures_synthetic/` (adapter tốt + adapter mô phỏng
  observation RC1 đã ghi, không chạy lại RC1), verdict gắn nhãn
  `SELFTEST_*_NOT_CANDIDATE`, kèm negative tests truthiness/schema.

## Giới hạn

- Chưa có candidate RC2 nên gói **chưa chạy trên candidate thật nào**;
  bằng chứng hiện tại chỉ là self-test synthetic của harness.
- Không bao phủ: state_recovery (HELLO-01/STATE-RECOVERY), benchmark,
  visual/UX, Windows locking, body thật 0/18, GATE-02 sign-off.
- Adapter bám API RC1 (`applied_inventory`, `portable_lock`,
  `intake_gate02_runner`, `session_storage`, `input_dispatch`); RC2 đổi API
  thì sửa adapter theo `adapter_skeleton.py`, giữ nguyên tiêu chí ma trận.
