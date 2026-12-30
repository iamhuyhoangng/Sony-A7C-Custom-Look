# 07 — Lỗi đã biết & giới hạn (HOANG A7C, tới 29/12/2026)

> **Khóa:** COLOR/FIRMWARE FREEZE · REAL CAMERA **NO-GO** · `isp_sync_gate=0` ·
> BODY VERIFIED **0/18** · GATE-02 **NO-GO** · Yichen hibernated.
> Tài liệu này ghi lỗi/giới hạn *đã chứng minh hoặc đã khai*, tách PASS thật /
> PASS offline / PARTIAL / UNVERIFIED / BLOCKED. Không mục nào được nâng cấp
> bằng suy luận. Nguồn: báo cáo QA độc lập RC1/RC2/RC2.1, QA_FIX, Patch04,
> Verified ROI locked, CLEAR v6 gate A–C (29/12) trên VM.

## 1. Verdict hiện tại theo vòng candidate

| Vòng | Harness 35 | Regression 17 | Probe bổ sung | Verdict |
|---|---|---|---|---|
| RC1 | executed 35/35: 32 PASS, 2 FAIL (`HELLO-01`, `STATE-RECOVERY`), 1 ERROR (`STATE-RECOVERY-CORRUPT`) | — (17 FAIL gốc từ `qa_part2` 85 check: 68/17) | benchmark/visual defect | **CONDITIONAL FAIL / NOT READY** |
| RC2 | 35/35 PASS | 16 PASS / 1 FAIL (A16 đóng gói CRLF/golden) | 25 probe: 22 PASS/3 FAIL | **CONDITIONAL FAIL / NOT READY for GATE-02** |
| RC2.1 | 35/35 PASS | 17/17 PASS, A16 đóng thật | 36 probe: 33 PASS/3 FAIL | **CONDITIONAL FAIL (offline) / NOT READY for GATE-02; chưa đề xuất đóng băng** |

18 chức năng (RC2/RC2.1 audit): **7 PASS OFFLINE, 7 PARTIAL, 1 UNVERIFIED (ID02),
2 DEFERRED (ID09/10), 1 BLOCKED (ID18); BODY VERIFIED 0/18.** Simulator PASS
không nâng thành body-verified.

## 2. Lỗi còn mở (blocker/major trước)

1. **B7 split-brain lost-update (Med, còn mở ở RC2.1).** Cơ chế `portable_lock`
   Linux PASS và có evidence Windows cho lock primitive, nhưng không code sản phẩm
   nào gọi `assert/verify_lock_held` trước commit. Repro: P1 dừng trong lock →
   lock bị rotate → P2 commit → P1 resume vẫn commit ghi đè (lost update).
   Windows integrated write **UNVERIFIED**. Điều kiện đóng: gọi assert ngay trước
   commit/write trong ShotStore + đường ghi tích hợp; regression rotation không
   lost-update trên Linux **và** Windows thật.
2. **Governance khai báo patch chưa có allowlist (Major, cơ chế).** Sửa file thứ 6
   rồi tự khai báo + tính lại self-digest vẫn `reconciled=True`. Instance RC2.1 sạch
   nhờ pin SHA ZIP/manifest, nhưng cơ chế có thể hợp thức hóa mismatch ngoài phạm vi
   (đúng 5 file lệch có chủ đích ở RC2.1). Điều kiện đóng: allowlist đúng 5 path
   hoặc pin phía intake + negative test "file thứ 6 tự khai phải FAIL".
3. **GATE-02 NO-GO.** Chưa owner sign-off của William + chưa chạy thật trên PC theo
   điều kiện gate; QA không ký thay. ID18 BLOCKED (recovery offline đa số PASS nhưng
   còn defect + brick recovery chưa chứng minh trên body).
4. **Provenance HEAD↔bytes UNVERIFIED.** Gói candidate không có `.git`; commit khai
   trong checkpoint không đối chiếu được với bytes từ gói (Low nhưng lặp lại RC1→RC2.1).
   Log clean-zip RC2.1 là bản đóng gói sớm hơn gói giao (111/111 vs 114/114);
   screenshot/video vẫn của RC2.
