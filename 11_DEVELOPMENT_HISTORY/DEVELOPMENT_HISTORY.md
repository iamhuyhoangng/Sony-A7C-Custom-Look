# Lịch Sử Phát Triển & 9 Bài Học Kỹ Thuật Cốt Lõi (`DEVELOPMENT_HISTORY.md`)

> **KHÓA QUẢN TRỊ BẮT BUỘC (GOVERNANCE LOCKS — BẤT BIẾN)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO`

Tài liệu này tổng hợp trung thực toàn bộ tiến trình phát triển của dự án **Sony A7C Custom Look** dựa trên lịch sử commit Git thực tế (`7aa138a` → `9e04ba93`, tổng hợp từ nhánh chính thức `checkpoint-dec29-rc2.1-hotfix`) và các báo cáo kiểm định độc lập (RC1, RC2, RC2.1, Hotfix Final).

> **Lưu ý trung thực lịch sử:** Các giai đoạn phôi thai trước mốc commit lưu trữ đầu tiên trong kho (`7aa138a` — *Document offline ILCE-7C audit and verify pinned artifacts*) và các phiên thử nghiệm nháp không có bản ghi commit lưu trữ được ghi nhận là **không có log kho mã nguồn lưu trữ**; tài liệu này **tuyệt đối không suy diễn hay bịa đặt** chi tiết cho các giai đoạn thiếu hồ sơ.

---

## 1. Mục Tiêu Ban Đầu & Tiến Trình Chuyển Dịch Kiến Trúc (Theo Mốc Commit Thực Tế)

### Giai Đoạn I — Kiểm Toán Ngoại Tuyến, Mô Hình Hóa Phiên & Khảo Sát Khả Thi Firmware (Phase 1–8)
- **Các mốc commit chính:** `7aa138a` → `10671ab` → `051bef8` → `3376b95` (Phase 4) → `b565c63` (Phase 5) → `da4c3dd` (Phase 6) → `89f86ce` (Phase 7) → `5220a48` (Phase 8).
- **Mục tiêu & hướng tiếp cận ban đầu:** Nghiên cứu khả năng đưa 2 Creative Look (`HOANG CLEAR` và `HOANG FL`) trực tiếp lên thân máy Sony `ILCE-7C` thông qua hệ sinh thái mở (kernel/RAM mod, `bionz-cli`, `mlv2`).
- **Bước ngoặt kiến trúc #1 (Đóng băng Firmware & Khóa cứng `isp_sync_gate = 0`):**
  - Phase 4 (`3376b95`): Kiểm toán độc lập phát hiện & sửa 7 lỗi hợp đồng mô hình mô phỏng (`BUG-SIM-01..07`, đạt `41/41` test).
  - Phase 6–8 (`da4c3dd`, `89f86ce`, `5220a48`): Xác nhận rào chắn vật lý và an toàn nghiêm trọng — thiếu cửa sổ đồng bộ ISP chụp tĩnh (`isp_sync_gate = 0`, 4 khóa an toàn bắt buộc), hiện tượng dịch địa chỉ PA đa thân máy (`Issue #1310`), xung đột phiên bản firmware `2.00` vs `2.03`, xung đột giấy phép thương mại (`PolyForm-NC` / `GPL`), và rủi ro brick trên **thân máy kiếm sống duy nhất** của chủ dự án.
  - **Quyết định chuyển hướng:** Đóng băng hoàn toàn nhánh can thiệp firmware (`FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO`), chuyển sang **Khoa học Màu trên PC + Công thức Menu gốc Sony (an toàn 100%)**.

