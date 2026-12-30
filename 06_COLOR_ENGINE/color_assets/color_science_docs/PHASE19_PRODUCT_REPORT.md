# Phase 19 — Báo Cáo Hoàn Thiện Sản Phẩm `HOANG CREATIVE LOOK`

> **CỔNG QUẢN TRỊ & AN TOÀN BẮT BUỘC**
> - **`COLOR DESIGN FREEZE: ACTIVE`** *(không nghiên cứu màu mới, không tạo biến thể `v5.2`/`v6`)*
> - **`FIRMWARE ENGINEERING: FROZEN`**
> - **`REAL CAMERA DEPLOYMENT: NO-GO`**
> - **`isp_sync_gate = 0`** *(fail-closed)*

---

## Tổng Quan Trạng Thái Các Hạng Mục

| Hạng mục | Chủ sở hữu | Trạng thái | Tóm tắt bằng chứng cốt lõi |
| :--- | :--- | :---: | :--- |
| **Section I** — Hai look chính thức & toàn vẹn niêm phong | Baseline đóng băng | **PASS** | `HOANG CLEAR v5.1` (LR `100%` == `v5 @ 75%`, JPEG Engine `75%`); `HOANG FL-inspired Soft Film` (`100%`); `STOCK` tham chiếu; `0` double-attenuation; `13/13` `FREEZE_SHA256SUMS.txt` & `23/23` `PHASE16_SHA256SUMS.txt` nguyên vẹn. |
| **Section III** — Hardening ứng dụng PC & kiểm thử thực tế | Agent A | **PASS** | Commit `af1e98d` (`af1e98d8`); sửa `5` lỗi thực tế (`BUG-P19-01..05`); `52/52` pytest `exit code 0`; `17/17` tệp `.cube` lỗi bị từ chối tiếng Việt rõ ràng; hủy batch giữa chừng `0` file tạm; RAM giữ lại `5.55 MiB` sau `32` lần đổi look; PNG `16-bit` bảo toàn; Unicode tiếng Việt + chống ghi đè + `.ARW` read-only embedded preview đạt chuẩn. |
| **Section IV** — Kiểm chứng trực tiếp Adobe Camera Raw (ACR) | Live Host Gate | **BLOCKED / DEFERRED** | `Photoshop PID 4792` (đang mở tệp PSD chưa lưu của phiên làm việc khác) + `Muse.Root PID 13488` hoạt động liên tục; **`0` tương tác** với Photoshop/Muse. |
| **Section V** — Đối chiếu cuối 5 chiều `A–E` (`S01`–`S08`) | Agent B | **PASS** | `B vs C` (`CLEAR RAW v5.1 100%` vs `CLEAR JPEG 75%`): mean `ΔE00 = 4.1165`, `eqL = 2.4444`; `D vs E` (`FL RAW LR 100%` vs `FL JPEG Engine 100%`): mean `ΔE00 = 3.3881`, `eqL = 2.2576`; `95/95` ô crop `1:1` PNG bit-exact (`max_abs_diff = 0`); `22/22` ảnh tạo mới nhúng đúng `3,144 B` ICC `sRGB IEC61966-2.1`. |
| **Section VI** — Ma trận sẵn sàng `ILCE-7C FW 2.03` (18 mục) | Agent B | **PASS** | `Camera FW 2.03`: `COMMUNITY_EVIDENCE=8`, `UNVERIFIED=7`, `BLOCKED=2`, `NO-GO=1`, **`VERIFIED_CAMERA=0`**; `PC Status`: `VERIFIED_PC=11`, `UNVERIFIED=7`. |
| **Section VIII** — Hợp nhất sản phẩm, Git & dọn tệp tạm | Đóng gói cuối | **PASS** | `HOANG_CREATIVE_LOOK_NEXT/` hợp nhất; `5` mốc Git bảo toàn; dọn đúng `6` thư mục tạm (`204` tệp, `125,982,855` bytes = **`120.15 MB`**); không chạm backup, preset, rollback, ảnh gốc hay ZIP cũ. |

---

## Chi Tiết Kỹ Thuật Từng Phần