5. **Frozen asset vắng trong gói (Option B).** ID02 UNVERIFIED từ gói; clean-zip own
   tests RC2: 47 pass/4 fail/1 skip do frozen looks vắng; preflight BLOCKED exit 2
   là trung thực nhưng gói không standalone. Frozen 13/13 trên worktree PC là claim
   **UNVERIFIED** từ VM/gói.

## 3. Lỗi đã đóng (giữ regression, không mở lại khi không có bằng chứng mới)

- **P0 truthiness harness v1:** `executed="false"` ×35 + `status="PASS"` từng cho PASS
  giả. Đã sửa fail-closed (schema 13 trường, bool thật, status↔executed nhất quán,
  duplicate/extra/missing bị chặn); negative 96/96. Cùng lớp lỗi đã rà ở RC1 intake,
  envelope, adversarial. Bài học: mọi cổng đếm theo truthiness đều là false-PASS chờ sẵn.
- **A16 đóng gói (RC2 FAIL → RC2.1 PASS):** ZIP CRLF vs golden LF làm staging packaged
  `reconciled=False` (53/53 modified) trong khi test synthetic che lỗi. RC2.1 khôi phục
  LF, apply→verify 54/54→rollback removed 54, tamper bị chặn. Bài học: test trên
  packaged tree thật, không synthetic thay thế.
- **Staging 54/164:** đã đính chính 164 − 111 excluded = 53 + `MANIFEST.sha256` = 54
  applied files; không còn "54 không rõ nguồn". Gate vẫn BLOCKED tới khi
  apply/verify/rollback dùng chung applied inventory trên candidate thật.
- **ICC sRGB Patch03:** profile Adobe (wtpt D65 không adapt) bị Patch03 phân loại
  `NOT_SRGB` do kỳ vọng D50. Patch04 Stable nhận cả D50/D65, tolerance không nới,
  impostor vẫn bị chặn, số pixel giống hệt. Baseline thay thế chờ Astra/William duyệt;
  trích ICC trực tiếp từ TIFF Gate B trên PC vẫn chưa làm (hash profile VM đã khớp
  byte-identical `2b3aa164…af7e`/3144 B với 7 JSON Gate B).
- **Adobe Amount:** v6B Amount 75 ≡ v6B_75 Amount 100 pixel-identical (Gate B);
  `_75` ở 100 đã là 75% — không cộng thêm slider 75. Direct v6B_75 Amount 75 vẫn còn nợ đo.

## 4. Giới hạn màu / ROI / CLEAR (không suy quá bằng chứng)

- **Verified ROI là diagnostic, không phải điểm.** Recalc 1008 dòng trên render có sẵn,
  không trọng số/tổng điểm/quyết định recipe. Retraction bắt buộc: margin CLEAR 0.044
  và số skin/white cũ (box đo nhầm prop/sky/branches/grass/rock) **đã rút**; trên ROI
  khóa sạch, CLEAR c1 skin tệ hơn 22b cả tuning lẫn holdout. FL aux chỉ là ứng viên
  post-hoc (đã nhìn holdout); holdout cũ không còn "chưa chạm". Kết luận màu cần
  holdout tươi + rescore khóa + xử lý overlap/double-count (highlight ⊂ backlight,
  eyes ∩ face_skin…) + luật NA/INSUFFICIENT định trước. Skin tuning n=3, white n=2 —
  mẫu nhỏ, không pool tuning/holdout khác n/scene.
- **CLEAR v6 chưa có bản thắng.** Gate A PASS (Camera Matching Light/Portrait/Standard/
  Neutral tồn tại cho đúng ILCE-7C; Light là benchmark ưu tiên), Gate B đo Amount xong,
  Gate C render 9 profile trên 1 frame. Blind A–I chưa chấm; v6 chủ yếu nén chroma,
  green hue và lipstick-đỏ-cam chưa sửa; cảnh khác/ROI Gate D/Lightroom Gate E
  **UNVERIFIED**; không bản nào thay v5/S8 trước khi William chấm. CLEAR v5 chỉ hợp
  sunset/pine-hill; sáng thường/shade dễ harsh green + cast hồng-tím, lệch makeup.
