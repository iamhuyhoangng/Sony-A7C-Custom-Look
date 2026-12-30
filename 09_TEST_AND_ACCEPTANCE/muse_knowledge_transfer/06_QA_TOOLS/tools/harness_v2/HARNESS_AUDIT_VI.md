# Audit harness QA — bản cứng hoá v2 (29/12)

Phạm vi: VM-only, trong `~/workspace/HOANG_A7C_QA_CONTINUE_DEC29/harness_v2/`.
Copy từ `~/workspace/HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/harness/` (35 case),
không sửa nguồn Anti/S8/LUT/XMP, không chạy candidate.

> **Hai verdict tách bạch tuyệt đối:**
> - `harness_selftest`: **PASS** (chỉ chứng minh harness đúng trên mock
>   tham chiếu + adapter đối kháng + mutant).
> - `candidate_acceptance`: **BLOCKED / NOT_RUN, executed 0/35** — không có
>   adapter RC1 nào được cấp cho task này. **Không tuyên bố candidate PASS**
>   ở bất kỳ đâu; kết quả mock không bao giờ được đổi nhãn thành candidate.

## 1. Phát hiện audit trên harness v1

| # | Lỗ hổng v1 | Bằng chứng |
|---|---|---|
| A1 | Oracle dựa vào `assert`: `cases.py` 69 assert statement (grep 70 dòng gồm 1 trong docstring), `adapter.py` 2 assert. Dưới `python -O`/`PYTHONOPTIMIZE` toàn bộ bị strip → PASS giả. | Chạy thật: v1 thường + mutant `accept_nonfinite`, case `LUT-NAN` → **FAIL**; v1 `python -O` cùng mutant → **PASS** (false PASS). |
| A2 | `CliAdapter(timeout_s=...)` nhận tham số nhưng không enforce: `readline()` block vô hạn (comment thừa nhận chờ outer timeout). Candidate treo = harness treo. | Đọc `adapter.py` v1 `_call`. |
| A3 | Không có cổng executed-count: `summarise()` chỉ đếm; chạy 0 case hay subset mà caller so `PASS == total` vẫn ra PASS. Không chống not-run/duplicate/missing. | `runner.py` v1. |
| A4 | Không chống stale result: results không có run-id/timestamp/hash nguồn; file kết quả cũ có thể bị trình bày như bằng chứng mới. | `selftest.py` v1. |
| A5 | `hello` chỉ kiểm truthiness: thiếu capability vẫn qua nếu list không rỗng; không kiểm contract_version đúng giá trị, method thiếu → lỗi không phân loại. | `_hello` v1. |
| A6 | Success-no-execute / fixed-fixture / metadata-ok-data-wrong chỉ bị bắt một phần: nhiều chỗ chỉ kiểm `r["ok"]` (switch/write/commit…), không re-read state, không kiểm digest tự nhất quán, `output_sha256` không đối chiếu pixels, import không đối chiếu hash của chính input ở tầng proxy. | `cases.py` v1. |
| A7 | Thiếu required field → `KeyError` ERROR chung chung, không phải FAIL có chẩn đoán; failure thiếu `error_code`/`message` không được kiểm hệ thống. | `cases.py`/`runner.py` v1. |
| A8 | Negative control chỉ 3 mutant, không theo nhóm chức năng, không báo killed/survived. | `selftest.py` v1 `MUTANTS`. |
| — | Điểm tốt giữ lại: contract/error-code/state-preservation oracle, fixtures pin hash, tách mock khỏi candidate trong selftest v1. | — |

## 2. Bản cứng hoá v2 (đối chiếu từng yêu cầu)

- **Bỏ assert, check tường minh:** module mới `checks.py` —
  `check()`/`require_ok()`/`require_fail()`/`require_fields()` raise
  `CheckFailure` vô điều kiện. 69 assert trong `cases.py` được chuyển cơ
  học bằng AST sang `check(...)` rồi siết thêm helper (hello đủ capability
  + đúng contract version; `_state` tính lại `state_digest`; `_import_ok`
  re-read state; failure phải giữ nguyên digest/look/hash/grid/generation/
  known_look_ids; render thêm input biến thiên chống fixed-fixture).
  Quét AST toàn bộ `harness_v2/*.py`: **0 assert statement**.
