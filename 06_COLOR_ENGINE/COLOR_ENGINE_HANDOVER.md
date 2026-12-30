# Tài Liệu Bàn Giao Động Cơ Màu & Khoa Học Màu (`COLOR_ENGINE_HANDOVER.md`)

> **KHÓA QUẢN TRỊ BẮT BUỘC (GOVERNANCE LOCKS — BẤT BIẾN)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO`

Tài liệu này bàn giao toàn bộ tri thức kỹ thuật, kiến trúc động cơ màu, lịch sử phiên bản, kết quả nghiệm thu Adobe ACR/Lightroom, quy chuẩn AWB/ROI và các kết luận đã rút lại của dự án **Sony A7C Custom Look**. Dưới **Ủy quyền chính thức của Chủ sở hữu Nguyễn Huy Hoàng (William)**, gói bàn giao bao gồm cả **Phần A (Mã nguồn & Phương pháp luận)** và **Phần B (Bộ 13 tài sản màu đóng băng trong `03_SOURCE_CODE/frozen/` & đường dẫn chuẩn `03_SOURCE_CODE/lut/` + `HOANG_CREATIVE_LOOKS/` + 238 tài sản màu dự án khử trùng lặp trong `06_COLOR_ENGINE/color_assets/`, bao gồm đầy đủ 32 tệp ứng viên CLEAR v6: 7 XMP + 3 LUT `.cube` + 6 công cụ + 16 tài liệu/bảng số liệu)** kèm điều khoản bảo mật tuyệt đối **`OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`**. **Nghiệm thu độc lập Muse (`RC2.1 Final Hotfix`):** **`Hotfix PASS OFFLINE`** (`35/35` harness, `17/17` regression, `A16 54/54`, tồn dư mức Low `H-1..H-4`, `BODY VERIFIED = 0/18`, `REAL CAMERA = NO-GO`; xem `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/01_FINAL_ACCEPTANCE/01_MUSE_FINAL_ACCEPTANCE.md`).

---

## PHẦN A — ĐỘNG CƠ MÀU, PHƯƠNG PHÁP LUẬN & TÀI LIỆU CHIA SẺ HỢP PHÁP

### 1. Chính Sách Đóng Băng Thiết Kế Màu (`COLOR_DESIGN_FREEZE`)
- **Hiệu lực:** `COLOR DESIGN FREEZE: ACTIVE` cho cả hai Creative Look thương mại đã được chủ dự án chấp nhận (`USER ACCEPTED`):
  - **`HOANG CLEAR`** (`HOANG CLEAR v5 Commercial` — hỗ trợ JPEG + External RAW-Match XMP không phá hủy).
  - **`HOANG FL`** (`HOANG FL-inspired v5 Soft Film` — chính sách nghiêm ngặt `Strict JPEG-ONLY`, bắt buộc giữ nhãn kỹ thuật `FL-inspired`, không tuyên bố giống Sony A7C II / A6700 `FL` chính hãng).
- **Quy tắc bất biến:**
  1. Không chỉnh sửa 13 hiện vật đóng băng được khóa băm SHA-256 trong `frozen/FREEZE_SHA256SUMS.txt` (xem danh mục đối chiếu tại `15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md`).
  2. Không sửa đổi hai tệp động cơ đọc-chỉ trong `03_SOURCE_CODE/app/core.py` và `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`.
  3. Mọi nghiên cứu mới (như nhánh thử nghiệm `v6A/v6B/v6C`) bắt buộc cách ly trong sandbox riêng, tuyệt đối không thay thế bộ v5/S8 khi chưa có đánh giá mù và quyết định chính thức của chủ dự án.

### 2. Hồ Sơ Hành Vi Các Phiên Bản `HOANG CLEAR` (`v5`, `v5.1`, `v6A/v6B/v6C`)

#### 2.1 `HOANG CLEAR v5` (`HOANG CLEAR v5 Commercial`)
- **Đánh giá trên 10 cảnh kiểm định gốc (Phase 16):** Trục xám trung tính rất sạch (`max C* = 0.0001`, đơn điệu `230` mức u8); giảm hiện tượng cháy kênh so với `STOCK` (`any254%` toàn khung giảm từ `1.784%` xuống `0.759%`); da sáng lên rõ rệt (`ΔL* ≈ +6.63`, dịch hue `Δh = -11.24°` hướng hồng đào tươi), `0.000%` bệt đen (`L* < 2.0`).
- **Điểm yếu phát hiện trong thực chiến đa bối cảnh (Off-Axis Chroma Regression):** Dù trục trung tính sạch, `CLEAR v5` chủ yếu hợp cảnh hoàng hôn / đồi thông nắng. Ở bối cảnh ánh sáng thường, bóng râm và ảnh couple/makeup nữ, lỗi nằm ngoài trục xám (**off-axis**): đẩy quá tay độ bão hòa (chroma) ở các vùng magenta, xanh dương, xanh lá và vùng da-đỏ, kéo hue da lệch hồng-tím và làm dịch sắc phấn nền/makeup.

#### 2.2 `HOANG CLEAR v5.1` & Quy Tắc `LR 100% = JPEG 75%` (Zero Double Attenuation)
- **Chuẩn vận hành trong Simulator & App PC:** `CLEAR` chạy ở mức mặc định **`75%`** trên động cơ JPEG (`03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`), tương đương với profile `CLEAR v5.1` đặt ở **`Amount 100%`** trong Lightroom/ACR. Hệ thống khóa chặt nguyên tắc **không giảm cường độ hai lần (zero double attenuation)**: tuyệt đối không lấy bản đã nén `75%` rồi lại kéo thanh `Amount` xuống `75%` (vì sẽ tụt xuống vùng `~56.25%`).
- **Ghi chú trung thực về danh tính `v5.1`:** Lịch sử tài liệu từng có lúc gọi `v5.1` đơn giản là `v5` giảm còn `75%` mặc định. Tuy nhiên, phép đo Lightroom cuối ngày 29/12 ghi nhận `v5` và `v5.1` nằm ở hai tile/group khác nhau và cho kết quả render khác nhau đo được. Do đó, trong gói bàn giao này **không** khẳng định cứng `"v5.1 chỉ là v5 giảm 25%"`; công thức chế tạo chính xác của `v5.1` thuộc phạm vi `OWNER_ONLY / UNVERIFIED` ở Phần B.

#### 2.3 Ghi Chú Sandbox `v6A / v6B / v6C` (Cách Ly — Chưa Có Bản Thắng)
Ba ứng viên thử nghiệm trong sandbox (tách biệt hoàn toàn khỏi bản đóng băng v5/S8) được nghiên cứu để giải quyết lỗi off-axis của `CLEAR v5`:
- **`v6A`:** Cắt ám yếu nhất, giữ cảm giác gần `v5` nhất ở cảnh hoàng hôn / đồi thông nắng.
- **`v6B`:** Cân bằng khử sắc lạnh/hồng dựa trên phân tích phòng lab và tập tổng hợp.
- **`v6C`:** Theo hướng `v6B` nhưng tăng cường kiểm soát magenta/purple ở vùng shadow và da; giảm lệch da/môi/makeup mạnh nhất trên bài test tổng hợp.
- **Hạn chế chung & Trạng thái:** Cả 3 ứng viên chủ yếu hoạt động bằng cách **nén chroma**; hiện tượng dịch hue xanh trời và son đỏ xoay cam **chưa xử lý triệt để**. Bộ chấm mù `A–I` đã chuẩn bị nhưng chủ dự án chưa chấm trực tiếp; **CLEAR v6 là ứng viên sandbox — CHƯA thay thế bản đóng băng golden `v5 / v5.1` (`COLOR DESIGN FREEZE: ACTIVE`)**, tuyệt đối không lấy `ΔE` nhỏ hơn trên ảnh tổng hợp để tuyên bố thắng thay thế `v5`.
- **Tích hợp đầy đủ bộ tài sản ứng viên `CLEAR v6` (`v6A`, `v6B`, `v6B_75`, `v6C`) đã xác minh SHA-256:** Toàn bộ **7 profile `.xmp`** (`color_assets/profiles_xmp/clear_v6/`), **3 tệp 3D LUT `.cube` 33³** (`color_assets/luts_cube/clear_v6/`), **6 công cụ kiểm thử/tạo profile** (`color_assets/color_tools/clear_v6/`) và **16 tài liệu/log/bảng số liệu phương pháp luận** (`color_assets/color_science_docs/clear_v6/`) đã được xác minh toàn vẹn và tích hợp (khử trùng lặp 3 `.cube` trùng băm SHA-256 giữa hai gói nguồn):
  - `HOANG_A7C_CLEAR_V6_ACR_READY.zip` (SHA-256: `1fdc153b30c7f8f382f7179c9b805271b80de04dab3bc5e97f4c30f1f2606168`, `MANIFEST.sha256` `22/22` OK).
  - `HOANG_A7C_CLEAR_V6_LAB.zip` (SHA-256: `9978a1794cb1bee16726c891fe39337cfdc171e5bb378a760f98b205adc3c0e4`, `MANIFEST.sha256` `11/11` OK).
- **Quy ước Adobe Amount & Khắc phục lỗi kế thừa XMP Lightroom:**
  - Trên khung nền Adobe đã chấp nhận, **`v6B_75` tại `Amount 100` tương đương chính xác (pixel-identical) với `v6B` tại `Amount 75`**; tuyệt đối không đặt thanh trượt `Amount 75` lên bản `_75` (gây giảm kép xuống `~56.25%`).
  - Khi import ảnh mới lần đầu trong Lightroom Classic, nếu xảy ra **lỗi kế thừa XMP** làm mờ/khóa thanh `Amount` hoặc làm rơi Look, bắt buộc **chọn lại profile trực tiếp từ Profile Browser** (nhóm `Hoang CLEAR v6 Lab`) thay vì tin trạng thái kế thừa lúc import.

### 3. Lịch Sử Hành Vi Các Phiên Bản `HOANG FL` (`FL-inspired`)
- **Tiến hóa các thế hệ:** Đi từ `FL-inspired research 01` → `study 02` (Phase 9/10) → `FL-inspired 03` (Phase 11) → `FL-inspired v4 Balanced / Signature` (Phase 12/13, hiện ở trạng thái **`SUPERSEDED / USER REJECTED`** và chỉ lưu lịch sử trong bảng kiểm kê frozen) → chốt tại **`HOANG FL-inspired v5 Soft Film`** (Phase 14, **`USER ACCEPTED — LOCKED`**).
- **Đặc trưng đo đạc của `FL-inspired v5 Soft Film`:**
  - Mô phỏng giới hạn phần cứng BIONZ X (`a7c_203` có điều kiện, `isp_sync_gate = 0`): lưới `33³` mean `ΔE00 = 0.79`, `10` cảnh `1.30`, giữ lực `103.1%`, `0/0` chạm trần.
  - Da giữ sắc ấm tự nhiên (`ΔL* = +2.83`, `Δh = -1.24°`, chống tối mặt), shadow cuộn mềm (`slope× 0.969`, `0.000%` black-crush `L* < 2.0`), tách biệt rõ ràng so với `CLEAR v5` (da `4.444`, lá thông `5.727`, trời `3.665 ΔE00`).
  - **Chính sách RAW:** Khóa cứng **`Strict JPEG-ONLY`** (`PolicyViolationError` nếu yêu cầu xuất XMP RAW cho `FL v5`).

### 4. Mốc Tham Chiếu `Camera Matching Light`
- Nghiệm thu Gate A trên Adobe Camera Raw (ACR) thật với file RAW Sony `ILCE-7C` xác nhận bộ `Camera Matching` có đủ `Light / Portrait / Standard / Neutral` cho đúng thân máy.
- **`Camera Matching Light`** được chốt làm **benchmark thẩm mỹ ưu tiên** cho định hướng phát triển `HOANG CLEAR` (sáng thoáng, nhẹ nhàng, dễ giữ makeup).
- **Cảnh báo ranh giới:** Không đồng nhất cơ học profile `Adobe Camera Light` với `Creative Style Light` chạy trong ISP Sony trên thân máy thật.

### 5. Không Gian Màu (`sRGB` vs `ProPhoto RGB`) & Chuỗi Xử Lý
- **Chuỗi RAW (Lightroom/ACR):** Dữ liệu cảm biến CFA tuyến tính → Black/White level & Demosaic → WB Gains → Ma trận & HueSatMap của Camera Matching Profile → LookTable / `RGBTable` (Enhanced XMP) theo `Amount` → Tone Curve / HSL / Grading → Gamut Mapping xuất ảnh.
- **Chuỗi 3D LUT `.cube` của dự án:** Được thiết kế và khóa chặt trên **không gian màu `sRGB IEC61966-2-1`** (miền `[0.0, 1.0]`, `primaries=0 (sRGB)`, `gamma=1 (sRGB)`).
- **Quy tắc bắt buộc:** Cấm áp LUT sRGB trực tiếp lên dữ liệu RAW tuyến tính hoặc ảnh đang ở `ProPhoto RGB` / `Display P3` chưa chuyển đổi không gian màu, nếu không sẽ gãy tương phản và sai lệch sắc da/bầu trời. Trong chuỗi hậu kỳ Adobe, `Enhanced Profile (.xmp)` khai báo rõ `primaries=0, gamma=1` để ACR/LrC tự chuyển đổi đúng điểm nút trước khi tra bảng LUT.

### 6. Nội Suy 3D LUT Tứ Diện (`Tetrahedral Interpolation`) & Kích Thước Lưới (`17/32/33/65`)
- **Động cơ tính toán:** Cài đặt trong `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`, `03_SOURCE_CODE/app/core.py` và `03_SOURCE_CODE/s8_integration/staging_integrated/tetra_fast.py`.
- **Các kích thước lưới được hỗ trợ & kiểm định bởi `03_SOURCE_CODE/04_LCD_SIMULATOR/lut_importer.py`:**
  - `17³`: Dùng cho kiểm thử nhẹ, fixture tổng hợp và tương thích giới hạn phần cứng ISP.
  - `32³`: Giới hạn tối đa của Adobe DNG `RGBTable` (`kMaxDivisions3D = 32`, sửa từ hotfix Phase 10 `ada0179` bằng nội suy tứ diện `33³ → 32³`).
  - `33³`: Chuẩn thương mại chính thức cho LUT `.cube` trên PC/Photoshop (độ chính xác trục xám và chuyển sắc tối ưu).
  - `65³`: Hỗ trợ nạp Custom LUT độ phân giải cao (có kiểm soát giới hạn kích thước file và chống TOCTOU).
- **Sai số nội suy thực chứng (50,000 điểm off-grid RGB, Phase 16):**
  - `XMP 32³ tetrahedral` vs `33³ tetrahedral`: mean `ΔE00 = 0.02901`, P95 `0.07179`, max `0.33601`.
  - `XMP 32³ trilinear` vs `33³ tetrahedral`: mean `ΔE00 = 0.04862`, P95 `0.13533`, max `0.52663`.
  - Kết luận: Nội suy tứ diện giảm gần một nửa sai số màu so với trilinear trên cùng lưới `32³`.

### 7. Kiến Trúc Profile `.xmp` (Adobe Enhanced Profile)
- **Cấu trúc kỹ thuật:** Tệp XML chuẩn Adobe Camera Raw nhúng payload nhị phân `dng_rgb_table` (`crs:Table_<MD5>`) mã hóa **Adobe Z85**, lượng tử hóa delta 16-bit (`1/65535 ≈ 1.526e-5`), lưới tối đa `32³` (`kMaxDivisions3D = 32`).
- **Thuộc tính cấu hình chuẩn:** `primaries=0 (sRGB)`, `gamma=1 (sRGB)`, `gamut=1 (extend)`, `SupportsAmount=True ([0.0, 2.0])`, `SupportsSceneReferred=True`, `SupportsOutputReferred=False`, UUID tươi cho từng profile tránh xung đột cache Adobe.

### 8. Hành Vi Thanh Trượt `Amount` & Hiện Tượng Kế Thừa XMP Lightroom
- **Tuyến tính & Không giảm kép:** Trên khung đo trực tiếp ACR thật, `v6B` tại `Amount 75` và `v6B_75` tại `Amount 100` cho ảnh **trùng khớp từng pixel (pixel-identical)**; `Amount 0` hoạt động hợp lệ và quan hệ `0 – 75 – 100` tuyến tính trên khung đã đo. Đặt `v6B_75` ở `Amount 75` gây giảm kép xuống vùng `~56.25%` (không dùng thường quy). Ngoại suy `Amount > 100` chưa kiểm chứng cho các Look này.
- **Đính chính quan trọng về Lightroom Classic (29/12):** Kết luận trung gian *"Lightroom không áp Amount"* đã được chứng minh là **sai** và được đính chính ở báo cáo parity cuối: nguyên nhân thật là **lỗi kế thừa XMP trong lần import đầu tiên** — khi kế thừa lúc import, Lightroom làm rơi hoàn toàn Look (chỉ giữ base) dù UI vẫn hiện tên profile/Amount và khóa (disable) thanh trượt. Khi chọn trực tiếp profile trong Lightroom, kết quả khớp ACR (chỉ lệch residual nhỏ do khác phiên bản Camera Raw).
- **Quy tắc thực chiến:** Sau khi import ảnh mới, nếu thấy thanh `Amount` bị mờ/disabled hoặc biến mất, không tin trạng thái kế thừa — hãy chọn lại profile trực tiếp từ Profile Browser. Không bấm `Reset` nếu ảnh đã crop.

### 9. Kết Quả Nghiệm Thu Adobe ACR / Lightroom
- **Đã xác minh trên Adobe thật:**
  - Cấu trúc byte-for-byte của `.xmp` khớp profile gốc Adobe Camera Raw (`Modern 06`, `Vintage 04`, v.v.).
  - Xác nhận sự tồn tại của `Camera Matching Light/Portrait/Standard/Neutral` cho `ILCE-7C` (Gate A).
  - Xác nhận quy tắc `Amount 0 / 75 / 100`, tránh double attenuation, và cách khắc phục lỗi kế thừa XMP Lightroom.
- **Chưa xác minh (`UNVERIFIED`):**
  - Gate D đo ROI ngữ nghĩa (makeup/da) trên ảnh xuất từ Adobe thật chưa hoàn tất.
  - Phần lớn cảnh chân dung/đồi thông thật trên Adobe mới chỉ có khung kiểm tra giới hạn, chưa qua chấm mù có kiểm soát của chủ dự án.
  - Môi trường tự động hóa không bao giờ ghi đè `%APPDATA%\Adobe\CameraRaw\Settings\` hay chạm catalog Lightroom chính của người dùng.

### 10. `WB Shift (B2.5 / M1.5)` & Quy Trình `AWB` Hiện Trường
- **Tác động đo được của WB Shift dương cộng dồn:** Kiểm định Phase 10 cho thấy đặt sẵn `B2–2.5 / M1–1.5` trên máy cộng dồn với LUT `CLEAR` (`100%`) đẩy da lệch hồng-tím (`Δh -7.0°` đến `-10.0°`), váy trắng ngả lạnh tím (`ΔE00 2.79–4.06`) và tăng cháy kênh `B=255`. Cách xử lý khi ảnh đã chụp có shift mạnh là hạ `Amount` về `75%` hoặc cân lại nhẹ `Temp/Tint`.
- **Nguyên tắc tách 7 trục AWB (không được trộn lẫn):**
  1. `Priority Set in AWB` (chỉ có tác dụng khi WB là Auto)
  2. `WB Shift (A-B / G-M)`
  3. Nhiệt độ màu `Kelvin` cố định
  4. `Temp / Tint` trong Adobe
  5. `Creative Style` / `Picture Profile`
  6. `Camera Matching Profile`
  7. `RAW As-Shot` vs `JPEG OOC`
- **Kỷ luật hiện trường:** Cấm quy đổi cơ học số bước WB Shift sang chỉ số Tint Adobe; cấm suy ngược cấu hình chụp chỉ từ EXIF; màn hình LCD chưa hiệu chuẩn chỉ dùng để phát hiện bất thường, không dùng để kết luận khoa học màu. Độ hạt bước chỉnh WB Shift thực tế trên menu `ILCE-7C FW 2.03` (`0.25 / 0.5 / 1`) vẫn ở trạng thái **`UNVERIFIED`** trên thân máy thật.

### 11. Các Hồi Quy Màu Đã Biết (Known Color Regressions)
1. **`CLEAR v5` off-axis chroma:** Sạch ở trục xám nhưng đẩy chroma mạnh ở vùng xanh/magenta/da-đỏ dưới ánh sáng thường và râm, gây dịch makeup nữ.
2. **Đụng chạm chéo giữa lá cây và bầu trời:** Kéo HSL Green/Aqua để xử lý sắc lá thông/đồi chè dễ làm lệch hue bầu trời cyan/blue cùng lúc.
3. **Nén chroma đơn thuần (`v6A/B/C`):** Giảm được ám hồng-tím ở shadow nhưng chưa xử lý triệt để xoay hue của son đỏ sang cam và dịch hue trời xanh.
4. **Hạn chế vật lý của menu gốc Sony (`Level B` Phase 22E):** Thử nghiệm mô phỏng menu gốc cho thấy `FL 22E` chỉ lệch `CLEAR 22E` trung bình `ΔE00_med = 1.010`, `Δh° = +0.05°` (nhỏ hơn `2.6×` so với tách biệt thực sự của bộ LUT `2.639 ΔE00`). Menu gốc không thể tự tạo ra hai bản sắc hue tách biệt rõ rệt nếu thiếu kiểm chứng thực địa Level C hoặc động cơ LUT.
5. **ICC White-space bug (TIFF 16-bit):** Phát hiện lỗi sai khác khoảng trắng giữa ICC sRGB Adobe và công cụ đo TIFF16 (đã cô lập và có bản vá ở bộ công cụ QA).

### 12. Phương Pháp Luận Đo ROI & Bảo Toàn Makeup
- **Tiêu chí đúng cho bảo toàn makeup:** Đánh giá theo **quan hệ màu trong cùng một khung hình** (`môi–da`, `má hồng–da`, `da–váy trắng`, `da vùng nắng–da vùng râm`, `phấn nền mặt–cổ`, thứ tự hue `môi / má hồng / da`, và độ chuyển highlight `da–váy`). Không đặt ngưỡng Lab tuyệt đối cứng vì Lab thay đổi theo phổ sáng, WB và từng lớp makeup.
- **Kỷ luật đo ROI:**
  - Mọi hộp ROI chuẩn hóa **bắt buộc phải xuất ảnh overlay kiểm tra bằng mắt** trước khi chạy chấm điểm.
  - Không so sánh tỷ lệ clipping xuyên độ phân giải khác nhau (`460px` vs `800×1200`) hoặc xuyên định nghĩa khác nhau (`min(R,G,B) <= 1` vs `max(R,G,B) <= 1`).
  - Vùng không đủ dữ liệu hoặc không có chủ thể phải gắn nhãn `INSUFFICIENT_DATA` / `NOT_APPLICABLE` (không nội suy bịa số).

### 13. Các Kết Luận Đã Bị Rút Lại (Retracted Conclusions)
1. **Rút lại toàn bộ điểm số & xếp hạng vùng của Phase 22C / 22E / 22E.3 (Lỗi Semantic ROI):** Các báo cáo cũ copy nguyên si hộp ROI chưa kiểm tra overlay từ bản `460px` (`phase22c_manifest.json`), khiến hộp `face_skin` rơi trúng **tóc đen (`S02`), ô bồ công anh trắng (`S03`), trời xanh mây trắng (`S05`), nắng cháy + cành cây (`S06`)**. Toàn bộ điểm 7 trọng số (`52.60`, `46.07`, `62.25`...) và cảnh báo `SKIN_HUE_DRIFT` (`+10.99°–11.99°`) đều **bị vô hiệu hóa (INVALIDATED)**. Khi đo lại trên hộp ROI đã xác minh (`ROI_MANIFEST_S01_S08_V2.json`), hướng lệch đảo ngược hoàn toàn (`FL 22E` chỉ lệch `-0.25°` tới `+3.49°`).
2. **Rút lại tuyên bố thăng hạng `fl_aux_m15` trên tập Hold-out (`S04/S07/S08`):** Bị gắn nhãn **`POST-HOC CANDIDATE — HOLD-OUT CONTAMINATED FOR MODEL SELECTION`** do giả thuyết và việc chọn ứng viên diễn ra sau khi đã xem bảng điểm tập hold-out.
3. **Rút lại quy kết sai nguyên nhân `S06` shadow clip (`7.184%` vs `8.118%`):** Hai bộ harness đều dùng chung định nghĩa `min(R,G,B) <= 1`; chênh lệch `+0.934 pp` đến từ độ phân giải (`460×660` Lanczos vs `800×1200` lossless), không phải do đổi công thức `max <= 1`.
4. **Rút lại nhận định *"Lightroom không áp Amount"*:** Đính chính là lỗi kế thừa XMP lần đầu lúc import (xem Mục 8).
5. **Rút lại tuyên bố đơn giản *"v5.1 chỉ là v5 giảm 25%"*:** Đính chính theo phép đo thực tế Lightroom 29/12 cho thấy hai profile render khác nhau đo được (xem Mục 2.2).

---

## PHẦN B — BỘ TÀI SẢN MÀU ĐỘC QUYỀN ĐƯỢC CHỦ SỞ HỮU ỦY QUYỀN BÀN GIAO PHÁT TRIỂN (`OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`)

> **CẢNH BÁO SỞ HỮU TRÍ TUỆ & ĐIỀU KHOẢN KHÔNG TÁI PHÂN PHỐI (BẮT BUỘC)**
> Dưới sự phê duyệt trực tiếp của **Nguyễn Huy Hoàng (William)**, toàn bộ tài sản màu dự án bên dưới được đóng gói kèm theo để cộng tác viên chạy và phát triển trực tiếp động cơ màu thật (`python -B rc2_preflight.py` → **`READY`, `exit 0`**). Toàn bộ các tệp này là tài sản sở hữu trí tuệ độc quyền của William, **CHỈ được phép sử dụng nội bộ cho việc phát triển dự án Sony A7C Custom Look** — **NGHIÊM CẤM tải lên kho công khai, chia sẻ lại cho bên thứ ba, tái phân phối hoặc khai thác thương mại độc lập dưới mọi hình thức.**

1. **13 Tệp Tài Sản Màu Đóng Băng Trong `03_SOURCE_CODE/frozen/`** (kèm `FREEZE_SHA256SUMS.txt` = `14` tệp, khóa bất biến dưới `COLOR DESIGN FREEZE: ACTIVE`):
   - `2` tệp 3D LUT `33³` cho `HOANG CLEAR v5 Commercial` (`JPEG_33.cube` và `RAWMatch_33.cube`).
   - `1` tệp Enhanced Profile `.xmp` cho `HOANG CLEAR v5 Commercial` (`HOANG_CLEAR_v5_Commercial_RAWMatch.xmp`).
   - `1` tệp 3D LUT `33³` cho `HOANG FL-inspired v5 Soft Film` (`HOANG_FL_v5_SoftFilm_JPEG_33.cube`).
   - `4` tệp 3D LUT `33³` lưu trữ lịch sử Phase 13 (`FL v4 Balanced` và `FL v4 Signature` — trạng thái `SUPERSEDED`).
   - `4` tệp bảng mô phỏng phần cứng BIONZ X `a7c_203` (`*.json`, chỉ phục vụ mô phỏng có điều kiện, `isp_sync_gate = 0`, `0` tệp `.mod`).
   - `1` tệp `FINAL_ACCEPTED_METRICS.json`.
2. **238 Tệp Tài Sản Màu Dự Án Khử Trùng Lặp Trong `06_COLOR_ENGINE/color_assets/`** (kiểm kê SHA-256 đầy đủ trong `color_assets/COLOR_ASSETS_INVENTORY.csv`):
   - Phân loại theo nhóm: `134` `color_science_docs`, `39` `profiles_xmp`, `32` `luts_cube`, `31` `color_tools`, `2` `bzlook` (`238` tài sản + `1` `COLOR_ASSETS_INVENTORY.csv` = `239` tệp).
   - Phân nhóm phiên bản: `122` `COLOR_SCIENCE_AND_TOOLS`, `44` `HOANG_FL`, `32` `CLEAR_v6_candidate`, `21` `CLEAR_early_studies`, `16` `CLEAR_v5`, `3` `CLEAR_v5.1`.
   - **Ghi nhận tích hợp `CLEAR v6` (`v6A`, `v6B`, `v6B_75`, `v6C`):** Gồm đủ **7 XMP** (`profiles_xmp/clear_v6/`), **3 LUT `.cube` 33³** (`luts_cube/clear_v6/`), **6 công cụ** (`color_tools/clear_v6/`) và **16 tài liệu/log/bảng số liệu** (`color_science_docs/clear_v6/`) từ `HOANG_A7C_CLEAR_V6_ACR_READY.zip` (`1fdc153b...`) và `HOANG_A7C_CLEAR_V6_LAB.zip` (`9978a179...`, bỏ qua 3 `.cube` trùng SHA-256). Trạng thái: **`CLEAR_v6_candidate` — CHƯA thay thế golden `v5 / v5.1` (`COLOR DESIGN FREEZE: ACTIVE`)**.
3. **Bộ Fixture Tổng Hợp Cho Kiểm Thử Cô Lập (`03_SOURCE_CODE/fixtures/generate_synthetic_fixtures.py`):**
   - Dùng cho kiểm thử đường ống phần mềm cô lập (pipeline smoke test) và CI không phụ thuộc tài sản thương mại; **KHÔNG BAO GIỜ** dùng để đánh giá thẩm mỹ `HOANG CLEAR` hay `HOANG FL`.
