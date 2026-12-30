# PHASE 17D & 18 DELTA ADDENDUM (`FEATURE_MATRIX.md` Baseline `61` → Post-17D/18)

> **Lưu ý:** Tài liệu này là bản bổ sung (delta) đi kèm nguyên bản `FEATURE_MATRIX.md` (không sửa đổi hồ sơ nền Phase 1–17C của Agent A).
> - **Mốc nền trước Phase 17D/18:** `18797d05a809f0f6f34d6eca06127dda22591235` (`VERIFIED_PC = 30`, `VERIFIED_CAMERA = 0`).
> - **Mốc sau Phase 17D/18:** commit cục bộ `00d0bca988560db9eb87ec5f0796407f85229eaa` trên nhánh `feat/phase17d-18-product-readiness` · `frozen/` **`13/13`** SHA-256 nguyên vẹn · `FIRMWARE ENGINEERING: FROZEN` · `REAL CAMERA DEPLOYMENT: NO-GO` · `isp_sync_gate = 0`.

## 1. Hạng mục nâng cấp lên `VERIFIED_PC` ở Phase 17D (Color Pipeline & Lightroom Classic `15.4.1`)

| Mã / Nhóm | Trước (Phase 17C) | Sau (Phase 17D) | Trạng thái mới | Bằng chứng xác minh |
| :--- | :--- | :--- | :---: | :--- |
| **`A02` / `A05` — `HOANG CLEAR v5.1`** | Chỉ có `v5` mặc định 100% (da sáng hơi hồng ở `S01/S03/S07`). | Thêm `HOANG_CLEAR_v5_1_Commercial_RAWMatch.xmp` (nhóm `HOANG Creative Look`, UUID mới `7D7FBAEAD7F1581D845F05A5F0E9BEA2`), dùng thuộc tính gốc Adobe `crs:RGBTableAmount="0.75"` — giữ nguyên `v5` cho 4 ảnh catalog cũ. | `VERIFIED_PC` | Trên cả 8/8 cảnh `S01–S08`: `v5.1 @ 100%` khớp bit-exact `v5 @ 75%` (`MAE = 0.0`, `ΔE00 = 0.0`); `133%` khớp `v5 @ 100%` (`MAE = 0.0`); Copy/Paste, Batch Sync, Reset, Save Metadata (`232,364 B`) & `addPhoto()` reimport (`MAE = 0.0`). |
| **`B02` / `B04` — Đồng bộ mục tiêu JPEG Engine** | PC JPEG Engine mặc định `100%` (lệch rõ hơn khi target là RAW `v5 @ 75%`). | Hiệu chuẩn 4 mức `75%/85%/90%/100%` trên cả 8 cảnh sau đăng ký hình học xuyên tâm 4 tham số Phase 17C, tách riêng báo cáo `12` skin ROIs và unmasked vs clean highlight clipping (`S06`). | `VERIFIED_PC` | **`75%` (`0.75`)** thắng đồng thuận 4/4 chỉ số tổng hợp & 8/8 cảnh (`full ΔE00 = 4.094`, `eqL = 2.424`, `12` skin `ΔE00 = 4.745`, `eqL = 3.477`); ứng dụng Phase 18 đã đồng bộ `DEFAULT_CLEAR_AMOUNT = 75`. |
| **`A03` — `HOANG FL-inspired Soft Film` RAW XMP** | Chỉ có LUT `33³` JPEG-ONLY (không có profile Lightroom XMP). | Xuất bản `HOANG_FL_v5_SoftFilm_RAW.xmp` (giữ nguyên nhãn **FL-inspired**, **0%** claim Sony FL chính hãng, UUID mới `B953DDD699CD50D48BCDA28A39D45B1B`) trực tiếp từ cube đóng băng Phase 14 (không chỉnh màu). | `VERIFIED_PC` *(riêng LrC XMP; `hoang_dual_look_engine.py` vẫn giữ `supports_raw_xmp=False`)* | 8/8 cảnh `ΔE00 vs Camera Portrait = 1.560–6.911`, `MAE vs v5.1 = 1.866–6.788`, da sáng `+2.25..+3.76 L*` trên 12 ROI, trời cyan-aqua, `S06` unmasked clip `97.80% → 78.64%`, Amount `0–200%` mượt, Save Metadata (`227,584 B`) & reopen (`MAE = 0.0`). |
| **`A13` / `D11` — Cài đặt & Rollback profile** | Chưa chạy end-to-end bộ cài/gỡ cô lập kèm backup v5. | `INSTALL_PROFILES.ps1` (mặc định giữ an toàn `v5` cho 4 ảnh cũ, tùy chọn `-ArchiveV5`) + `ROLLBACK_PROFILES.ps1` + `06_BACKUP_ROLLBACK\` + `PROFILES_SHA256SUMS.txt`. | `VERIFIED_PC` *(syntax & hash verified; không tự sửa `%APPDATA%` vĩnh viễn)* | `BACKUP_RESTORE_MANIFEST.json` xác nhận `15/15` preset cá nhân, `v5`, `Lightroom Catalog.lrcat` và `Startup Preferences.agprefs` nguyên vẹn bit-exact. |

## 2. Hạng mục nâng cấp lên `VERIFIED_PC` ở Phase 18 (`HOANG CREATIVE LOOK` v1.0.0 Desktop App)

| Mã | Tên chức năng | Trước (Phase 17C) | Sau (Phase 18 · commit `00d0bca9`) | Trạng thái mới |
| :--- | :--- | :---: | :--- | :---: |
| **`A06`** | Ghi nhớ thông số riêng từng Look | `NOT_IMPLEMENTED` | Remembered Amount độc lập per-Look (`CLEAR` mặc định `75%`, `FL` mặc định `100%`, custom `.cube`), lưu bền vững. | `VERIFIED_PC` |
| **`A07`** | Reset thông số từng Look | `NOT_IMPLEMENTED` | Reset per-Look về mặc định không ảnh hưởng Look còn lại. | `VERIFIED_PC` |
| **`A08` / `A09`** | Nhập & kiểm định LUT `.cube` tuỳ chỉnh | `VERIFIED_PC` (CLI) → nâng UI | Import `.cube` `17³`/`33³`/`65³` miền `[0..1]`, validate trước khi nạp, sao chép an toàn vào `%LOCALAPPDATA%\HOANG_Creative_Look\custom_luts\`. | `VERIFIED_PC` |
| **`A10`** | Quản lý danh sách Look | `NOT_IMPLEMENTED` | Look list manager trong GUI (tách biệt Look đóng băng vs Look tuỳ chỉnh của người dùng). | `VERIFIED_PC` |
| **`A11` / `A14`** | Xem & so sánh tương tác | `PROTOTYPE` (HTML tĩnh) | Chế độ Đơn / Split A-B (kéo đường chia) / Song song A-B, giữ `Space` xem Before/After, Zoom `100%` (1:1 pixel), Pan, thẻ chọn Look. | `VERIFIED_PC` |
| **`B02` / `B06` / `B14`** | Xuất đơn & hàng loạt kèm EXIF & PNG16 | `IMPLEMENTED_UNVERIFIED` (`B06` mất EXIF) | Single & Batch Export không ghi đè (atomic write), **JPEG Q95 4:4:4 giữ EXIF & ICC sRGB**, **PNG lossless bảo toàn 16-bit**, `lut_disk_read_count = 2`. | `VERIFIED_PC` |
| **`B05`** | Xem trước `.ARW` read-only trung thực | Chưa có trong app PC | Đọc chỉ xem (read-only) JPEG nhúng của Sony `.ARW` kèm thanh cảnh báo vàng rõ ràng *(không phải giải mã RAW Lightroom)*; giữ nguyên byte `.ARW`. | `VERIFIED_PC` |
| **`D09` / `D07`** | Lưu cấu hình & tự phục hồi | `NOT_IMPLEMENTED` | Settings persistence JSON bền vững + tự phát hiện & khôi phục sạch khi file cấu hình hỏng. | `VERIFIED_PC` |
| **`D11` / UX** | Khởi chạy 1-click & gỡ sạch Windows | Chỉ có `.bat` CLI | `HOANG_CREATIVE_LOOK.vbs`, `Run_HOANG_CREATIVE_LOOK.bat`, `Create_Desktop_Shortcut.ps1`, `Uninstall_Clean.ps1` (tuỳ chọn `-RemoveSettings`). | `VERIFIED_PC` |

*Bằng chứng kiểm thử Phase 18 (`00d0bca9`):* `tests/test_hoang_creative_look_app.py` **`7 passed`** + Phase 16 engine tests **`32 passed`** (`exit 0`); ảnh chụp giao diện thực tế `03_TEST_EVIDENCE/app_gui_screenshot_split.png` và `03_TEST_EVIDENCE/app_gui_screenshot_fl.png`.

## 3. Hạng mục P0 / P1 còn tồn tại (Blocker thật sự)

- **P0 — `ACR` (`BLK-PC-01`, Section IX):** **`DEFERRED`** — `Photoshop PID 28560` đang giữ file chưa lưu `<UNRELATED_SESSION.psd>` và `Muse.Root PID 13488` đang chạy <UNRELATED_SESSION>; sẽ kiểm thử live ACR (`Amount`, TIFF 16-bit, khớp pixel với LrC) khi Photoshop rảnh.
- **P0 — Camera Hardware `ILCE-7C FW 2.03` (`BLK-CAM-01..04`):** `VERIFIED_CAMERA = 0`, `FIRMWARE ENGINEERING: FROZEN`, `REAL CAMERA DEPLOYMENT: NO-GO`, `isp_sync_gate = 0` (thiếu biên nhận Still FW 2.03 lưu cục bộ, `LCC1` `coef8`/`lut3d_hw`, đồng bộ ISP Still, `0` công cụ cứu soft-brick `ILCE-7C`, chưa có thân máy test riêng, loại bỏ mã PolyForm NC / GPL thiếu nguồn).
- **P1 — Đồng bộ chính sách `hoang_dual_look_engine.py`:** `fl_v5.supports_raw_xmp` hiện vẫn là `False` (chưa sửa trong Phase 17D do giới hạn phạm vi ghi file; chỉ bật nếu chủ dự án muốn hợp thức hóa XMP FL-inspired trong engine PC).
- **P1 — Dữ liệu hiệu chuẩn & Sidecar Case B (`BLK-PC-02 / BLK-PC-05`):** Cần xác minh sidecar `v5` trên máy sạch chưa từng có cache chỉ mục Adobe (`Case B`) và chụp bổ sung 6–8 cặp Stock `Standard 0/0/0 DRO=OFF` cùng cảnh đèn tungsten/chân dung ISO cao.