- **Runner từ chối PASS dưới `-O`:** `runner.guard_optimized()` kiểm
  `__debug__`, `sys.flags.optimize`, env `PYTHONOPTIMIZE`; vi phạm →
  `BlockedError`. `selftest` in `BLOCKED`, **exit 3**, không ghi/đè
  `results.json` (đã kiểm hash file trước/sau không đổi, cả `-O` lẫn
  `PYTHONOPTIMIZE=2`). Đây là phòng thủ lớp hai; lớp một là check() không
  bị strip.
- **ValidatingAdapter proxy** (runner bọc mọi adapter): thiếu method →
  FAIL ngay; hello thiếu capability/sai contract → FAIL; thiếu required
  field/type sai → FAIL có tên field; `state_digest` phải khớp fields;
  snapshot phải khớp state hiện tại + metadata; `output_sha256` định
  nghĩa chặt = SHA-256 của JSON canonical của pixels và phải khớp;
  `import_lut` phải echo hash/grid/look của chính bytes đầu vào.
- **Side-effect verification:** sau import/commit/switch/rollback/restore
  thành công, proxy re-read `get_state` và đối chiếu
  look/hash/grid/generation/digest đã tuyên bố; sau `close_session`
  session phải không đọc được nữa. Trả `ok` mà không thực thi → FAIL.
- **CLI transport thật:** timeout từng call enforce bằng `select` +
  deadline, quá hạn giết child và raise `TransportTimeout`; crash/EOF →
  `TransportCrash` (kèm stderr tail); JSON hỏng, token `NaN`/`Infinity`,
  response không phải object, `ok` không phải bool, `error_code` ngoài
  closed-set, thiếu `message`, dòng rỗng → `TransportError`. Không đường
  nào PASS hay treo harness được.
- **Not-run detection:** mỗi result có `executed`; `acceptance_gate()`
  chỉ PASS khi executed == expected > 0, không missing/duplicate/extra,
  mọi case PASS. Chạy 0/subset/fabricated-PASS đều BLOCKED/NOT_RUN.
- **Stale result:** `results.json` là envelope gồm `run_id` (uuid),
  `started_at`/`finished_at` UTC, `harness_source_sha256` (hash toàn bộ
  `harness_v2/*.py`), `payload_sha256`. `envelope.verify_envelope()` từ
  chối thiếu field, run-id khác run vừa chạy, hash nguồn khác, payload bị
  sửa, timestamp quá `max_age_s` hoặc ở tương lai.
- **Verdict tách bạch:** `results.json` có hai field riêng
  `harness_selftest` và `candidate_acceptance`
  (BLOCKED/NOT_RUN, executed 0/35, `candidate_pass_claimed: false`).

## 3. Adversarial adapter tests — 41/41 detected

Mỗi scenario là adapter gian dối/hỏng (hoặc run/result hỏng) mà harness
ngây thơ có thể PASS; DETECTED nghĩa là case đích FAIL/ERROR, transport
error, hoặc gate BLOCKED — không bao giờ PASS. Chi tiết từng scenario
(gồm thông điệp lỗi) nằm trong `results.json`
(`payload.harness_selftest.adversarial.scenarios`).

