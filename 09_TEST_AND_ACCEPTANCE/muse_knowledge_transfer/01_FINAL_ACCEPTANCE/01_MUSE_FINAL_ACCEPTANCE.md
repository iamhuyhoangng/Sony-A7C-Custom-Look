# NGHIỆM THU ĐỘC LẬP GIỚI HẠN — RC2.1 HOTFIX (29/12/2026)

## Verdict (tách riêng, không suy lẫn nhau)

- **OFFLINE ACCEPTANCE: PASS OFFLINE** (còn residual Low H-1..H-4 ghi ở cuối, không chặn bàn giao; B7 tích hợp + allowlist 5 file + A16 đã đóng thật trên cây đóng gói).
- **READY FOR DEVELOPER HANDOVER: READY** — bàn giao đúng instance dưới đây kèm pin hash ngoài (ZIP + policy file) ở mục 3.
- **HARDWARE READINESS: UNVERIFIED.**
- **REAL CAMERA: NO-GO.** Khóa giữ nguyên: COLOR/FIRMWARE FREEZE ACTIVE, `isp_sync_gate=0`, BODY VERIFIED **0/18**, GATE-02 **NO-GO** (không ký thay), Yichen HIBERNATED.
- Không sửa source/worktree của Anti, không dữ liệu khách/cá nhân, không RC3/framework/Adobe research. Defect mới chỉ ghi nhận.

## 1. Gói / CRC / manifest

- `HOANG_A7C_RC21_HOTFIX_FINAL.zip`: **4.133.794 byte**, SHA-256 `e80ef33386600bc21aece8aed89639adbad40c2045098c0b58f70ca98600d4ee` — khớp công bố, kéo từ PC qua paired-device `files.upload`, giải nén sandbox trên VM Linux.
- **126 entry, CRC 126/126 OK** (`testzip=None`, tính lại CRC từng entry), 0 trùng tên, 0 traversal, 0 symlink.
- `MANIFEST_SHA256.txt` **125/125 OK** trước và sau khi chạy test (file thứ 126 là chính manifest); cây candidate không bị sửa, 0 `__pycache__`/`.pyc` phát sinh.
- File nguồn: **90** (85 `.py` + 4 `.json` + 1 `.sh`), còn lại media/docs/csv/diff/txt/sha256.

## 2. Provenance — UNVERIFIED ở tầng commit

- Bảng checkpoint trong gói: **14/14** file khớp byte + SHA-256 đo thật (gồm `portable_lock.py c46fd3c1…`, `patch_authorization.py 067002be…`, policy `232e245f…`, `shot_store.py 6a82dafe…`, `capture_candidate.py 3cc165bf…`, `integrated.py 86e9d076…`, 2 golden `5d5d4931…`/`01a91a93…`).
- Source `e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e` và tag `checkpoint-dec29-rc2.1-hotfix` có khai trong gói; **HEAD `9e04ba939d95e088ecb92b30b2c2e1f4f41affa8` không xuất hiện trong ZIP và gói không có `.git`** → quan hệ commit/tag ↔ packaged bytes **UNVERIFIED** từ gói (chỉ verify được bytes ↔ bảng hash + pin ZIP ở trên).
- So cây RC2.1 đã nghiệm thu trước: 115 path chung, 78 trùng byte, **9 file đổi nội dung** (đúng 9 path trong `source_diff_rc21_to_hotfix.diff`: candidate manifest, applied_inventory, patch_authorization, portable_lock, capture_candidate, integrated, shot_store, 2 test hotfix), 28 file chỉ đổi CRLF→LF, 11 file mới (docs/evidence hotfix + policy + patch_authorization + 2 test). Simulator/app/tools không đổi nội dung.

## 3. AUTHORIZED_PATCH_POLICY — PASS, có biên độc lập rõ ràng