### Section I — Hai Look Đóng Băng & Không Suy Giảm Kép
- **`HOANG CLEAR v5.1`**: Profile Lightroom `RGBTableAmount=0.75` mặc định hiển thị `100%` khớp bit-exact `v5 @ 75%` (`MAE=0.0`, `ΔE00=0.0`); động cơ JPEG PC mặc định `75%`.
- **`HOANG FL-inspired Soft Film`**: Mặc định `100%` (giữ rõ nhãn `FL-inspired`, không tuyên bố giống Sony FL chính hãng).
- **`STOCK`**: Ảnh gốc không biến đổi (`0` diff trước mã hóa).
- Kiểm chứng không cộng dồn / suy giảm kép: `clear_75_mae_vs_blend = 0.0`, `fl_100_mae_vs_engine = 0.0`.
- Bảo toàn niêm phong: `13/13` `frozen/FREEZE_SHA256SUMS.txt` và `23/23` `PHASE16_SHA256SUMS.txt` (engine niêm phong Phase 16 không chỉnh sửa).

### Section III — PC App Hardening (`af1e98d`)
- **`5` lỗi thực tế đã vá:**
  - `BUG-P19-01` (`app/core.py`): Bắt sạch `0`-byte, `>64 MB`, binary/NUL và header thiếu/hỏng của `.cube` bằng thông báo tiếng Việt rõ ràng (không còn `IndexError` / `UnicodeDecodeError`).
  - `BUG-P19-02` (`app/core.py`): Kiểm tra `cancel_event` trước load/render/atomic write trong batch export; hủy ở mục 3 cho `2/6` hoàn tất, `0` lỗi, `0` file tạm.
  - `BUG-P19-03` (`app/canvas_view.py`): Bật crop `1:1` native tại đúng `zoom = 1.0` cho ảnh `1400 < width <= 1610` (gồm preview `.ARW 1616×1080`).
  - `BUG-P19-04` (`app/gui.py`): Chặn phím tắt `0/1/2/3/Left/Right/+/-/=` khi đang nhập liệu trong `Entry`/`Combobox`/`Text`.
  - `BUG-P19-05` (`app/gui.py`): Đóng hộp thoại batch bằng `[X]` hủy worker sạch; giữ `_pending_reset_view`; lọc kết quả render cũ theo `seq`; hủy `_slider_persist_after_id` khi đóng cửa sổ.
- **Kết quả kiểm thử:** `52/52` pytest `exit code 0` (`74.51s`); `17/17` mẫu `.cube` hỏng bị từ chối tiếng Việt; RAM giữ lại sau `32` lần đổi look (`1600×1200`): `5.55 MiB` (ảnh đơn `5.49 MiB`); JPEG Q95 `4:4:4` đặt lại EXIF Orientation về `1`, giữ IFD + ICC sRGB; PNG `16-bit` giữ nguyên độ sâu `16-bit` & CRC hợp lệ; đường dẫn Unicode tiếng Việt + chống ghi đè (`_CLEAR_75_1`) PASS; `.ARW` (`P17B_S01_DSC09705.ARW`) giữ nguyên SHA-256 trước/sau và hiển thị cảnh báo vàng read-only.

### Section IV — Adobe Camera Raw (ACR)
- **Trạng thái:** **`BLOCKED / DEFERRED`** do `Photoshop PID 4792` (tệp PSD chưa lưu của phiên làm việc khác) và `Muse.Root PID 13488` đang chạy trực tiếp. Tuân thủ bất biến an toàn: **`0` thao tác** lên Photoshop/Muse; không ghi nhận FAIL giả.

