# Hiến chương Đóng băng Thiết kế Màu Tổng thể (`DUAL-LOOK MASTER COLOR DESIGN FREEZE`) — `2026-12-14`

> [!IMPORTANT]
> **TRẠNG THÁI CHÍNH THỨC HIỆN HÀNH (MASTER FINALIZATION)**
> - **`COLOR DESIGN FREEZE: ACTIVE FOR BOTH LOOKS`** *(Cả hai Creative Look thương mại **`HOANG CLEAR v5 Commercial`** và **`HOANG FL-inspired v5 Soft Film`** đều đã **`USER ACCEPTED`**; ngừng hoàn toàn việc phát triển thêm LUT, động cơ màu hoặc gói XMP mới.)*
> - **`PLUGIN ARCHITECTURE: SPECIFICATION FINALIZATION`** *(Đặc tả tổng thể kiến trúc plugin 3 trạng thái, Differential RAW Policy và 6 cổng phần cứng `Gate A–F` khóa tại `PLUGIN_MASTER_SPEC.md`.)*
> - **`FIRMWARE ENGINEERING: FROZEN / BLOCKED`** *(Phát triển plugin nội máy cho Sony ILCE-7C Body Ver. `2.00` bị chặn bởi các nút chặn `B1–B5` và `7` điều kiện mở lại `C1–C7`.)*
> - **`REAL CAMERA DEPLOYMENT: NO-GO`** *(`Hardware tests: 0` · Không chạm máy ảnh thật, không nâng cấp FW `2.00 → 2.03`.)*
> - **`isp_sync_gate = 0` (`LOCKED`)** *(Khóa cứng trên toàn bộ mã nguồn, bản vá, bảng dữ liệu và kiểm thử.)*
> - **Mốc bảo toàn Git (Checkpoints):**
>   - Phase 13: `f9c6bd8a7e6e68769d9cbf948e359e0cd3373a70` (`tag: checkpoint-phase13-f9c6bd8` · nhánh `antigravity/phase13-camera-plugin-realignment`)
>   - Phase 14: `9862f312637892848266aa1657ca19298fc128f1` (`tag: checkpoint-phase14-9862f31` · nhánh `antigravity/phase14-fl-v5-reopen`)
> - **Thân máy thực tế đã xác nhận:** Sony **ILCE-7C · Body Ver. `2.00` · Lens Ver. `02`** (`VERIFIED`, Phase 8).

---

## 1. Bảng Tài sản Màu Đã Đóng băng (`frozen/FREEZE_SHA256SUMS.txt` · `13/13` SHA-256)

> [!CAUTION]
> **EXPERIMENTAL — A7C FW 2.03 HARDWARE-LIMIT SIMULATION ONLY — NOT COMPATIBLE WITH FW 2.00**
> Toàn bộ dữ liệu mô phỏng BIONZ X lưu tại `frozen/bionz_x_a7c203_sim/` (`../frozen/bionz_x_a7c203_sim/`) chỉ là bảng tham số mô phỏng giới hạn phần cứng có điều kiện trên target `a7c_203` (`isp_sync_gate = 0`, `mod_binary_discarded = true`, **`0` tệp `.mod` nhị phân**). Dữ liệu này **KHÔNG tương thích với ILCE-7C Body Ver. `2.00`** và **KHÔNG** dùng để nạp lên máy ảnh thật.

### 1.1 Hai Creative Look Chính thức (`USER ACCEPTED — OFFICIAL FREEZE`)

