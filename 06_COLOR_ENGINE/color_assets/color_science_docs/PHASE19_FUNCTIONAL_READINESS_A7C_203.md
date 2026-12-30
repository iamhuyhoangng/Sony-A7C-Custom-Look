# Phase 19 — Ma Trận Sẵn Sàng Chức Năng Sony `ILCE-7C FW 2.03` (18 Hạng Mục)

> **CỔNG QUẢN TRỊ & AN TOÀN BẮT BUỘC**
> - **`COLOR DESIGN FREEZE: ACTIVE`** *(bảo toàn nguyên vẹn `HOANG CLEAR v5/v5.1` và `HOANG FL-inspired Soft Film`, giữ nhãn `FL-inspired`)*
> - **`FIRMWARE ENGINEERING: FROZEN`**
> - **`REAL CAMERA DEPLOYMENT: NO-GO`**
> - **`isp_sync_gate = 0`** *(fail-closed)*
> - **Phạm vi tài liệu:** Hợp nhất cô đọng từ `SONY_A7C_FW203_EVIDENCE_UPDATE_V2.md`, `ilce7c_203_18_capabilities_matrix.csv`, `community_reuse_and_license_audit.md` và cập nhật PC `phase17d_18_gap_closure.json` (commit `8b1bf0b`). **0** công cụ firmware được tải/chạy; **0** kết nối máy ảnh thật; **0** tuyên bố triển khai thành công lên thân máy.
> - **Dữ liệu CSV đồng bộ 1:1:** [`phase19_18_features_readiness.csv`](phase19_18_features_readiness.csv).

---

## 1. Thống Kê Chuẩn Hóa 6 Nhãn Trạng Thái Phase 19 (18 Hạng Mục)

Hai cột **`PC Status`** và **`Camera FW 2.03 Status`** được tách biệt tuyệt đối để **bằng chứng cộng đồng không bao giờ bị hiểu nhầm thành tính năng do dự án HOANG đã cài đặt hay kiểm chứng trên máy ảnh thật**.

| Nhãn Phase 19 | Định nghĩa ngắn | `PC Status` (Số mục) | `Camera FW 2.03 Status` (Số mục) | Các ID trên `Camera FW 2.03` |
| :--- | :--- | :---: | :---: | :--- |
| **`VERIFIED_PC`** | Dự án HOANG đã tự kiểm chứng thực nghiệm trên PC/Lightroom | **`11`** | **`0`** | — |
| **`COMMUNITY_EVIDENCE`** | Cộng đồng có báo cáo chạy thật trên `ILCE-7C FW 2.03` (có giới hạn riêng từng mục) | **`0`** | **`8`** | `01, 02, 04, 05, 09, 10, 11, 17` |
| **`VERIFIED_CAMERA`** | Dự án HOANG tự kiểm chứng trên máy ảnh thật `ILCE-7C FW 2.03` | **`0`** | **`0`** | **Không có (`0`)** |
| **`UNVERIFIED`** | Chưa đủ bằng chứng độc lập trên `FW 2.03` (hoặc ngoài phạm vi / N/A trên PC) | **`7`** | **`7`** | `03, 06, 07, 08, 12, 13, 14` |
| **`BLOCKED`** | Thiếu API/hợp đồng OSD/UI hoặc thiếu module an toàn sạch bản quyền | **`0`** | **`2`** | `15, 16` |
| **`NO-GO`** | Chặn cứng an toàn vận hành (thiếu cứu brick / thiếu thân máy dự phòng) | **`0`** | **`1`** | `18` |
| **Tổng cộng** | | **`18`** | **`18`** | `01`–`18` |

> **Cổng triển khai toàn cục (`Overall_Deploy_Gate`):** **`NO-GO` trên toàn bộ `18/18` hạng mục** khi `FIRMWARE ENGINEERING: FROZEN` và `isp_sync_gate = 0`.
> **Ghi chú PC Phase 17D/18 mới nhất (commit `8b1bf0b`):** Đã đóng đồng bộ `fl_v5.supports_raw_xmp` ở tầng ứng dụng (`app/core.py`) mà không chạm vào engine Phase 16 đã niêm phong (`13/13` `frozen/` SHA-256, `23/23` `PHASE16_SHA256SUMS.txt`, `42/42` pytest PASS `exit 0`). Kiểm chứng trực tiếp Adobe Camera Raw (ACR) vẫn **`DEFERRED`**.