### Giai Đoạn II — Khoa Học Màu, Adobe Enhanced XMP & Đóng Băng Thiết Kế Màu (Phase 9–16)
- **Các mốc commit chính:** `a0f6e3d` (Phase 9) → `f3bc933` & `ada0179` (Phase 10) → `bfc681e` (Phase 11) → `0d3cb5d` (Phase 12) → `f9c6bd8` & `a77fb89` (Phase 13, tag `checkpoint-phase13-f9c6bd8`) → `9862f31` (Phase 14, tag `checkpoint-phase14-9862f31`) → `6dcfa7f` (tag `master-finalization-dual-look-freeze`) → `2698c58`, `d6d8db1`, `8c48f4f` (Phase 15) → `74d2d9e`..`18797d0` (Phase 16).
- **Thành tựu & điều chỉnh lớn:**
  - Hotfix Phase 10 (`ada0179`): Khắc phục giới hạn Adobe DNG `kMaxDivisions3D = 32` bằng nội suy tứ diện `33³ → 32³` và cấp UUID mới.
  - Phase 12–14: Phát triển cặp Look thương mại `HOANG CLEAR v5 Commercial` và `HOANG FL-inspired v5 Soft Film` (loại bỏ `FL v4 Balanced/Signature` do chủ dự án từ chối), lập `DUAL-LOOK MASTER COLOR DESIGN FREEZE` khóa `13/13` mã băm SHA-256 (`6dcfa7f`).
  - Phase 16 (`74d2d9e`..`18797d0`): Đóng gói động cơ `DualLookSession` (3 lựa chọn cố định, chống cộng dồn, `10.500` lần chuyển Look `0` lỗi), kiểm định `50.000` điểm off-grid (`ΔE00 mean = 0.02901`), vá các lỗi an toàn đường dẫn/EXIF/ICC/cancellation.

### Giai Đoạn III — Ứng Dụng PC, Trình Mô Phỏng LCD 640×480 & Kiểm Toán Phase 22E (Phase 17–22E)
- **Các mốc commit chính:** `00d0bca` → `8b1bf0b` → `af1e98d` (Phase 19) → `b801cef` & `84ed74f` (Phase 20, tag `checkpoint-phase20-pre-closure-b801cefb`) → `5cd7eed`..`ee8c1db` (Phase 22E, tag `checkpoint-dec29-pre-s8-ee8c1db`).
- **Bước ngoặt kiến trúc #2 (Tái định hướng về Trải nghiệm LCD Sony A7C):** Xây dựng trình mô phỏng tương tác `04_LCD_SIMULATOR/` đúng độ phân giải `640×480` với đủ màn hình chụp, chọn Look, Calibration, Playback AF, Protect và kiểm toán lại toàn bộ 18 tính năng (`ID01..ID18`).
- **Rút lại kết luận sai ở Phase 22E (`e785d89`, `ee8c1db`):** Kiểm toán pháp y phát hiện lỗi đặt hộp ROI chưa kiểm tra overlay từ Phase 22C/22E, lập bộ ROI V2 đã xác minh và thu hồi toàn bộ điểm số/xếp hạng bị nhiễm lỗi.

### Giai Đoạn IV — Chuỗi Cứng Hóa Sản Phẩm Offline & Nghiệm Thu Độc Lập (Dec 29 Candidate → RC1 → RC2 → RC2.1 → RC2.1 Final Hotfix)
- **Candidate (`7b5cafd`, tag `checkpoint-dec29-pre-rc1-7b5cafdf`):** Triển khai `ID03` `.cube` import, tối ưu RAM theo dải 64 dòng, chuẩn hóa nhãn ASCII LCD.
- **RC1 (`404e11f`, `03da907`, tag `checkpoint-dec29-rc1`):** Ra mắt bộ benchmark 12 tầng, stress soak RAM, khóa đa nền tảng `portable_lock` ban đầu và tầng đối soát S8.
- **RC2 (`4699857`, `478f229`, tag `checkpoint-dec29-rc2`):** Khắc phục toàn diện 14 nhóm lỗi (`D-01..D-14`) + 17 probes + 3 ca Harness v2 (`state_recovery`, `STATE_CORRUPT`); chuẩn hóa đóng gói **Option B** (`rc2_preflight.py` fail-closed); tối ưu strip xuống **`4 workers × 32 rows`** (giảm Peak WSet từ `634.96 MB` xuống `504.75 MB`, `MAE = 0.0` trên `24/24` tổ hợp); kiểm định độc lập Muse RC2 đạt `35/35` Harness v2 nhưng **phát hiện FAIL `A16` trên ZIP thật** và **PARTIAL `B7` trên Windows đa tiến trình**.
- **RC2.1 (`6cf353f`, `5c0f132`, tag `checkpoint-dec29-rc2.1`):** Sửa giới hạn 4 mục của biên bản Muse RC2: (1) chuẩn hóa LF & lập `CANDIDATE_APPLIED_MANIFEST.json` giữ bất biến golden S8; (2) bổ sung Win32 `GetFileInformationByHandle` cho `portable_lock.py`; (3) cô lập 5 biến âm tính của `verify_owner_sign_off()`; (4) sửa CSV ID18 về đúng 10 cột & kiểm chứng AF `<= 1 px` gắn nhãn `SIM AF`.
- **RC2.1 Final Hotfix (`e6f68dce` code + `9e04ba93` docs, tag `checkpoint-dec29-rc2.1-hotfix` — Mốc Chính Thức Hiện Hành):**
  - Đóng triệt để lỗ hổng `B7` trên đường ghi tích hợp (`ShotStore`, `SafeExporter`, `integrated.py`) bằng `assert_lock_held()` + CAS SHA-256 trước `os.replace()` + quarantine zero-unlink.
  - Đóng lỗ hổng quản trị tự ký bằng chính sách phê duyệt độc lập `AUTHORIZED_PATCH_POLICY.json` (`max_authorized_files = 5`) + `patch_authorization.py`.
  - Đạt **`76/76 PASS`** trong worktree Windows, **`48/48`–`49/49 PASS`** ở bản standalone, và được nghiệm thu độc lập Muse Final Acceptance xác nhận **`OFFLINE ACCEPTANCE: PASS OFFLINE | READY FOR DEVELOPER HANDOVER`** (kèm 4 residual mức Low `H-1..H-4` được ghi nhận minh bạch; `HARDWARE READINESS: UNVERIFIED | REAL CAMERA: NO-GO`).