- **S8 là mốc vàng PASS OFFLINE; S9–S10.1 BLOCKED giữ S8.** Phase 22E BLOCKED/diagnostic;
  Phase 20 PASS OFFLINE SIMULATOR, không mở lại khi không được yêu cầu. ID03/ID14/ID15
  từng PENDING RECONCILIATION ở vòng RC1 — đối chiếu theo checkpoint mới nhất, không
  mang nhãn cũ sang vòng mới nếu chưa kiểm lại.

## 5. Giới hạn nền tảng / bằng chứng

- **Windows chưa kiểm chứng:** locking `msvcrt`, integrated write, đường dẫn/line-ending
  trên Windows thật, Lightroom test-catalog workflow (BLOCKED_FOREGROUND khi chưa bàn
  giao Adobe). Linux PASS không suy thành Windows PASS.
- **Benchmark VM ≠ BIONZ:** RSS/tốc độ trên VM/host không chứng minh hiệu năng body;
  ID05 PARTIAL vì evidence benchmark bị bỏ khỏi ZIP RC2.1 + khác phần cứng.
- **Visual evidence giới hạn:** screenshot 640×480 + video ngắn, một cảnh indoor,
  AF box còn lệch tóc/mắt ngoài box ở RC2, PROT OFF mặc định; không thay kiểm chứng LCD/EVF thật.
- **CSV readiness từng lỗi cột** (ID18 11 trường/10 cột do comma không quote ở RC2) —
  mọi CSV giao nộp phải parse kiểm số cột trước khi tin.
- **Chưa có tới LCD Sony A7C thật:** body/firmware route hợp lệ, Live View/BIONZ parity,
  LCD/EVF calibration, touch/AF hardware, RAW/JPEG pipeline thật, burst/nhiệt/pin,
  Protect DB, recovery khi mất giao tiếp, AWB động/Memory Recall/lens thật — tất cả
  UNVERIFIED, máy thật NO-GO.

## 6. Giới hạn của chính bộ QA

- Harness 35 + regression 17 **không bao phủ**: benchmark, visual/UX đầy đủ, Windows
  locking, body thật, GATE-02 sign-off; regression 17 không bao phủ
  HELLO-01/STATE-RECOVERY (ngoài 17 probe gốc). Xanh hai cổng này ≠ acceptance.
- Adapter bám API candidate hiện tại (`applied_inventory`, `portable_lock`,
  `intake_gate02_runner`, `session_storage`, `input_dispatch`); candidate đổi API thì
  phải sửa adapter, giữ nguyên tiêu chí — không nới tiêu chí cho khớp code.
- Probe lịch sử (old_g1 36/74, qa_part2 85) gắn API/đường dẫn vòng cũ; dùng làm
  regression tham chiếu, không chạy lại nguyên trạng để kết luận vòng mới.
- Fault injection/fuzz/soak nằm trong source candidate; QA độc lập chưa có bản
  fault-injection riêng tách khỏi Anti — khi cần, viết mới synthetic thay vì copy source.
- TIFF16 RAM-peak test env-gated (1 skip); Color QA Toolkit chỉ synthetic/oracle;
  ROI auditor đo trên ảnh được cấp, không tự chứng minh ROI đúng scene/nguồn.

## 7. Điều kiện vòng sau (tối thiểu, theo thứ tự)

1. Đóng B7 integrated (assert trước commit + regression rotation Linux/Windows thật).
2. Allowlist 5 patch path/pin intake + negative test file thứ 6.
3. Provenance HEAD↔bytes + log clean-zip đúng gói giao; visual evidence đúng vòng.
4. QA lại đúng checkpoint mới (harness 35 + regression 17 + probe bổ sung) trên
   packaged tree; không sửa source Anti trong vòng QA.
5. Chỉ sau đó mới xét đóng băng candidate; GATE-02/body vẫn chờ William + kiểm chứng thật.