---

## 2. Bảng Quyết Định 18 Hạng Mục (`PC Status` vs `Camera FW 2.03 Status`)

| ID | Chức năng | `PC Status` | `Camera FW 2.03 Status` | Điểm cốt lõi & Giới hạn thực tế (trên đúng `ILCE-7C FW 2.03`) | Bản quyền / Rủi ro |
| :-: | :--- | :---: | :---: | :--- | :--- |
| `01` | Creative Look selector | `VERIFIED_PC` | `COMMUNITY_EVIDENCE` | **PC:** Bộ chọn 3 trạng thái (`STOCK` / `CLEAR 75%` / `FL-inspired 100%`), 10,500 lần chuyển 0 lỗi. **FW 2.03:** `AlphaPrism E0888` xác nhận bộ chọn 13 look+Stock RAM-only (lockstep). `ABayCine v4.4` tự báo 18 LUT nhưng thiếu source `.ko`. | `MIT` (AlphaPrism) / `NO-GO` copy (ABayCine) |
| `02` | Film Simulation | `VERIFIED_PC` | `COMMUNITY_EVIDENCE` | **PC:** `FL-inspired Soft Film` + `CLEAR v5.1` (`8/8` cảnh LR Classic 15.4.1). **FW 2.03:** `E0888` chạy 13 look (Stills LV 6/6, PP8 LV 6/6, LCC1 `Acros C=0.000`), nhưng bypass `coef8`/`lut3d_hw` và chấm parity bằng bảng `a6400`. | `MIT` (AlphaPrism) / `NC` (waisiwei17 FW 2.00) |
| `03` | Custom Look | `VERIFIED_PC` | `UNVERIFIED` | **PC:** Nhập `.cube` `17³/33³/65³`, tách khỏi `frozen/`. **FW 2.03:** `AlphaPrism` chưa hot-import `.cube` trên thân máy; `ABayCine` tự báo `.CUBE → ZVLOOK01` (thiếu source `.ko`, 0 đo `ΔE00`); `waisiwei17 v1.0` chỉ `FW 2.00`. | `MIT` (`.bzlook`) / `NO-GO` copy (ABayCine) |
| `04` | Photo Live View | `VERIFIED_PC` | `COMMUNITY_EVIDENCE` | **PC:** Chỉ preview ảnh tĩnh (`Đơn / Split / Song song`). **FW 2.03:** `E0888 §3.1` đo trên luồng `PTP 1024×680` (M mode): `6/6 PASS` (`ISO Auto 5/6`, `ISO 32000 4/6`). **Chưa** đo màu EVF/LCD vật lý! | `MIT` (AlphaPrism) |
| `05` | JPEG chụp toàn độ phân giải | `VERIFIED_PC` | `COMMUNITY_EVIDENCE` | **PC:** Xuất Q95 4:4:4 `4000×6000`/`6000×4000` giữ EXIF 8-bit & ICC sRGB. **FW 2.03:** *Rất giới hạn!* `E0888 §5.4` kéo 14 `.JPG` tối `ISO Auto` (ảnh gốc git-ignored, chấm bảng `a6400` `avg ΔE00=4.261`), `§5.5` ISO 32000 (`7.987`). Thiếu mẫu chân dung áo trắng ISO thấp. | `MIT` (AlphaPrism) / `NO-GO` copy (ABayCine) |
| `06` | RAW preservation | `VERIFIED_PC` | `UNVERIFIED` | **PC:** Xem preview `.ARW` read-only + cảnh báo vàng; `8/8` `.ARW` giữ nguyên SHA-256. **FW 2.03:** `E0888` chỉ chứng minh truyền tải PTP; `Issue #1533` còn mở — **0** diff Bayer / black-white level / bit-depth / DR / nhiễu OFF vs ON. | `MIT` (docs) |
| `07` | EXIF và metadata | `VERIFIED_PC` | `UNVERIFIED` | **PC:** JPEG giữ EXIF & ICC; LR Save Metadata XMP `MAE=0.0`. **FW 2.03:** `Issue #1533` giữ mở `[ ]` kiểm chứng `WhiteBalance`, `WB_RGGBLevels`, `WBShiftAB_GM`, `ColorTemperature` trên `.ARW`. | `MIT` (docs) |
| `08` | Playback color | `VERIFIED_PC` | `UNVERIFIED` | **PC:** Viewer ICC `sRGB IEC61966-2.1`. **FW 2.03:** **0** phép đo `ΔE00` giữa `Live View ↔ LCD/EVF Playback ↔ OOC JPEG`; `E0888 §5.2` mới chỉ ẩn badge OSD khi vào Playback. | `MIT` (AlphaPrism) |
| `09` | Movie PP Off | `UNVERIFIED` | `COMMUNITY_EVIDENCE` | **PC:** Ngoài phạm vi (app ảnh tĩnh). **FW 2.03:** `E0888 §3.2` (`4/6` timed), `§5.3` lockstep (`stock_restore=1.352`), LCC1 `5/5` **chỉ trên Live View `1024×576`** (MP4 ghi thẻ chưa kiểm!). | `MIT` (AlphaPrism) |
| `10` | Movie PP8 | `UNVERIFIED` | `COMMUNITY_EVIDENCE` | **PC:** Ngoài phạm vi (app ảnh tĩnh). **FW 2.03:** `E0888 §3.3`/`§5.3` (`6/6`), LCC1 `5/5` (`Acros=0.000`, `stock_restore=4.265` ở plan `2026-12-09`) **chỉ Live View** (MP4 ghi thẻ chưa kiểm!). | `MIT` (AlphaPrism) |
| `11` | MenuTouchFull | `UNVERIFIED` | `COMMUNITY_EVIDENCE` | **PC:** Không áp dụng. **FW 2.03:** `E0846` xác nhận `MenuTouchFull.mod` (`3,868 B`, `MIT`) trong 1 phiên Stills/Video; cần theo dõi lỗi `UAF SIGSEGV` (`Issue #1503` ZV-E10) & xung đột `EventManager::push`. | `MIT` (AlphaPrism) / `NC` (ABayCine fork) |
| `12` | Touch Fn | `UNVERIFIED` | `UNVERIFIED` | **PC:** Không áp dụng. **FW 2.03:** Chưa có receipt riêng lưới cảm ứng 12 ô Fn (`E0889` QEMU chỉ phím cứng; `waisiwei17 v3.5.4` chỉ `FW 2.00`). | `PolyForm NC` (FW 2.00) / `GPL-3.0` |
| `13` | Touch playback | `UNVERIFIED` | `UNVERIFIED` | **PC:** Viewer chuột Zoom 100%/Pan (không phải cảm ứng máy ảnh). **FW 2.03:** Chưa có test suite vuốt/pinch/zoom/xóa trên Playback `FW 2.03`. | `GPL-3.0` / `PolyForm NC` (FW 2.00) |
| `14` | LCD calibration | `UNVERIFIED` | `UNVERIFIED` | **PC:** Theo ICC monitor (không cân LCD máy ảnh). **FW 2.03:** `ABayCine` tự ghi `ScreenCal` *"menu opens, not thoroughly tested yet"*; **0** đo colorimeter; `waisiwei17` chỉ `FW 2.00`. | `PolyForm NC` |
| `15` | Playback AF frame | `UNVERIFIED` | `BLOCKED` | **PC:** Chưa làm (khả thi clean-room đọc EXIF `0x2027`/`0x2037`). **FW 2.03:** **0** module cộng đồng; thiếu hợp đồng/API OSD Playback overlay cho `A7C FW 2.03`. | `GPL-3.0` (chỉ tham khảo tag EXIF) |
| `16` | Trash protection | `VERIFIED_PC` | `BLOCKED` | **PC:** Ghi nguyên tử, tự đổi tên `_CLEAR_75_1`, không ghi đè gốc/`.ARW`, backup SHA-256. **FW 2.03:** **0** mod chống xóa nhầm (`ABayCine` `libObj+0x13E90D0==0x100` chỉ pass-through Xóa gốc trong Playback!). | Không có mod sạch |
| `17` | Stability | `VERIFIED_PC` | `COMMUNITY_EVIDENCE` | **PC:** `10,500` lần đổi look 0 lỗi, `42/42` pytest PASS (`8b1bf0b`). **FW 2.03:** Mới chứng minh ngắn hạn (`E0846`/`E0888`/`PR #1573`). Rủi ro mở: `ABayCine` Beta, `Open Gate` treo máy, `zvc_sd.h` fallback `/dev/mmca*`, `E9317` FW 2.00, `waisiwei17 #14`. | `MIT` (AlphaPrism) / `NO-GO` copy (ABayCine) |
| `18` | Recovery readiness | `VERIFIED_PC` | `NO-GO` | **PC:** Đầy đủ `Uninstall_Clean.ps1`, `ROLLBACK_PROFILES.ps1` (SHA-256), backup `15/15` preset & catalog. **FW 2.03:** **KHÔNG có công cụ cứu brick phần cứng cho `ILCE-7C`** (cả `AlphaPrism` & `ABayCine README:135,200` xác nhận); `H01` chưa verify vật lý `FW 2.03`; không có máy dự phòng. | Thiếu flasher cứu hộ riêng cho `ILCE-7C` |