---

## 2. Chín Bài Học Kỹ Thuật Bắt Buộc (9 Mandatory Lessons Learned)

Mọi lập trình viên hoặc AI tiếp quản dự án **bắt buộc nắm rõ 9 bài học đắt giá sau** để không lặp lại sai lầm đã trả giá bằng nhiều vòng kiểm định:

### Bài Học 1 — Lỗi Semantic ROI (Phase 22E)
- **Sự cố:** File `phase22c_manifest.json` khóa tọa độ hộp ROI lấy từ ảnh thu nhỏ `460px` mà **không kiểm tra bằng ảnh overlay trực quan**, sau đó bị copy nguyên si sang `phase22e` và `phase22e3`. Hậu quả là hộp `face_skin` đo trúng **tóc đen (`S02`), ô bồ công anh trắng (`S03`), bầu trời mây xanh (`S05`), và nắng cháy + cành cây (`S06`)**, tạo ra báo động giả `SKIN_HUE_DRIFT (+10.99°..11.99°)` và làm vô hiệu toàn bộ bảng xếp hạng 7 trọng số.
- **Nguyên tắc rút ra:** Mọi hộp ROI ngữ nghĩa bắt buộc phải xuất ảnh overlay kiểm tra bằng mắt trước khi chấm điểm; cấm gộp điểm định lượng khi vùng chưa được kiểm chứng; vùng thiếu dữ liệu phải gắn `INSUFFICIENT_DATA` / `NOT_APPLICABLE`.

### Bài Học 2 — Lỗi Off-Axis Chroma Của `CLEAR v5`
- **Sự cố:** `CLEAR v5` đạt trục xám trung tính cực sạch (`max C* = 0.0001`), nhưng khi áp ra thực chiến đa bối cảnh (ánh sáng thường, bóng râm, couple, makeup nữ) lại bộc lộ lỗi **off-axis** (ngoài trục xám): đẩy quá tay chroma ở vùng magenta/blue/green/da-đỏ, làm dịch sắc phấn nền và son môi.
- **Nguyên tắc rút ra:** Trục xám sạch không đảm bảo an toàn màu thương mại. Đánh giá màu chân dung phải kiểm tra quan hệ màu trong cùng khung (`môi–da`, `má hồng–da`, `da–váy trắng`, `mặt–cổ`) thay vì chỉ nhìn biểu đồ trục xám hay 1–2 cảnh nắng đẹp.

### Bài Học 3 — Lỗi Kế Thừa XMP Trong Lightroom Classic
- **Sự cố:** Từng có kết luận trung gian sai rằng *"Lightroom không áp thanh trượt Amount"*. Phép đo đối chiếu cuối ngày 29/12 chứng minh nguyên nhân thực sự là **workflow kế thừa XMP lần đầu lúc import**: Lightroom giữ tên profile trên UI nhưng làm rơi hoàn toàn Look (chỉ còn base) và khóa (disable) thanh `Amount`. Khi chọn trực tiếp profile trong Lightroom thì kết quả khớp ACR; đồng thời bản `_75` ở Amount 100 đã là 75% (kéo thêm 75% sẽ gây giảm kép xuống `~56.25%`).
- **Nguyên tắc rút ra:** Không tin trạng thái kế thừa XMP sau import mới nếu slider `Amount` bị mờ; luôn chọn lại profile trực tiếp và tuân thủ nghiêm nguyên tắc **zero double attenuation**.