- Đúng **5 path**: `capture_candidate.py`, `integrated.py`, `shot_store.py`, `tests/test_critic_s0_patch2.py`, `tests/test_staging_new.py`; `max_authorized_files=5`, `approval_source=ASTRA_RC21_HOTFIX_BOUNDED_ALLOWLIST`, allowlist cứng trong code `patch_authorization.py` trùng 5/5.
- Golden: `golden_sha256` trong policy khớp golden manifest 164 entry **5/5**; hash hai golden manifest trong policy khớp file thật (`01a91a93…`, `5d5d4931…`) — golden S8 không bị sửa.
- Authorized: `authorized_sha256` khớp byte trên đĩa + `applied_files` + `intentional_patches` của candidate manifest **5/5**; `policy_sha256=b6ab3a917d56dc663f571d2128a3f2d939fedf9c340e11b1dc0fa68f66410a48` tính lại khớp; candidate `manifest_sha256=e6360d25…` tính lại khớp, applied 54, intentional 5.
- Probe độc lập trên bản sao: **file thứ 6 tự khai + ký lại candidate manifest → REJECT** (`reconciled=False`, nêu tên `strict_json.py`); thêm file thứ 6 vào chính policy + ký lại policy → vẫn **REJECT** (allowlist cứng trong code + max 5).
- Biên độc lập (H-4): sửa `authorized_sha256` của 1 trong 5 path trong policy rồi ký lại `policy_sha256` (self-digest) thì PASS — policy độc lập với candidate manifest, nhưng không tự neo được chính nó. Neo ngoài bắt buộc khi bàn giao: pin ZIP `e80ef333…` + policy file `232e245f…` + `policy_sha256 b6ab3a91…` ở trên.

## 4. B7 tích hợp `ShotStore.set_protect` — PASS trên Linux, Windows là evidence của candidate

Linux VM, đa tiến trình OS thật, probe độc lập (không dùng test của candidate):

- **Rotation/stale:** P1 dừng tại `protect_tmp_written` giữ lock, lock bị rotate, P2 commit `protect=False, epoch=1`, P1 resume → **ABORT `LockLostError`**, final trên đĩa giữ nguyên cam kết P2 (`False/epoch1`), 0 `.tmp` sót, tmp của P1 vào quarantine (zero unlink). Lost-update của RC2.1 đã đóng.
- **Concurrent/CAS không rotate:** manifest bị writer ngoài đổi tại hook (epoch 7) → `ConcurrentWriteError`, bản epoch 7 được bảo toàn nguyên vẹn.
- **Concurrent thường (không rotate):** P2 bị chặn khi P1 giữ lock, sau đó commit tuần tự epoch 1→2, final đúng.
- **Sequential:** capture epoch0 → protect epoch1 → delete bị từ chối → unprotect epoch2 → delete OK.
- Cơ chế: `_locked()` yield `lock_fd`, `_tmp_replace()` gọi `assert_lock_held` + CAS SHA-256 của manifest đích ngay trước `os.replace()`, abort thì quarantine tmp, không replace.
- **TOCTOU residual (H-3, Low):** vẫn còn cửa sổ hẹp giữa kiểm tra CAS/lock và `os.replace()`; mô phỏng writer thù địch chèn đúng cửa sổ đó thì ghi đè được. Không có hook ở điểm đó trong product, cửa sổ chỉ là khoảng check→replace — khác hẳn lỗi cũ dừng deterministic tại hook. Ghi nhận, không mở vòng sửa trong nghiệm thu này.
- Phạm vi đã verify trực tiếp: `ShotStore.set_protect` + `SafeExporter._persist_index` (test candidate). Các đường di chuyển nhiều file khác của `capture_candidate.py` dựa assert trước commit index + rollback, không rotation-test riêng vòng này.
- **Windows:** không chạy lại trên PC (tránh chạm worktree Anti). Evidence candidate trong gói (win32, Python 3.12.10, pytest 9.2.0): B7 tích hợp 4/4, patch-auth 7/7, full regression **76 passed** — đây là evidence candidate-supplied đã băm trong manifest 125/125, không phải kết quả QA chạy lại trên Windows. Kết quả QA chạy lại là Linux ở trên + mục 6.

## 5. A16 packaged tree — PASS

- `build_applied_inventory` trên cây đóng gói nguyên trạng: `reconciled=True`, `patch_authorization_verified=True`, golden 164 = excluded 111 + included 53, extra 1, **applied 54**, intentional 5, **anomaly 0**.
- Apply → verify **54/54** → rollback sạch removed **54**, dest biến mất. Tamper 1 file + thêm file lạ: verify `ok=False`, rollback removed 53, **bảo toàn file đã sửa + file lạ**.

## 6. Test chạy lại trên Linux (không viết lại harness)