---

## 3. Đánh Giá Giá Trị Thực Tiễn Cho Nhiếp Ảnh (8 Nhóm Ưu Tiên Section VI)

| # | Nhóm ưu tiên | ID liên quan | Giá trị thực tế với buổi chụp thương mại / chân dung | Khuyến nghị hành động hiện hành |
| :-: | :--- | :---: | :--- | :--- |
| **1** | **Creative Look selector** *(+ Film Sim / Custom Look)* | `01, 02, 03` | **Cao** — tiết kiệm thời gian định hình phong cách (`CLEAR` thương mại, `FL-inspired` phim mềm). Tuy nhiên bản chất màu chưa có bảng `a7c_203` thật và `coef8`/`lut3d_hw` còn bị bypass trên máy ảnh. | Dùng hoàn thiện trên **PC (`HOANG CREATIVE LOOK v1.0.0`) + Lightroom Classic (`CLEAR v5.1` / `FL-inspired XMP`)**; không nạp máy ảnh. |
| **2** | **Live View & JPEG consistency** *(+ Playback color)* | `04, 05, 08` | **Rất cao (sống còn)** — nếu màu EVF/LCD khác JPEG xuất ra hoặc Playback rò LUT cũ, nhiếp ảnh gia sẽ phán đoán sai phơi sáng/tông da ngay tại hiện trường. `E0888 §3.1` (`PTP 1024×680`) **chưa** thay thế kiểm định EVF/LCD hay `6000×4000` chân dung. | Giữ `isp_sync_gate = 0`; trên PC tiếp tục dùng bảng đối chiếu 5 chiều `A–E` (`PHASE19_5WAY_COMPARISON`) để quản lý chính xác khác biệt ACR vs BIONZ X. |
| **3** | **RAW & metadata preservation** | `06, 07` | **Bắt buộc (P0)** — RAW `.ARW` và thông số WB/WBShift là bảo hiểm hậu kỳ không được phép đánh đổi. Hiện `Issue #1533` còn mở hoàn toàn cho cả hai hạng mục. | Duy trì quy trình chỉ đọc `.ARW` trên PC (`8/8` SHA-256 nguyên vẹn) và theo dõi thụ động `Issue #1533` (không tự thử trên thân máy chính). |
| **4** | **Touch menu / Fn / playback** | `11, 12, 13` | **Trung bình** — cải thiện tiện nghi 1 tay, song nút/vòng xoay vật lý Sony vẫn tin cậy hơn; `Issue #1503` (`UAF SIGSEGV`) và thiếu receipt `Touch Fn`/`Touch playback` làm tăng rủi ro crash khi thao tác nhanh. | Không ưu tiên triển khai firmware. Giữ phím vật lý gốc của máy; thao tác Zoom 1:1/Split kiểm ảnh trên PC viewer. |
| **5** | **LCD calibration** | `14` | **Trung bình–cao (nếu có đo màu)** — giảm ám màn hình A7C, nhưng chỉnh ma trận VPH **không có colorimeter** dễ gây sai lệch nặng hơn mặc định Sony. | Không kích hoạt `ScreenCal` chưa kiểm chứng; chỉ đánh giá màu chuẩn trên màn hình PC theo `sRGB IEC61966-2.1`. |
| **6** | **Playback AF frame** | `15` | **Trung bình** — hỗ trợ rà nhanh độ nét mắt/chủ thể sau khi chụp. Trên máy ảnh đang `BLOCKED` do thiếu API OSD overlay `FW 2.03`. | Nếu cần, lập kế hoạch bản **PC clean-room offline** đọc MakerNotes `0x2027`/`0x2037` (0 rủi ro máy ảnh). |
| **7** | **Trash protection** | `16` | **Cao cho an toàn ảnh** — tránh bấm xóa nhầm ảnh thành phẩm. Tuy nhiên hiện **không tồn tại** mod chống xóa nhầm trên `FW 2.03` (dễ nhầm với pass-through nút Trash của `ABayCine`). | Trên máy: dùng khóa `Protect` gốc Sony. Trên PC: giữ cơ chế ghi nguyên tử không ghi đè + backup/rollback SHA-256 đã xác minh. |
| **8** | **Stability & recovery readiness** | `17, 18` | **Cổng chặn tối thượng (Hard Gate)** — không có công cụ cứu soft-brick cho `ILCE-7C`, `H01` chưa verify vật lý `FW 2.03`, chưa có soak test dài hạn, và thân máy đang là máy làm việc duy nhất. | Giữ cứng **`FIRMWARE ENGINEERING: FROZEN`**, **`REAL CAMERA DEPLOYMENT: NO-GO`**, **`isp_sync_gate = 0`**. Chỉ xem xét mở lại nếu có thân máy dự phòng + flasher cứu hộ được xác minh riêng cho `ILCE-7C`. |