### Bài Học 4 — Toàn Vẹn Snapshot LUT (Chống TOCTOU Khi Nạp `.cube`)
- **Sự cố:** Nếu quá trình kiểm tra kích thước/cú pháp `.cube` đọc file một lần rồi bộ parser đọc lại file lần thứ hai từ đĩa, tệp có thể bị thay đổi giữa hai lần đọc (Time-of-Check to Time-of-Use — TOCTOU) hoặc làm hỏng trạng thái Look đang hoạt động.
- **Nguyên tắc rút ra:** Đọc toàn bộ tệp `.cube` vào **một bản snapshot byte bất biến duy nhất** trong bộ nhớ (kèm kiểm soát giới hạn kích thước trước khi nạp), xác thực `17/32/33/65` + `NaN`/`Inf` trên chính snapshot đó, và giữ nguyên Look cũ nếu bất kỳ bước kiểm tra nào thất bại (`test_iii2_single_immutable_snapshot_toctou_and_size_guards`).

### Bài Học 5 — Lỗi Ghi Đồng Thời `B7` (`ShotStore.set_protect` Lost-Update → Win32 File-ID + CAS SHA-256)
- **Sự cố:** Ở RC2.1, `portable_lock.py` đã có hàm kiểm tra khóa nhưng các đường ghi tích hợp (`ShotStore.set_protect`, `SafeExporter`, `integrated.py`) lại không gọi trước `os.replace()`. Khi P1 dừng giữa chừng, tệp `.store.lock` bị rotate/thay thế, P2 kịp ghi `protect=False, epoch=1`, P1 chạy tiếp vẫn ghi đè thành `protect=True, epoch=1` gây **lost update / split-brain**.
- **Cách khắc phục & bài học:** Bắt buộc kết hợp **2 lớp bảo vệ ngay trước mọi `os.replace()`**: (1) kiểm tra định danh tệp khóa thật cấp hệ điều hành (Win32 `GetFileInformationByHandle` theo `dwVolumeSerialNumber` + `nFileIndex` / POSIX inode) phát hiện `LockLostError`; và (2) kiểm tra **CAS SHA-256** của tệp đích trên đĩa phát hiện `ConcurrentWriteError`, đồng thời cô lập tệp tạm vào quarantine (**zero unlink**). *(Ghi nhận trung thực: vẫn tồn tại cửa sổ TOCTOU cực hẹp mức Low `H-3` giữa lệnh kiểm tra và `os.replace()`.)*

### Bài Học 6 — Toàn Vẹn Đóng Gói `A16` (Chuẩn Hóa LF + `CANDIDATE_APPLIED_MANIFEST.json`)
- **Sự cố:** Gói ZIP RC2 đóng gói trực tiếp từ checkout Windows MinGit (`autocrlf`) biến toàn bộ tệp nguồn sang CRLF trong khi golden S8 băm theo LF, cộng thêm 5 tệp vá `portable_lock` chưa khai báo nguồn gốc — khiến `build_applied_inventory()` trên ZIP giải nén sạch báo `reconciled=False`, `53/53 modified`.
- **Nguyên tắc rút ra:** Tuyệt đối không sửa golden manifest bất biến; chuẩn hóa bắt buộc **100% LF (`0` CRLF drift)** cho cây đóng gói và tách rõ nguồn gốc các bản vá có chủ đích trong `CANDIDATE_APPLIED_MANIFEST.json`, luôn chạy tự kiểm thử trên thư mục giải nén sạch (Clean-ZIP self-test) trước khi bàn giao.

### Bài Học 7 — Phê Duyệt Patch Độc Lập (5-File Allowlist vs Manifest Tự Ký)
- **Sự cố:** Ở RC2.1, `CANDIDATE_APPLIED_MANIFEST.json` tự ký bằng chính `manifest_sha256` của nó: nếu ai đó sửa file thứ 6 rồi tự khai vào `intentional_patches` và tính lại `manifest_sha256`, bộ kiểm định cũ vẫn trả `reconciled=True`.
- **Cách khắc phục & bài học:** Tách chính sách phê duyệt ra tệp độc lập `AUTHORIZED_PATCH_POLICY.json` kết hợp allowlist cứng 5 tệp trong `patch_authorization.py` (chặn tuyệt đối file thứ 6, sai hash hoặc khóa trùng lặp — `7/7 PASS`). Đồng thời ghi nhận biên giới tự neo (`H-4`): khi bàn giao, bắt buộc **ghim ngoài (external pin)** mã băm SHA-256 của cả gói ZIP và tệp policy.

