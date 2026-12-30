# MASTER DELIVERY REPORT — PHASE 17D & PHASE 18 (`HOANG CREATIVE LOOK`)

- Generated (UTC): `2026-12-21T15:35:00Z`
- Branch: `feat/phase17d-18-product-readiness`
- Preserved Checkpoints:
  - **Phase 15:** `8c48f4fce8e63e769a3797b3686a270318133aba`
  - **Phase 16 FIX3:** `18797d05a809f0f6f34d6eca06127dda22591235`
  - **Phase 17D/18 local commit:** `00d0bca988560db9eb87ec5f0796407f85229eaa`
- Freeze & Governance Status:
  - **`frozen/` SHA-256:** **`13/13` INTACT**
  - **`COLOR DESIGN FREEZE:`** `ACTIVE`
  - **`FIRMWARE ENGINEERING:`** `FROZEN`
  - **`REAL CAMERA DEPLOYMENT:`** `NO-GO`
  - **`isp_sync_gate = 0`** *(locked fail-closed)*
  - **`Section IX — Adobe Camera Raw (ACR):`** `DEFERRED` *(Photoshop & Muse busy on <UNRELATED_SESSION>)*

---

## Trả lời 8 Câu Hỏi Bắt Buộc (Section XII)

### 1. William hiện đã sử dụng được những chức năng nào?
100% an toàn trên Windows PC, không chạm tới firmware máy ảnh hay dữ liệu gốc:
1. **Ứng dụng desktop `HOANG CREATIVE LOOK` v1.0.0 (`01_APPLICATION\`):**
   - Giao diện tối trung tính tiếng Việt, chạy 100% offline (không tài khoản, không cloud, không quảng cáo).
   - 3 Look tích hợp sẵn không cộng dồn: `STOCK` (gốc sạch), `HOANG CLEAR` (mặc định **`75%`**, khớp đồng bộ mục tiêu Phase 17D), `HOANG FL Soft Film` (mặc định `100%`, mô phỏng phim mềm JPEG).
   - Ghi nhớ cường độ riêng từng Look (`Remembered Amount per Look`) và đặt lại riêng từng Look (`Reset per Look`).
   - Nhập & kiểm định LUT `.cube` tuỳ chỉnh (`17³`, `33³`, `65³`, miền `[0..1]`), quản lý danh sách Look tách biệt khỏi tài sản đóng băng.
   - So sánh trực quan thời gian thực: Đơn / Split A-B (kéo đường chia) / Song song A-B, giữ phím `Space` xem ảnh gốc, Zoom `100%` (1:1 pixel), Pan, xem nhanh JPEG nhúng của Sony `.ARW` (read-only kèm thanh cảnh báo vàng trung thực).
   - Xuất ảnh đơn & hàng loạt không ghi đè (atomic write): **JPEG Q95 4:4:4** (giữ EXIF cho JPEG 8-bit & ICC sRGB) và **PNG lossless** (giữ nguyên **16-bit** nếu nguồn là PNG 16-bit).
   - Lưu cấu hình bền vững + tự khôi phục sạch nếu file cấu hình hỏng; khởi chạy 1-click (`HOANG_CREATIVE_LOOK.vbs`) và gỡ bỏ sạch (`Uninstall_Clean.ps1`).
   - Đã kiểm chứng tự động ở commit `00d0bca9`: **`7 passed`** app tests + **`32 passed`** Phase 16 engine tests (`exit 0`, `lut_disk_read_count = 2`).
2. **Bộ 2 Profile Lightroom Classic `15.4.1` (`02_LIGHTROOM_PROFILES\`, nhóm `HOANG Creative Look`):**
   - **`HOANG CLEAR v5.1`**: mặc định `Amount 100%` khớp **bit-exact** `v5 @ 75%` trên cả 8/8 cảnh `S01–S08` (`MAE = 0.0`, `ΔE00 = 0.0`) nhờ thuộc tính gốc Adobe `crs:RGBTableAmount="0.75"`; kéo `133%` khớp bit-exact `v5 @ 100%` (`MAE = 0.0`). Copy/Paste, Batch Sync, Reset, Save Metadata (`232,364 B`) & `addPhoto()` reimport đều `MAE = 0.0`.
   - **`HOANG FL-inspired Soft Film`**: tạo trực tiếp từ cube đóng băng Phase 14 (không chỉnh màu, giữ nhãn **FL-inspired**, không tuyên bố giống Sony FL chính hãng); verified 8/8 cảnh (`ΔE00 vs Camera Portrait = 1.560–6.911`), da sáng `+2.25..+3.76 L*` trên 12 ROI, trời cyan-aqua, `S06` unmasked clip `97.80% → 78.64%`, Amount `0–200%` mượt, Save Metadata (`227,584 B`) & reopen `MAE = 0.0`.
   - Có sẵn bộ cài/gỡ 1-click (`INSTALL_PROFILES.ps1`, `ROLLBACK_PROFILES.ps1`), giữ an toàn `v5` mặc định cho 4 ảnh catalog cũ (`DSC09705`, `DSC00341`, `DSC00788`, `DSC00412`) và giữ nguyên `15/15` preset cá nhân.

### 2. Những chức năng nào có mã nhưng chưa kiểm chứng?
- **`UNINSTALL_CLEAR_v5_Lightroom_ACR.ps1`** (gói cũ v1.0, đã kiểm cú pháp nhưng chưa chạy gỡ live trên `%APPDATA%`; bản mới `ROLLBACK_PROFILES.ps1` đã có kiểm tra SHA-256).
- **Sidecar `v5` Case B (trên máy tính sạch chưa cài profile và chưa có cache chỉ mục Adobe):** SQLite catalog chính không nhúng trực tiếp bảng màu trong bản ghi phát triển (`4` ảnh cũ). Trên cùng máy này khi tạm giấu file `v5`, ảnh vẫn xuất `MAE = 0.0` do cache sẵn có, nhưng **chưa** kiểm chứng trên máy sạch khác.
- **Một số tính năng engine PC mức thấp/phụ trợ:** chưa chạy soak test hàng trăm ảnh 24 MP song song trong thời gian dài (mới kiểm thử ổn định `10,500` lần chuyển trên 256–512 px và batch smoke).
- **Đồng bộ `supports_raw_xmp` cho `fl_v5`:** trong `tools/hoang_dual_look_engine.py`, cờ `fl_v5.supports_raw_xmp` vẫn là `False` (chưa cập nhật vì ranh giới phạm vi ghi).
- **Code plugin thử nghiệm `EXC1` (`film_sim_template.c`) & `.mod` cách ly `a7c_203`:** mới qua mô phỏng Unicorn offline (`0` kiểm thử phần cứng, `isp_sync_gate = 0`).

### 3. Những chức năng nào mới chỉ có tài liệu?
Theo `FEATURE_MATRIX.md` (`DOCUMENTATION_ONLY`, cộng thêm tài liệu quy trình):
- `C04`: Chính sách `Differential RAW` trên thân máy ảnh (chưa chứng minh firmware tách bạch tuyệt đối metadata `.ARW` của `FL`).
- `C05`: Đồng nhất màu Playback trên LCD/EVF máy ảnh.
- `C13`: Giao thức chụp đối chứng Stock `Standard 0/0/0 + DRO=OFF` (Phase E).
- `C14g`: Công thức Picture Profile `PP8`/`PP9` và Creative Style gốc Sony (0 mod, chưa xác nhận kết quả test 5 phút thực tế trên thân máy).

### 4. Những chức năng nào thực sự chạy được trên `ILCE-7C FW 2.03`?
- **Phần mềm tùy biến của dự án:** **`0` chức năng đạt `VERIFIED_CAMERA`.** (Không có bất kỳ deploy/test nào trên thân máy thật.)
- **Tính năng gốc chính hãng Sony (Factory GO, 100% an toàn):** toàn bộ `Creative Style` (`Standard`, `Portrait`, …), `PP1–PP10`, `Setting Effect ON`, và ghi `RAW + JPEG` nguyên bản đều hoạt động ổn định làm nền tảng trước khi hậu kỳ bằng PC app / Lightroom.
- **Ghi nhận cộng đồng tham chiếu (không xác minh độc lập trong kho cục bộ):** `AlphaPrism E0846` ghi nhận `mlv2` + `MenuTouchFull.mod` + 8 mod phụ tải RAM-only trên `FW 2.03`, nhưng **`FilmSimulations.mod` bị lỗi USB `SET_FILE2` (`0x1000001c`)**. Các repo `waisiwei17` (chỉ `FW 2.00`, PolyForm NC) và `ABayCine` (`-EBADF`, `0%` màu trên `FW 2.03`, lỗi bản quyền) **không sử dụng được**.

### 5. Những chức năng nào còn bị chặn và vì sao?
1. **Adobe Camera Raw (ACR) live check (Section IX):** **`DEFERRED`** — `Photoshop PID 28560` đang mở file chưa lưu `<UNRELATED_SESSION.psd>` và `Muse.Root PID 13488` đang chạy <UNRELATED_SESSION> (tuân thủ bất biến an toàn không chạm Photoshop/Muse).
2. **Toàn bộ chức năng màu & UX chạy trên thân máy `ILCE-7C FW 2.03` (`C01–C03`, `C06`, `C14h` và các tiện ích `C07–C12`):**
   - `FIRMWARE ENGINEERING: FROZEN`, `REAL CAMERA DEPLOYMENT: NO-GO`, `isp_sync_gate = 0`.
   - Mâu thuẫn hồ sơ lịch sử `FW 2.00` vs mục tiêu `FW 2.03`; thiếu biên nhận Still `FW 2.03` lưu cục bộ.
   - `LCC1` còn 2 mục mở (`BIONZ_CC_CH_COEF8` / `BIONZ_CC_CH_LUT3D`); không có `ISP ACK` userspace cho Still.
   - **`0` công cụ cứu soft-brick đã xác minh cho `ILCE-7C`**; chưa có thân máy test dự phòng; chưa hoàn tất `Gate A–F`.
   - `AF frame in playback`, `Trash button protection`, `Independent LCD calibration` thiếu API/tài liệu `ILCE-7C FW 2.03`.
   - Rào cản bản quyền: loại bỏ hoàn toàn mã `PolyForm Noncommercial 1.0.0` và `GPL` thiếu mã nguồn.

### 6. Có bao nhiêu lỗi P0/P1 còn tồn tại?
- **P0 còn mở (`2` nhóm lớn, không có lỗi crash app PC):**
  1. **`BLK-PC-01` (P0 — Verification Deferred):** Chưa chạy kiểm chứng live **ACR** trong Photoshop (đang `DEFERRED`).
  2. **`BLK-CAM-01..04` (P0 — Camera Hardware Hard Blockers):** `4` nhóm cổng chặn cứng đối với việc triển khai lên thân máy thật `ILCE-7C FW 2.03` (FW/PA map, đồng bộ ISP Still & `isp_sync_gate=0`, `0` soft-brick recovery, thiếu thân máy test + rào cản bản quyền `Gate F`).
- **P1 còn mở (`3` hạng mục bảo trì/dữ liệu):**
  1. Kiểm chứng **sidecar `v5` Case B** trên máy tính sạch không có file profile & không có cache Adobe (đã giảm thiểu bằng việc giữ mặc định file `v5` trong `INSTALL_PROFILES.ps1`).
  2. Đồng bộ cờ `fl_v5.supports_raw_xmp` trong `tools/hoang_dual_look_engine.py` nếu muốn thống nhất chính sách với file `HOANG_FL_v5_SoftFilm_RAW.xmp` mới của Phase 17D.
  3. Bổ sung bộ ảnh chuẩn `Standard 0/0/0 DRO=OFF` (Phase E), ảnh tungsten/LED, chân dung ISO cao và duyệt thị giác cuối của chủ dự án trên ảnh chứng minh `03_TEST_EVIDENCE\phase17d_profiles_visual_proof.jpg`.
- *(Lưu ý: Các lỗi P0/P1 cũ của Phase 16 — `atomic write`, `EXIF stripping`, `remembered/reset per-look`, `settings persistence` — **đã được khắc phục** trong commit `00d0bca9`.)*

### 7. File nào cần gửi Codex kiểm toán?
Gửi duy nhất tệp nén sạch, không chứa ảnh, không chứa RAW, không chứa `.cube`/`.xmp`/`.mod`, không lộ đường dẫn riêng tư hay hệ số LUT:
- **`07_CODEX_AUDIT\CODEX_AUDIT_CLEAN_PACK_PHASE17D_18.zip`**
  *(Kèm toàn bộ checksum từng mục trong `audit_manifest_17d_18.json` bên trong ZIP; đã quét tự động `0` định dạng cấm và `0` token cấm.)*

### 8. Cách khởi chạy và sử dụng sản phẩm ngay
1. **Chạy app PC `HOANG CREATIVE LOOK` v1.0:**
   - Mở thư mục `work\HOANG_CREATIVE_LOOK_NEXT\01_APPLICATION\`
   - Nhấp đúp **`HOANG_CREATIVE_LOOK.vbs`** (hoặc chạy `Create_Desktop_Shortcut.ps1` để tạo biểu tượng Desktop; dùng `Run_HOANG_CREATIVE_LOOK.bat` nếu cần xem console chẩn đoán).
   - Chọn **Mở ảnh / Mở thư mục** (`Ctrl+O` / `Ctrl+Shift+O`) → chọn `STOCK` / `HOANG CLEAR` (mặc định `75%`) / `HOANG FL Soft Film` (`100%`) hoặc `+ Nhập LUT .cube` → so sánh `1`/`2`/`3`, giữ `Space`, `Ctrl+1` (100%) → xuất ảnh `Ctrl+E`.
   - Gỡ bỏ sạch: chạy `Uninstall_Clean.ps1` (thêm `-RemoveSettings` nếu muốn xoá luôn cấu hình).
2. **Cài bộ 2 profile Lightroom Classic (`HOANG CLEAR v5.1` + `HOANG FL-inspired Soft Film`):**
   - Đóng Lightroom Classic.
   - Mở PowerShell tại `work\HOANG_CREATIVE_LOOK_NEXT\02_LIGHTROOM_PROFILES\` và chạy:
     `powershell -ExecutionPolicy Bypass -File ".\INSTALL_PROFILES.ps1"`
   - Mở lại Lightroom Classic → tìm nhóm **`HOANG Creative Look`** (mặc định giữ file `v5` để bảo toàn 4 ảnh catalog cũ; chỉ truyền `-ArchiveV5` nếu đã xác minh máy mới/cache).
   - Phục hồi bất cứ lúc nào bằng **`ROLLBACK_PROFILES.ps1`**.