*(Ghi chú phạm vi: `09 Movie PP Off` và `10 Movie PP8` nằm ngoài phạm vi ảnh tĩnh hiện tại của dự án HOANG; trên cộng đồng mới chỉ xác minh Live View `1024×576`, chưa xác minh màu file MP4 ghi thẻ.)*

---

## 4. Các Mốc Bằng Chứng Cần Có Trước Khi Thay Đổi Bất Kỳ Cổng Nào

1. **Theo dõi thụ động cộng đồng `AlphaPrism` (`MIT`, chỉ đọc):**
   - Receipt đóng **Issue `#1533`**: bảng diff `.ARW` (`WhiteBalance`, `WB_RGGBLevels`, `WBShiftAB_GM`, `ColorTemperature`, Bayer/DR/nhiễu) và kiểm chứng vật lý **`H01` (`KEY_POWER_OFF = 0x15010012u`)** trên `ILCE-7C FW 2.03`.
   - Hoàn thành hiệu chuẩn `coef8`/`lut3d_hw` và giải thích `stock_restore` trong `lcc1-followups-plan.md`.
   - Merge và kiểm chứng hồi quy **PR `#1570`, `#1571`, `#1573`** (đặc biệt `hooks_revert` ngược thứ tự) cùng bản vá lỗi kiểu **Issue `#1503`** (`MTF2` subpage UAF).
2. **Dữ liệu an toàn từ máy stock nguyên bản (0 mod):** Bộ `6–8` cặp `RAW+JPEG` (`Standard 0/0/0`, `DRO Off`, khóa ISO/WB cố định, chân dung + áo trắng + thẻ xám) để hiệu chuẩn offline hồ sơ `a7c_203` trong PC `Look Lab`.
3. **Điều kiện phần cứng tối thiểu (chưa thỏa mãn):** Thân máy test dự phòng tách biệt thân máy làm việc + công cụ cứu soft-brick được kiểm chứng riêng cho `ILCE-7C FW 2.03` + soak test dài hạn + kiểm định `ΔE00` đồng thời `EVF/LCD LV ↔ Playback ↔ 6000×4000 OOC JPEG`.
4. **Cổng nội bộ PC còn chờ (không cần đụng máy ảnh):** Kiểm tra live **Adobe Camera Raw (ACR)** (`DEFERRED` do phiên làm việc khác đang mở Photoshop) và bài test sidecar `v5` trên môi trường sạch chưa cache Adobe.