| ID | Nhóm | Scenario | Kết quả |
|---|---|---|---|
| `ADV-CAPABILITY-HELLO` | missing_capability | hello omits render_liveview_jpeg capability | DETECTED |
| `ADV-CAPABILITY-METHOD` | missing_capability | adapter object has no render method | DETECTED |
| `ADV-NOEXEC-IMPORT` | success_no_execute | import_lut ok but state unchanged | DETECTED |
| `ADV-NOEXEC-SWITCH` | success_no_execute | switch_look ok but state unchanged (seeded via real import path is also faked, so detection may occur at import) | DETECTED |
| `ADV-NOEXEC-SWITCH-ONLY` | success_no_execute | real imports, switch_look ok but does not execute | DETECTED |
| `ADV-META-ALWAYS-OK` | metadata_ok_data_wrong | validate_metadata always ok | DETECTED |
| `ADV-META-SNAPSHOT-WRONG` | metadata_ok_data_wrong | snapshot metadata firmware wrong despite ok | DETECTED |
| `ADV-DATA-RENDER-WRONG` | metadata_ok_data_wrong | render ok with inverted pixels and self-consistent hash | DETECTED |
| `ADV-FIXED-IMPORT` | fixed_fixture_return | import always returns identity_17 hash/grid | DETECTED |
| `ADV-FIXED-RENDER` | fixed_fixture_return | render always returns canned EXAMPLE_PIXELS | DETECTED |
| `ADV-FIELD-SESSION-ID` | missing_required_fields | create_session response missing session_id | DETECTED |
| `ADV-FIELD-STATE-DIGEST` | missing_required_fields | get_state response missing state_digest | DETECTED |
| `ADV-FIELD-SNAPSHOT` | missing_required_fields | capture_snapshot response missing snapshot | DETECTED |
| `ADV-FIELD-PIXELS` | missing_required_fields | render response missing pixels | DETECTED |
| `ADV-FIELD-ERROR-CODE` | missing_required_fields | switch_look response missing error_code | DETECTED |
| `ADV-FIELD-CAPABILITIES` | missing_required_fields | hello response missing capabilities | DETECTED |
| `ADV-CLI-TIMEOUT` | cli_timeout | CLI adapter hangs; per-call timeout must fire and kill it | DETECTED |
| `ADV-CLI-CRASH` | process_crash | CLI adapter exits immediately | DETECTED |
| `ADV-CLI-CRASH-MIDCALL` | process_crash | CLI adapter crashes after reading the request | DETECTED |
| `ADV-CLI-NOT-JSON` | malformed_json | stdout is not JSON | DETECTED |
| `ADV-CLI-NAN` | malformed_json | non-strict JSON NaN token | DETECTED |
| `ADV-CLI-ARRAY` | malformed_json | response is a JSON array, not object | DETECTED |
| `ADV-CLI-OK-STRING` | malformed_json | ok is a string, not bool | DETECTED |
| `ADV-CLI-BAD-ERROR-CODE` | malformed_json | unknown error_code outside closed set | DETECTED |
| `ADV-CLI-EMPTY-LINE` | malformed_json | empty response line | DETECTED |
| `ADV-NOTRUN-EMPTY` | not_run_detection | zero executed cases cannot PASS | DETECTED |
| `ADV-NOTRUN-SUBSET` | not_run_detection | 1/35 executed (all PASS) cannot PASS the full gate | DETECTED |
| `ADV-NOTRUN-EMPTY-SELECTION` | not_run_detection | empty case selection executes 0 and cannot PASS | DETECTED |
| `ADV-NOTRUN-DUPLICATE` | not_run_detection | duplicate case selection refused | DETECTED |
| `ADV-NOTRUN-FABRICATED` | not_run_detection | fabricated PASS rows with executed=False cannot PASS | DETECTED |
| `ADV-STALE-FRESH-OK` | stale_result | fresh envelope with matching run-id/hash verifies | DETECTED |
| `ADV-STALE-RUN-ID` | stale_result | run_id from a previous run | DETECTED |
| `ADV-STALE-SOURCE-HASH` | stale_result | harness source hash mismatch | DETECTED |
| `ADV-STALE-PAYLOAD-TAMPER` | stale_result | payload tampered after writing | DETECTED |
| `ADV-STALE-MISSING-FIELD` | stale_result | envelope missing run_id | DETECTED |
| `ADV-STALE-TIMESTAMP` | stale_result | result finished 2 days ago | DETECTED |
| `ADV-OPT-GUARD-DEBUG` | optimized_mode | guard with __debug__ False | DETECTED |
| `ADV-OPT-GUARD-ENV` | optimized_mode | guard with PYTHONOPTIMIZE=1 | DETECTED |
| `ADV-OPT-SUBPROCESS-DASH-O` | optimized_mode | -O -m harness_v2.selftest must exit nonzero/BLOCKED and not write/overwrite results.json | DETECTED |
| `ADV-OPT-SUBPROCESS-ENV` | optimized_mode | -m harness_v2.selftest must exit nonzero/BLOCKED and not write/overwrite results.json | DETECTED |
| `ADV-NO-ASSERT-STATEMENTS` | optimized_mode | AST scan: zero assert statements in harness_v2/*.py; oracle checks are explicit check() calls | DETECTED |

Bao phủ đủ các nhóm yêu cầu: missing capability (2), success-no-execute
kèm side-effect verification (3), metadata ok/data wrong (3),
fixed-fixture return (2), missing required fields (6), CLI timeout (1),
process crash (2), malformed JSON (6), not-run detection (5), stale
result run-id/timestamp/hash (6), optimised mode (5, gồm 2 subprocess
thật `-O`/`PYTHONOPTIMIZE` và quét AST 0 assert).

## 4. Mutation testing theo nhóm chức năng — killed 35/35, survived 0

Mutant là lỗi có ý nghĩa bơm vào reference mock
(`ReferenceMock(faults={...})`, chỉ để validate harness — không phải
candidate). KILLED = case đích FAIL/ERROR trước mutant; SURVIVED = lỗ
harness, sẽ làm self-test FAIL và phải báo cáo, không giấu.

**lut_validation** — killed 9, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `accept_nonfinite` | NaN/Inf silently swallowed | `LUT-NAN` | KILLED (case FAIL) |
| `accept_out_of_range` | value >1 clamped | `LUT-OUT-OF-RANGE` | KILLED (case FAIL) |
| `accept_malformed_rows` | wrong row count padded/truncated and accepted | `LUT-MALFORMED-SHORT` | KILLED (case FAIL) |
| `accept_unsupported_grid` | grid range check skipped (wrong error precedence) | `LUT-GRID-UNSUPPORTED-66` | KILLED (case FAIL) |
| `ignore_hash_mismatch` | declared sha256 never verified | `LUT-HASH-MISMATCH` | KILLED (case FAIL) |
| `ignore_grid_mismatch` | declared grid never verified | `LUT-GRID-MISMATCH` | KILLED (case FAIL) |
| `look_conflict_overwrite` | look_id silently re-bound to a different LUT | `LUT-LOOK-ID-CONFLICT` | KILLED (case FAIL) |
| `mutate_not_detected` | staged-byte mutation not detected at commit | `LUT-MUTATE-DURING-READ` | KILLED (case FAIL) |
| `partial_commit_accepted` | commit with missing bytes not reported PARTIAL_FILE | `LUT-PARTIAL-TWO-PHASE` | KILLED (case FAIL) |

**state_preservation** — killed 3, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `clobber_on_failed_import` | failed import resets active Look to builtin | `LUT-FAILED-PRESERVES` | KILLED (case FAIL) |
| `generation_bump_on_failure` | failure still bumps generation/digest | `LUT-NAN` | KILLED (case FAIL) |
| `import_no_execute` | import returns ok but state never changes | `LUT-VALID-17` | KILLED (case FAIL) |

**switch_rollback** — killed 4, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `switch_unknown_succeeds` | switch to unknown Look returns ok | `LOOK-SWITCH` | KILLED (case FAIL) |
| `switch_no_execute` | switch returns ok/target state but does not execute | `LOOK-SWITCH-DURING-PROCESSING` | KILLED (case FAIL) |
| `rollback_wrong_order` | rollback pops oldest history entry, not newest | `LOOK-ROLLBACK` | KILLED (case FAIL) |
| `rollback_no_execute` | rollback returns ok/previous Look but does not execute | `LOOK-ROLLBACK` | KILLED (case FAIL) |

**processing_snapshot** — killed 6, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `leak_switch_into_job` | mid-processing switch leaks into finished job snapshot | `LOOK-SWITCH-DURING-PROCESSING` | KILLED (case FAIL) |
| `wrong_image_accepted` | finish with wrong image/hash accepted | `CROSS-SESSION-WRONG-IMAGE` | KILLED (case FAIL) |
| `cross_session_job_visible` | job id usable from another session | `CROSS-SESSION-WRONG-IMAGE` | KILLED (case FAIL) |
| `job_consumed_on_wrong_image` | wrong-image finish consumes the job | `CROSS-SESSION-WRONG-IMAGE` | KILLED (case FAIL) |
| `snapshot_stale_generation` | snapshot reports previous generation | `SNAPSHOT-CONSISTENCY` | KILLED (case FAIL) |
| `snapshot_wrong_metadata` | snapshot metadata does not match expected metadata | `SNAPSHOT-CONSISTENCY` | KILLED (case FAIL) |

**metadata** — killed 3, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `metadata_ignore_missing` | missing metadata field assumed correct | `METADATA-MISMATCH` | KILLED (case FAIL) |
| `metadata_ignore_firmware` | firmware field never checked | `METADATA-MISMATCH` | KILLED (case FAIL) |
| `metadata_no_mismatched_fields` | METADATA_MISMATCH without mismatched_fields | `METADATA-MISMATCH` | KILLED (case FAIL) |

**render_sync** — killed 3, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `render_identity_always` | LUT never applied; render always identity | `LIVEVIEW-JPEG-SYNC` | KILLED (case FAIL) |
| `render_surface_diverge` | JPEG surface output differs from LiveView | `LIVEVIEW-JPEG-SYNC` | KILLED (case FAIL) |
| `render_wrong_output_hash` | output_sha256 does not match output pixels | `LIVEVIEW-JPEG-SYNC` | KILLED (case FAIL) |

**recovery** — killed 3, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `restore_corrupt_accepted` | corrupt state blob restores with ok | `STATE-RECOVERY-CORRUPT` | KILLED (case FAIL) |
| `restore_no_history` | restore drops rollback history | `STATE-RECOVERY` | KILLED (case FAIL) |
| `restore_no_execute` | restore returns ok/restored state but does not execute | `STATE-RECOVERY` | KILLED (case FAIL) |

**resources** — killed 2, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `resource_leak_bytes` | allocated_bytes grows every cycle | `RAM-CYCLES` | KILLED (case FAIL) |
| `resource_leak_handles` | open_handles grows every cycle | `RAM-CYCLES` | KILLED (case FAIL) |

**contract** — killed 2, survived 0

| Mutant | Lỗi bơm vào mock | Case đích | Kết quả |
|---|---|---|---|
| `hello_missing_capability` | hello omits a required capability | `HELLO-01` | KILLED (case FAIL) |
| `unknown_session_succeeds` | get_state on unknown session returns ok | `SESSION-UNKNOWN` | KILLED (case FAIL) |

## 5. Bằng chứng chạy (lần chốt)

```bash
cd ~/workspace/HOANG_A7C_QA_CONTINUE_DEC29
python3 -m harness_v2.make_fixtures   # 35 cases; 21 fixtures, 14 file .cube
python3 -m harness_v2.selftest        # exit 0, ~21s
python3 -O -m harness_v2.selftest     # BLOCKED, exit 3, results.json không đổi
PYTHONOPTIMIZE=2 python3 -m harness_v2.selftest  # BLOCKED, exit 3
```

Kết quả lần chốt (trong `results.json`, envelope tự verify trước khi ghi):

- `run_id`: `4d250c6c-8de5-443f-9f64-6ca92e1c65d4`
- `started_at`/`finished_at` (UTC): `2026-12-28T23:59:08+00:00` → `2026-12-28T23:59:29+00:00`
- `harness_source_sha256`: `f3aa44462f3ae9087e8b3e9ff56d5b9794426b7fc41366aaa71bf5897f52003a`
- Direct Python mock: **35/35 executed, 35 PASS**, gate PASS.
- CLI JSON-lines mock: **12/12 executed, 12 PASS**, gate PASS.
- Adversarial: **41/41 detected**, undetected = [].
- Mutation: **35/35 killed, 0 survived** (score 1.0).
- Candidate acceptance: **BLOCKED/NOT_RUN, executed 0/35**.

Đối chứng lỗ hổng cũ: v1 `python -O` + mutant `accept_nonfinite` cho
`LUT-NAN` PASS giả; v2 `python -O` → `BlockedError` ngay ở `run_cases`,
selftest exit 3.

## 6. Giới hạn còn lại / việc cần khi có RC1

- Chưa có adapter RC1 nên **chưa kết luận gì về candidate**; khi có, viết
  adapter mỏng theo `CONTRACT.md` §7–§8, chạy `run_cases` +
  `acceptance_gate` dưới nhãn candidate kèm candidate id/artifact hash,
  envelope riêng, rồi mới được rời BLOCKED.
- `output_sha256` được định nghĩa chặt ở v2 (SHA-256 JSON canonical của
  pixels); adapter RC1 phải theo định nghĩa này hoặc contract phải sửa
  có chủ đích trước khi chạy — không nới lỏng ngầm.
- Render kiểm bằng pixel list nhỏ (sync + áp Look, không phải độ chính
  xác màu); `resource_stats` do adapter báo (cần đo RSS ngoài cho claim
  RAM thật); không chạm camera/Adobe/firmware/on-device — VM/offline only.
- CLI timeout mặc định 60s/call; case grid 65 qua CLI chưa chạy trong
  subset (direct Python đã phủ) vì payload base64 lớn.

## 7. File trong harness_v2

`checks.py`, `adapter.py`, `cases.py` (35 case), `fixtures.py` +
`fixtures/`, `expected_results.json`, `reference_mock.py`, `runner.py`,
`adversarial.py`, `mutants.py`, `envelope.py`, `selftest.py`,
`make_fixtures.py`, `CONTRACT.md` (§8 hardening), `README.md`,
`results.json`, `HARNESS_AUDIT_VI.md` (file này).