| Look trên máy / Tên kỹ thuật | LUT `33³` lý tưởng & RAW-Match | Bảng mô phỏng BIONZ X `a7c_203` *(có điều kiện)* | Chỉ số nghiệm thu (FINAL_ACCEPTED_METRICS.json (`../frozen/FINAL_ACCEPTED_METRICS.json`)) | Chính sách RAW & Trạng thái |
| :--- | :--- | :--- | :--- | :---: |
| **`HOANG CLEAR`** *(Kỹ thuật: **`HOANG CLEAR v5 Commercial`**)* | JPEG_33.cube (`../lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube`) (`66272f58...`) · RAWMatch_33.cube (`../lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube`) (`8b10a2c3...`) · External XMP: RAWMatch.xmp (`../HOANG_CREATIVE_LOOKS/Phase12_JPEG_First/02_RAW_Match_XMP/HOANG_CLEAR_v5_Commercial_RAWMatch.xmp`) (`20e1be44...`) | CLEAR_v5_Commercial_tables.json (`../frozen/bionz_x_a7c203_sim/CLEAR_v5_Commercial_tables.json`) (`8d0e9e49...`, `isp_sync_gate = 0`) | Rust `9³` `0.98` · Lưới `33³` mean `ΔE00 = 0.97` · `10` cảnh `1.41` · giữ lực **`104.2%`** · **`0/0`** chạm trần · Da `+6.10→+6.32 L*` · `0` crush | **JPEG + Non-Destructive RAW Support** · **`USER ACCEPTED — LOCKED`** |
| **`HOANG FL`** *(Kỹ thuật: **`HOANG FL-inspired v5 Soft Film`** — giữ nhãn **`FL-inspired`**)* | HOANG_FL_v5_SoftFilm_JPEG_33.cube (`../lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube`) (`9b953a3b...`) | FL_v5_SoftFilm_a7c_203_tables.json (`../frozen/bionz_x_a7c203_sim/FL_v5_SoftFilm_a7c_203_tables.json`) (`52db48f9...`, `isp_sync_gate = 0`) | Rust `9³` `0.76` · Lưới `33³` mean `ΔE00 = 0.79` · `10` cảnh `1.30` · giữ lực **`103.1%`** · **`0/0`** chạm trần · Da `+2.58→+2.21 L*` (PASS chống tối mặt) · `0` crush · `0` S07 B-clip | **Strict JPEG-ONLY Color Policy** · **`USER ACCEPTED — LOCKED`** |

### 1.2 Lưu trữ Lịch sử Phase 13 (`SUPERSEDED / USER REJECTED`)

| Ứng viên lịch sử Phase 13 | Hiện vật được giữ nguyên làm lịch sử trong `frozen/` | Trạng thái |
| :--- | :--- | :---: |
| **`HOANG FL-inspired v4 Balanced`** | JPEG_33.cube (`../lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_JPEG_33.cube`) (`e34eb349...`) · RAWMatch_33.cube (`../lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_RAWMatch_33.cube`) (`701c38b2...`) · FL_v4_Balanced_tables.json (`../frozen/bionz_x_a7c203_sim/FL_v4_Balanced_tables.json`) (`1a7004f0...`) | **`SUPERSEDED (USER REJECTED)`** *(Lưu trữ lịch sử)* |
| **`HOANG FL-inspired v4 Signature`** | JPEG_33.cube (`../lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Signature_JPEG_33.cube`) (`61f04fa7...`) · RAWMatch_33.cube (`../lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Signature_RAWMatch_33.cube`) (`9dd07b5f...`) · FL_v4_Signature_tables.json (`../frozen/bionz_x_a7c203_sim/FL_v4_Signature_tables.json`) (`73605f35...`) | **`SUPERSEDED (USER REJECTED)`** *(Lưu trữ lịch sử)* |

- **Quy chuẩn trung thực nhãn màu:** Phiên bản chính thức **`HOANG FL-inspired v5 Soft Film`** (hiển thị ngắn gọn trên máy là `HOANG FL`) bắt buộc giữ nguyên nhãn kỹ thuật **`FL-inspired`** trong toàn bộ tài liệu (nghiên cứu màu độc lập — **KHÔNG** tuyên bố bằng hay giống Sony A6700 / A7C II `FL` chính hãng).
- **Hồ sơ đối chiếu toàn vẹn & Chỉ số:**
  - `frozen/FREEZE_SHA256SUMS.txt` (`../frozen/FREEZE_SHA256SUMS.txt`) khóa chặt **`13/13`** mã băm SHA-256 (`9` tệp gốc Phase 13 giữ nguyên + `4` tệp chốt Master Finalization: `HOANG_CLEAR_v5_Commercial_RAWMatch.xmp`, `HOANG_FL_v5_SoftFilm_JPEG_33.cube`, `FL_v5_SoftFilm_a7c_203_tables.json`, và `FINAL_ACCEPTED_METRICS.json`), được kiểm chứng tự động bởi `tests/test_color_design_freeze.py` (`../tests/test_color_design_freeze.py`).
  - `frozen/FINAL_ACCEPTED_METRICS.json` (`../frozen/FINAL_ACCEPTED_METRICS.json`) lưu trữ gọn toàn bộ thông số đo, smoothness, BIONZ X `9³`/`33³`, `RefAdr` và kết quả `10` cảnh cho cả 2 Creative Look chính thức.