- Harness_v2 **35/35 PASS**, gate PASS (adapter chỉ đổi đường dẫn/hash gói, diff lưu ở `evidence/harness35_adapter_path_diff.txt`; harness gốc không sửa).
- Regression 17 **17/17 PASS**, validator `VALID verdict=PASS` (gồm A0/A0b/A10–A16/B7/C4/C7/C11/C19/D2/D7/D8).
- Test gốc của candidate chạy nguyên hàm (shim pytest tối thiểu `tmp_path`/`raises` vì VM không có pytest; file test không sửa): B7 tích hợp 4 + patch-auth 7 + B7 multiprocess/A16 3 + sign-off cô lập 6 = **20/20 PASS**.
- Preflight standalone: `BLOCKED` exit 2 không traceback (frozen ngoài gói theo Option B + VM thiếu pytest) — nhưng xem H-2.

## 7. 14 nhóm defect lịch sử (chỉ nhóm bị ảnh hưởng)

- Bị ảnh hưởng trực tiếp bởi hotfix và đã kiểm lại: **D-02** đóng gói (manifest/CRC/A16 PASS; residual H-2 ở preflight), **D-03/D-04/D-05/D-06** applied_inventory (A10–A14 trong regression 17 PASS + patch-auth), **D-07** sign-off (A15 + sign-off 6/6, GATE-02 vẫn NO-GO).
- Không đổi nội dung (chỉ CRLF→LF), bằng chứng cũ + 35/17 còn đứng: D-01, D-08, D-09, D-10, D-11, D-12 — PASS OFFLINE như vòng RC2.1.
- **D-13** benchmark: không chạy lại vòng này → UNVERIFIED ở vòng này (số RC2 cũ không suy sang hotfix). **D-14** visual: media/screenshot trùng byte RC2.1/RC2, PARTIAL như cũ (AF trên tóc trong screenshot cũ, PROT OFF mặc định), không nâng cấp.

## 8. Readiness 18 ID

CSV 19 dòng × 10 cột đúng, ID01–ID18 đủ: **PASS_OFFLINE 7** (ID01,03,04,07,08,14,15), **PARTIAL 7** (ID05,06,11,12,13,16,17), **UNVERIFIED_IN_STANDALONE_ZIP 1** (ID02, frozen ngoài gói), **DEFERRED 2** (ID09,10), **BLOCKED 1** (ID18, chờ OWNER_SIGN_OFF + recovery phần cứng). Body **0/18 UNVERIFIED** mọi ID; hotfix không nâng ID nào lên body-verified. ID16/ID18 được củng cố ở tầng offline (B7/allowlist) nhưng giữ nguyên phân loại.

## 9. Defect/residual ghi nhận (chỉ ghi, không sửa)

| ID | Mức | Nội dung |
|---|---|---|
| H-1 | Low | Provenance: HEAD `9e04ba93…` vắng trong ZIP, không `.git` → commit↔bytes UNVERIFIED; checkpoint khai diff 85.496 byte nhưng file thật 83.652 byte; `AUTHORIZED_PATCH_POLICY.json` không nằm trong 9 path của diff; log clean-zip cuối được nhắc là file sibling ngoài ZIP, không kiểm được từ gói. |
| H-2 | Low | `rc2_preflight.py`/dependency inventory cũ so với hotfix: 3 distributable mismatch (app/core + dual-look engine do CRLF→LF, candidate manifest là bản RC2.1 cũ) → BLOCKED fail-closed nhưng lý do một phần stale, ngoài frozen vắng + thiếu pytest trên VM. |
| H-3 | Low | TOCTOU cửa sổ check→`os.replace()` còn lại (mục 4), cần writer thù địch local chèn đúng cửa sổ. |
| H-4 | Low | Policy tự neo bằng self-digest; sửa authorized hash trong policy + ký lại thì qua — phải pin hash ngoài khi bàn giao (mục 3). File thứ 6 vẫn bị chặn kể cả khi sửa policy. |

## 10. Evidence kèm theo (đường dẫn tương đối)

`results.json` (machine-readable) và `evidence/`: `probes_result.json`, `b7_probes_result.json`, `candidate_tests_result.json` + stdout, `harness35_results.json` + report + stdout + adapter diff, `regression17_result.json` + stdout, `preflight.json`, kèm script probe `probes.py`, `b7_probes.py`, `run_candidate_tests.py` để chạy lại.