### Section V — Đối Chiếu Cuối 5 Chiều `A–E` (8 Cảnh, `29` ROI Sạch / `12` Da)
- **5 cột (`4000×6000` / `6000×4000`, EXIF-transposed, không chuẩn hóa màu):** `A` JPEG gốc Sony · `B` CLEAR v5.1 RAW LR (`100%`) · `C` CLEAR JPEG Engine (`75%`) · `D` FL từ RAW LR (`100%`) · `E` FL JPEG Engine (`100%`, sinh offline qua `HOANGDualLookEngine`).
- **Toàn ảnh (đã căn chỉnh radial 4-tham số Phase 17C, biên giao hợp lệ):**
  - `B vs C`: mean **`ΔE00 = 4.1165`**, **`eqL = 2.4444`**, `|ΔL*| = 3.5397`, `skin12 = 4.7593` (`eqL = 3.4900`). *(Lệch `+0.0227 ΔE00` so với bản Phase 17D in-memory `4.0938` do đọc lại tệp Q95 trên đĩa.)*
  - `D vs E`: mean **`ΔE00 = 3.3881`**, **`eqL = 2.2576`**, `|ΔL*| = 2.6322`, `skin12 = 3.3111` (`eqL = 2.2443`).
- **Nguyên nhân thực chứng:** Khác biệt `ACR Camera Portrait` (bỏ qua tag `DRO=Auto`) so với `Sony BIONZ X OOC` (`DRO=Auto`, `CS Portrait -1/+1/0`), khác biệt `WB Auto`, và bù méo quang học ống kính `Tamron 28-75mm F2.8 A063` (`RMSE` dịch chuyển `15.07–54.60 px` → radial `2.04–4.76 px`; `Viltrox 85mm < 0.33 px`).
- **Bằng chứng trực quan (`03_TEST_EVIDENCE\PHASE19_5WAY_COMPARISON\`):** `8` bảng `3+2` (`01_scenes\`), `6` bảng crop `1:1` PNG (`02_crops_1to1\`, `95` ô, dịch nguyên pixel, `max_abs_diff = 0`), `8` JPEG FL engine (`fl_jpeg_engine\`), `22/22` nhúng đúng `3,144 B` ICC `sRGB IEC61966-2.1`.

### Section VI — Ma Trận `ILCE-7C FW 2.03` (18 Hạng Mục)
- Tệp chính: `05_CAMERA_READINESS\PHASE19_FUNCTIONAL_READINESS_A7C_203.md` & `phase19_18_features_readiness.csv`.
- **Phân loại tách bạch (`PC Status` vs `Camera FW 2.03 Status`):**
  - `PC Status`: `VERIFIED_PC = 11`, `UNVERIFIED = 7`, `VERIFIED_CAMERA = 0`.
  - `Camera FW 2.03 Status`: `COMMUNITY_EVIDENCE = 8`, `UNVERIFIED = 7`, `BLOCKED = 2`, `NO-GO = 1`, `VERIFIED_CAMERA = 0`, `VERIFIED_PC = 0`.
- Không tồn tại công cụ cứu brick phần cứng cho `ILCE-7C`, `H01 KEY_POWER_OFF` chưa verify vật lý `FW 2.03`, `Issue #1533` (`.ARW`/EXIF WB) còn mở, chưa có thân máy dự phòng → giữ cứng **`REAL CAMERA DEPLOYMENT: NO-GO`**.

### Section VIII — Cấu Trúc Hợp Nhất, Git Checkpoints & Dọn Tệp Tạm
- **Thư mục sản phẩm thống nhất:** `work\HOANG_CREATIVE_LOOK_NEXT\` (`01_APPLICATION`, `02_LIGHTROOM_PROFILES`, `03_TEST_EVIDENCE`, `04_FEATURE_MATRIX`, `05_CAMERA_READINESS`, `06_BACKUP_ROLLBACK`, `07_CODEX_AUDIT`).
- **5 mốc Git được bảo toàn:** `8c48f4fc` · `18797d05` · `00d0bca9` · `8b1bf0ba` · `af1e98d8` (`af1e98d`).
- **Dọn tệp tạm an toàn (`temp_cleanup_manifest_phase19.json`):** Xóa đúng `6` thư mục test/IPC tạm (`204` tệp, **`125,982,855` bytes = `120.15 MB`**); `0` backup/checkpoint/preset/rollback/ảnh gốc/ZIP cũ bị đụng tới.
- **Gói kiểm toán sạch:** `07_CODEX_AUDIT\CODEX_AUDIT_CLEAN_PACK_PHASE19.zip` (chỉ văn bản/MD/CSV/JSON sạch, `audit_manifest_phase19.json` chứa SHA-256 từng mục).