- **Bộ xem trước ngoại tuyến giữ nguyên:** `work/REVIEW_PHASE13_BIONZ_X/index.html` (`HOANG CLEAR v5 Commercial` + báo cáo `PHASE13_CAMERA_PLUGIN_ASSESSMENT.md`) và `work/REVIEW_PHASE14_FL_V5/index.html` (`HOANG FL-inspired v5 Soft Film`).
- **Đặc tả tổng thể kiến trúc Plugin:** `PLUGIN_MASTER_SPEC.md` (3 trạng thái `OFF / HOANG CLEAR / HOANG FL`, Differential RAW Policy, Hardware Acceptance Gates `Gate A–F`, Blockers `B1–B5`, và Lộ trình theo dõi Upstream).

---

## 2. Quy tắc Phạm vi Đóng băng (`FROZEN SCOPE RULES`)

1. **Ngừng phát triển động cơ màu mới cho cả hai Look:** Không tạo thêm bất kỳ `.cube` LUT mới nào, không mở thêm Phase tinh chỉnh màu mới trên bộ `HOANG CLEAR v5 Commercial` và `HOANG FL-inspired v5 Soft Film` đã đóng băng.
2. **Ngừng sinh thêm đợt preset Adobe XMP mới:** Không tạo thêm gói Lightroom/ACR `.xmp` mới; sử dụng nguyên bản bộ đã khóa (trong đó `HOANG CLEAR` giữ hỗ trợ external `HOANG_CLEAR_v5_Commercial_RAWMatch.xmp`, còn `HOANG FL` tuân thủ nghiêm ngặt chính sách **JPEG-ONLY**) kèm công thức menu gốc Sony A7C (`IN_CAMERA_A7C_JPEG_RECIPES.md` (`../HOANG_CREATIVE_LOOKS/Phase12_JPEG_First/IN_CAMERA_A7C_JPEG_RECIPES.md`) · [`STOCK_COLOR_RECIPES.md`](STOCK_COLOR_RECIPES.md)).
3. **Cấm tạo module FW `2.00` giả hoặc build `.mod` mới:** Không suy diễn hay bịa địa chỉ bộ nhớ từ FW `2.03` sang FW `2.00`, không tạo cấu hình firmware `2.00`, không biên dịch thêm bất kỳ `.mod` nhị phân nào; giữ nguyên khóa cứng `isp_sync_gate = 0`.
4. **Bất biến tuyệt đối hiện vật Phase 1–14:** Không chỉnh sửa bất kỳ tệp `.cube`, `.xmp`, firmware/patch, tệp trong `offline-builds/` hay công cụ trong `tools/` của các giai đoạn trước.
5. **An toàn thiết bị & môi trường:** Không chạm máy ảnh Sony ILCE-7C thật, không nâng cấp một chiều FW `2.00 → 2.03`, không chạm ổ `G:`, `%APPDATA%\Adobe\`, hay Lightroom Catalog.

---

## 3. Bảng Kiểm Tra Điều Kiện Mở Lại Nhánh Plugin (`Re-Entry Checklist` · `7` Điều Kiện `C1–C7`)

Phát triển plugin nội máy tối thiểu trên **Sony ILCE-7C Body Ver. `2.00`** hiện đang **`BLOCKED`**. Chỉ được phép đề xuất mở lại nghiên cứu/lập trình plugin khi **ĐỒNG THỜI** thỏa mãn đầy đủ cả **7 điều kiện bắt buộc** dưới đây kèm bằng chứng kiểm chứng độc lập (chi tiết cổng nghiệm thu phần cứng `Gate A–F` xem tại `PLUGIN_MASTER_SPEC.md`):

| Mã | Điều kiện bắt buộc để mở lại nhánh plugin ILCE-7C Body Ver. `2.00` | Trạng thái hiện tại | Yêu cầu kỹ thuật & Tiêu chuẩn nghiệm thu |
| :---: | :--- | :---: | :--- |
| **C1** | **Ảnh Firmware FW `2.00` hợp pháp & 8 địa chỉ PA LIRO đã xác minh** | **`MISSING / BLOCKED`** | Có ảnh firmware sạch/hợp pháp của ILCE-7C FW `2.00` (`av-cam.bin`, `libObj.so`) và bản đồ đủ 8 địa chỉ PA ISP/LIRO được xác minh trực tiếp trên binary FW `2.00` (tuyệt đối không đoán/dịch tay từ FW `2.03`). |
| **C2** | **Giải địa chỉ PA động đa thân máy (`Dynamic Cross-Body PA Resolution`)** | **`MISSING / BLOCKED`** | Có cơ chế dò và xác minh địa chỉ PA động lúc chạy xử lý triệt để hiện tượng dịch chuyển PA (`Issue #1310`, `+93..118 KiB`) và cả hai biến thể `model_code` FW `2.00` (`0032852226` / `0032852231`) — **0** giả định hardcode PA theo một thân máy đơn lẻ. |
| **C3** | **Cửa sổ đồng bộ ISP chụp ảnh tĩnh (`Still-Capture ISP Synchronization`) đã xác minh** | **`MISSING / BLOCKED`** | Chứng minh được tín hiệu ACK/strobe phần cứng-firmware hoặc hook chuyển màu gốc của Sony đảm bảo cập nhật bảng màu an toàn trong cả Live View và chụp Still `RAW+JPEG` mà không dùng độ trễ cố định (`sleep`), không xé hình và không lỗi SD/DB (thay thế an toàn cho `isp_sync_gate = 0`). |
| **C4** | **Khôi phục tắt máy FW `2.00` (`H01`) & Xử lý sự cố/mất nguồn an toàn** | **`MISSING / BLOCKED`** | Xác minh đầy đủ mã phím & đường khôi phục `KEY_POWER_OFF` (`H01`) trên FW `2.00`, kèm xử lý không phá hủy khi crash / rút pin đột ngột / warmboot: `Backup.*` (unit `0x30001`) nguyên vẹn 100%, **0** ghi Flash/NVRAM, **0** Auto-Boot. |
| **C5** | **Giấy phép sạch cho thương mại (`MIT / BSD / Apache`)** | **`MISSING / BLOCKED`** | 100% chuỗi công cụ và mã nguồn hợp pháp cho chụp ảnh dịch vụ thu phí — không phụ thuộc mã PolyForm Noncommercial 1.0.0 (như `waisiwei17`), không dùng blob `.ko` đóng mã vi phạm GPL. |
| **C6** | **Cách ly bằng phần cứng thử nghiệm riêng (`Dedicated Test Hardware Isolation`)** | **`MISSING / BLOCKED`** | Có thân máy thử nghiệm Sony ILCE-7C dự phòng tách biệt hoàn toàn (hoặc trình giả lập đã đối chiếu phần cứng + thân máy ngoài sản xuất) để chiếc A7C kiếm sống duy nhất của Sếp **KHÔNG BAO GIỜ** phải gánh rủi ro vá RAM chưa xác minh. |
| **C7** | **Cổng kiểm định đầu-cuối trên phần cứng thật (`End-to-End Real Hardware Verification Gate`)** | **`MISSING / BLOCKED`** | Chứng minh thực địa trên thân máy test riêng qua trọn bộ `Gate A–F` (`PLUGIN_MASTER_SPEC.md`): cập nhật màu Live View/LCD chính xác, OOC JPEG khớp `HOANG CLEAR` / `HOANG FL` đã đóng băng, bảo toàn toàn vẹn dữ liệu cảm biến RAW & chính sách Differential RAW Policy (`HOANG FL` nghiêm ngặt JPEG-ONLY), **0** lỗi thẻ SD/DB qua chuỗi chụp liên thanh `RAW+JPEG`, và phục hồi stock sạch trong 1 bước. |