### Bài Học 8 — Phân Biệt Engine RAM vs Total Process Working Set (`4w × 32r` & Đỉnh Validation)
- **Sự cố:** Nhầm lẫn giữa bộ nhớ riêng của bộ xử lý ảnh (tracemalloc / engine array) với **Total Process Working Set trên Windows** dễ dẫn đến đánh giá sai biên độ RAM hoặc suy diễn sang phần cứng máy ảnh. Thực nghiệm RC2 cho thấy cấu hình `4 workers × 64 rows` đẩy Peak Working Set lên `632.52–634.96 MB`, trong khi tối ưu xuống **`4 workers × 32 rows`** giảm Peak Working Set xuống **`504.21–504.75 MB`** và thậm chí rút ngắn thời gian render (`3510.75 ms` vs `4069.70 ms`, `MAE = 0.0`), còn toàn chuỗi E2E Stage 14 (kèm đọc/giải mã/mã hóa/kiểm định) có thể chạm đỉnh `743.14 MB` Working Set trên Windows.
- **Nguyên tắc rút ra:** Luôn đo và báo cáo tách bạch từng tầng (14 stages), ghi rõ nhãn `Windows-only RSS/PeakWSet (!= BIONZ X RAM)`, và không bao giờ dùng số liệu RAM Windows làm bằng chứng vừa bộ nhớ RTOS của máy ảnh.

### Bài Học 9 — Tách Bạch Tuyệt Đối `Offline Simulator Verified` vs `Real Camera Body Verified (0/18)`
- **Sự cố tiềm ẩn:** Khi bộ test PC đạt `76/76 PASS`, ảnh chụp màn hình LCD Simulator đẹp mắt và video walkthrough mượt mà, rất dễ phát sinh ảo giác rằng sản phẩm đã "gần chạy được trên máy ảnh thật".
- **Nguyên tắc rút ra (Bất biến tối cao):** Mọi kết quả trên PC (`PASS_OFFLINE`, `35/35 Harness v2`, `76/76 pytest`) **chỉ chứng minh hợp đồng phần mềm, thuật toán màu và thiết kế UX ở tầng ngoại tuyến**. Trên phần cứng Sony ILCE-7C thật, tỷ lệ xác minh hiện tại là **`0 / 18` (`BODY VERIFIED = 0/18`)**, `isp_sync_gate = 0`, `GATE-02 = NO-GO`, và tuyệt đối không được phép thử nghiệm trên thân máy kiếm sống duy nhất của chủ dự án.

---

## 3. Giới Hạn Chưa Được Giải Quyết (Unresolved Limits)
1. **Phần cứng thật (`0/18`):** Toàn bộ 7 điều kiện mở lại nhánh firmware (`C1–C7`: ảnh FW sạch, giải PA động đa thân máy, đồng bộ ISP chụp tĩnh, cứu máy `KEY_POWER_OFF`/soft-brick, giấy phép thương mại sạch, thân máy test dự phòng riêng, và nghiệm thu `Gate A–F`) vẫn đang ở trạng thái **`MISSING / BLOCKED`**.
2. **Chữ ký phê duyệt chủ sở hữu (`GATE-02 = NO-GO`):** Chưa có `OWNER_SIGN_OFF` thật của William gắn đúng checkpoint SHA và manifest SHA-256.
3. **Màu thương mại thế hệ mới (`v6A/B/C` & Adobe Gate D):** Chưa có bản thắng v6 thay thế v5; bộ chấm mù `A–I` chưa được chủ dự án chấm trực tiếp; đo ROI ngữ nghĩa trên ảnh xuất từ Adobe thật chưa hoàn tất.
4. **4 điểm tồn đọng mức Low từ nghiệm thu độc lập (`H-1..H-4`):** Provenance commit↔ZIP không tự kiểm chứng được nếu thiếu `.git` ngoài (`H-1`), một số hash cũ trong danh mục phụ thuộc preflight do chuẩn hóa LF (`H-2`), cửa sổ TOCTOU cực hẹp trước `os.replace()` (`H-3`), và yêu cầu ghim hash ngoài cho `AUTHORIZED_PATCH_POLICY.json` (`H-4`).
