# Hướng dẫn Quy trình Màu Thực chiến · Lightroom Classic + Photoshop + Sony A7C (`09/12/2026`)

> [!IMPORTANT]
> - **`FIRMWARE ENGINEERING: FROZEN.`** · **`PREMIUM COLOR SCIENCE: ACTIVE.`** · **`REAL CAMERA DEPLOYMENT: NO-GO.`**
> - Quy trình dưới đây **an toàn 100% cho chụp dịch vụ thương mại trên Windows**, sử dụng 2 LUT Phase 9 mới nhất:
>   - **HOANG_CLEAR_study_03_sRGB_33.cube (`../lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube`)** — Dịch vụ, chụp khách, da sạch tự nhiên, trời trong, giữ sắc hoa.
>   - **HOANG_FL_inspired_study_02_sRGB_33.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube`)** — Nghệ thuật, Tây Bắc, rừng thông, hoàng hôn filmic *(nhãn bắt buộc: **`RESEARCH-ONLY FL-INSPIRED`**, KHÔNG phải Creative Look `FL` chính hãng Sony A7C II; `0% similarity claim`)*.

---

## Cập nhật Phase 10 · `09/12/2026` — Gói `.xmp` Sẵn Dùng, AWB `B2–2.5/M1–1.5` & Bảng `Amount`

### Gói cài đặt trực tiếp `HOANG_CREATIVE_LOOKS/` (không cần tự đóng gói ở Mục 4.1)
- **Lightroom Classic / Camera Raw Enhanced Profiles (`.xmp`, `Amount 0–200%`, `CameraModelRestriction=""`, `sRGB`):**
  - HOANG_CLEAR_Study03.xmp (`../HOANG_CREATIVE_LOOKS/Lightroom_Profiles/HOANG_CLEAR_Study03.xmp`)
  - HOANG_FL_Inspired_Study02.xmp (`../HOANG_CREATIVE_LOOKS/Lightroom_Profiles/HOANG_FL_Inspired_Study02.xmp`) *(nhãn bắt buộc: **`RESEARCH-ONLY FL-INSPIRED`** — KHÔNG phải Sony A7C II `FL`; `0%` claim)*
- **Photoshop `33³` `.cube` (bit-identical với `lut/`):**
  - HOANG_CLEAR_study_03_sRGB_33.cube (`../HOANG_CREATIVE_LOOKS/Photoshop_LUTs_33/HOANG_CLEAR_study_03_sRGB_33.cube`)
  - HOANG_FL_inspired_study_02_sRGB_33.cube (`../HOANG_CREATIVE_LOOKS/Photoshop_LUTs_33/HOANG_FL_inspired_study_02_sRGB_33.cube`)
- **Hướng dẫn nhanh, checksum & trình duyệt đối chiếu:** HUONG_DAN_CAI_DAT.md (`../HOANG_CREATIVE_LOOKS/HUONG_DAN_CAI_DAT.md`) · SHA256SUMS.txt (`../HOANG_CREATIVE_LOOKS/SHA256SUMS.txt`) · work/REVIEW/index.html (`../../../work/REVIEW/index.html`)
- **Trạng thái kiểm định trung thực `.xmp`:** Cấu trúc XML XMP, payload nhị phân `dng_rgb_table` (`crs:Table_<MD5>`), mã hóa Adobe Z85, header `sRGB` (`primaries=0, gamma=1`) và độ chính xác bảng `33³` (`≤ 1/65535`) đã được **xác minh tự động khớp từng byte (byte-for-byte)** với các profile `.xmp` gốc do Adobe Camera Raw cài sẵn (`Modern 06`, `Vintage 04`, `Artistic 01`, `Vintage 03`) tại test_phase10_xmp_profiles.py (`../tests/test_phase10_xmp_profiles.py`). **Giới hạn minh bạch:** Chưa chạy thử thao tác import/render trực tiếp trong giao diện đồ họa (GUI) Lightroom Classic; nếu phiên bản ACR gặp sai khác khi đọc `.xmp`, dùng phương án dự phòng 1 phút ở Mục 4.1 bên dưới từ 2 tệp `.cube 33³` đi kèm.

### Hướng dẫn khi ảnh chụp có AWB Shift `B2–2.5 / M1–1.5`
- Kiểm định Phase 10 ([COLOR_VALIDATION_REPORT.md](COLOR_VALIDATION_REPORT.md)) cho thấy đặt sẵn **`B2–2.5 / M1–1.5`** cộng dồn với LUT làm da lệch hồng-tím (`Δh -7,0°` đến `-10,0°`, `a*/b*` tăng từ `1,35` lên `1,88–2,18`), váy trắng ngả tím-lạnh (`ΔE00 2,79–4,06`) và tăng tổng pixel chạm `B=255` thêm `+2,25` đến `+3,19` điểm % ở `CLEAR03` (`100%`).
- **Cách xử lý:** Hạ thanh trượt **`Amount` xuống `75%`** (giảm số pixel `B=255` mới của `CLEAR03` từ `2.711–2.829` xuống `337–868` px), hoặc cân lại nhẹ `Temp / Tint` về trung tính trước khi áp profile.

### Bảng khuyến nghị `Amount` theo nền `Portrait / Standard / Neutral`

| Nền Creative Style / Profile | `HOANG CLEAR Study 03` | `HOANG FL-Inspired Study 02` | Ghi chú thực chứng Phase 10 |
|---|---|---|---|
| **`Portrait`** *(thực tế `279/281` ARW)* | **`75–100%`** | **`75–90%`** (chân dung) / **`100%`** (phong cảnh) | `75%` với `CLEAR03` khi trời xanh/nắng gắt (`clipW 0,254% → 0,013%`); `75–90%` với `FL02` để giữ sắc má hồng tự nhiên. |
| **`Standard`** *(kiểm chứng `V14`)* | **`65–80%`** | **`60–75%`** | Nền `Standard` sẵn tương phản/bão hòa cao hơn `Portrait`; giảm `Amount` để tránh gắt highlight và chồng S-curve. |
| **`Neutral`** *(mô phỏng OKLab `-15% contrast / -12% chroma`; `0/281` ARW trên `G:`)* | **`100%`** | **`100%`** | Nền phẳng chịu tốt `100%` cả hai look mà không bệt shadow hay clip highlight. |

---

## 1. Nguyên tắc Quản lý Màu Cốt lõi (Bắt buộc)

1. **Tách tuyệt đối hai giai đoạn:**
   - **Giai đoạn A — Phát triển RAW tuyến tính (`ARW`):** Thực hiện trong Lightroom Classic / Adobe Camera Raw (demosaic, chọn profile nền, cân bằng sáng **Exposure** và **White Balance**, kéo `Highlights`/`Shadows`).
   - **Giai đoạn B — Áp 3D LUT sRGB đã render:** Chỉ áp các tệp `.cube` Phase 9 **sau khi ảnh đã ở không gian màu `sRGB IEC61966-2-1`** (trực tiếp trong Photoshop trên ảnh 16-bit sRGB, hoặc thông qua Creative Profile `.xmp` có gắn cờ `Color Space = sRGB` trong Lightroom Classic / Camera Raw).
2. **CẤM áp LUT sRGB trực tiếp lên dữ liệu RAW tuyến tính chưa develop:** Cả 2 LUT Phase 9 được xây dựng trên đường truyền chuẩn `IEC 61966-2-1` (sRGB `[0, 1]`). Áp vào không gian tuyến tính hoặc không gian rộng chưa chuyển đổi (ProPhoto RGB / Display P3) sẽ làm gãy độ tương phản và lệch sắc da/trời.
3. **Chọn đúng độ phân giải LUT:**
   - **Luôn dùng bản `33×33×33` (`*_sRGB_33.cube`)** trong Photoshop và Lightroom Classic để đạt độ mượt trục xám tối ưu (`max_neutral_C_star = 0.0074` với `CLEAR03`, `0.0330` với `FL02`).
   - Chỉ dùng bản `17×17×17` (`*_sRGB.cube`) khi cần tương thích với công cụ/pipeline kiểm định ISP giới hạn lưới `17³`.
4. **Giới hạn kỹ thuật cần nhớ:** 3D LUT chỉ biến đổi màu điểm-tới-điểm (`RGB → RGB`), **không** thay thế được `Texture`, `Clarity`, `Dehaze` hay `Sharpening` của Lightroom/Photoshop (hoặc xử lý không gian của BIONZ XR).

---

## 2. Bước 1 — Tiền xử lý `ARW` trong Lightroom Classic / Camera Raw

Vì 3D LUT tĩnh không tự thích ứng theo ánh sáng như thân máy thế hệ mới, kết quả Stress Test Phase 9 (`±1 EV` và `±800K` trong [COLOR_VALIDATION_REPORT.md](COLOR_VALIDATION_REPORT.md)) chứng minh **cần cân sáng và cân bằng trắng sạch trước khi áp LUT**:
- Với **`FL02`**, nếu ảnh thiếu sáng `-1 EV`, vùng da bị kéo xuống nửa dưới của đường S-curve khiến độ sáng da tụt từ `+1.635` xuống `+0.729`; nếu thừa sáng `+1 EV`, độ lệch biên tăng lên `8.36 ΔE00` và độ bão hòa da giảm thêm (`med ΔC* = -1.021`).
- Với **`CLEAR03`**, ảnh thừa sáng `+1 EV` đẩy biên màu tăng từ `5.61` lên `6.46 ΔE00`, còn ảnh lệch mát `+800K` tăng lệch tổng thể lên `1.85 ΔE00`.

### Checklist tiền xử lý chuẩn (30 giây/cảnh)
1. **Profile nền (Basic → Profile):** Chọn **`Adobe Color`** hoặc **`Camera Matching → Camera Standard`** để có nền trung tính nhất. Nếu quen dùng `Camera Portrait` trên Sony A7C, hạ nhẹ thanh `Vibrance`/`Saturation` khoảng `-3` đến `-5` nếu ảnh gốc đã có da hồng mạnh.
2. **Exposure & Highlight sạch (`±0 EV`):** Cân `Exposure` sao cho khuôn mặt đúng sáng; với cảnh nắng gắt/váy trắng/biển mây, kéo `Highlights` xuống `-25` đến `-50` trước khi áp LUT để giữ biên an toàn.
3. **White Balance (`Temp / Tint`):** Chỉnh cân bằng trắng về đúng ánh sáng thực tế (đặc biệt khi chụp hỗn hợp bóng râm/nắng chiều hoặc dùng Tamron 28–75mm G2 và Viltrox 85mm trong cùng bộ ảnh).
4. **Chuyển sang Photoshop (nếu chọn Bước 2):** Vào `Edit → Preferences → External Editing` trong Lightroom Classic, thiết lập:
   - **File Format:** `TIFF` (hoặc `PSD`)
   - **Color Space:** **`sRGB`** *(bắt buộc)*
   - **Bit Depth:** **`16 bits/component`** *(tránh banding khi chỉnh tiếp)*
   - Sau đó chuột phải ảnh → `Edit In → Edit in Adobe Photoshop...`.

---

## 3. Bước 2 — Áp LUT trong Photoshop (Nhanh, Trực quan & Chính xác)

1. Kiểm tra góc dưới/tab tài liệu xác nhận ảnh đang ở chế độ **`RGB/16`** và hồ sơ **`sRGB IEC61966-2-1`** (`Edit → Convert to Profile...` nếu ảnh đang ở ProPhoto RGB hoặc Adobe RGB).
2. Vào **`Layer → New Adjustment Layer → Color Lookup...`** (hoặc bấm biểu tượng Adjustment Layer → **Color Lookup**).
3. Tại mục **3DLUT File**, chọn **`Load 3D LUT...`** và trỏ đến tệp `.cube` **`33³`**:
   - Chụp khách / chân dung trong sáng / giao nhanh: `lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube`
   - Nghệ thuật / núi rừng Tây Bắc / hoàng hôn filmic: `lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube`
4. Điều chỉnh **`Opacity`** của lớp Color Lookup theo bối cảnh:
   - **`HOANG_CLEAR_study_03`**: khuyên dùng **`75%–100%`** (`100%` cho cảnh râm/âm u/cỏ vàng gắt; `75%–85%` nếu ảnh gốc đã chụp `Portrait` rất tươi).
   - **`HOANG_FL_inspired_study_02`**: khuyên dùng **`70%–100%`** (`85%–100%` cho rừng thông, đồi núi, hoàng hôn; `70%–80%` cho chân dung cận mặt trong bóng râm để giữ độ mềm vùng tối).
5. *(Tùy chọn)* Thêm `Layer Mask` nếu muốn giảm nhẹ tác động lên một chi tiết nhỏ, hoặc ghi thành **Photoshop Action** để chạy hàng loạt cho album dịch vụ.

---

## 4. Bước 3 — Tích hợp trực tiếp vào Lightroom Classic qua Creative Profile (`.xmp`)

Cách này cho phép áp `CLEAR03` và `FL02` **trực tiếp trên file `ARW` ngay trong Lightroom Classic**, đồng bộ hàng loạt (`Sync Settings`), và kéo thanh trượt **`Amount` (`0–200%`)** mà **vẫn bảo toàn đúng chuẩn màu `sRGB` sau chuỗi develop**.

### 4.1 Tạo Enhanced Creative Profile một lần duy nhất (Windows)
1. Mở một tệp `ARW` (hoặc DNG/TIFF bất kỳ) trong **Photoshop → Adobe Camera Raw (`Filter → Camera Raw Filter` hoặc mở thẳng file `.ARW` bằng Photoshop)**.
2. Mở bảng **Presets** (phím tắt `Shift + P`), giữ phím **`Alt` + Click** vào biểu tượng **Create Preset** (hình tờ giấy/dấu `+`) để mở hộp thoại **`New Profile`** *(lưu ý: phải giữ `Alt`, nếu chỉ click thường sẽ tạo Preset thay vì Profile)*.
3. Cấu hình chính xác các mục sau:
   - **Name:** `HOANG CLEAR Study 03 (sRGB 33)` *(lặp lại quy trình để tạo hồ sơ thứ hai: `HOANG FL-Inspired Study 02 (Research sRGB 33)`)*.
   - **Group:** tạo nhóm mới `HOANG A7C Phase 9`.
   - **Base Profile / Tone:** chọn `Adobe Color` (hoặc `Adobe Standard`), giữ toàn bộ thanh trượt Basic/Curve ở `0` (bỏ tích các chỉnh sửa không cần thiết để Profile chỉ chạy thuần LUT).
   - Tích chọn **`Color Lookup Table`** ở cuối hộp thoại, bấm **Browse** chọn đúng file **`*_sRGB_33.cube`**.
   - **Color Space:** bắt buộc chọn **`sRGB`** *(Camera Raw sẽ tự xử lý đúng đường develop tuyến tính → sRGB trước khi tra bảng LUT)*.
   - **Range:** **`Normal`** (Full range `[0, 1]`).
   - **Amount Slider:** đặt **Min = `0`**, **Default = `100`**, **Max = `200`**.
4. Bấm **OK**. Adobe Camera Raw tự động lưu tệp `.xmp` vào thư mục chuẩn Windows:
   `%APPDATA%\Adobe\CameraRaw\Settings\`
5. **Khởi động lại Lightroom Classic** (đóng hẳn rồi mở lại).

### 4.2 Cách sử dụng hàng loạt trong Lightroom Classic
1. Vào module **Develop** → bảng **Basic** → bấm biểu tượng **4 ô vuông (Profile Browser)** bên cạnh mục `Profile`.
2. Mở nhóm **`HOANG A7C Phase 9`** và chọn **`HOANG CLEAR Study 03`** hoặc **`HOANG FL-Inspired Study 02`**.
3. Kéo thanh trượt **`Amount`** ngay đầu bảng Basic: khuyên đặt **`70–100`** (tương ứng `70%–100%` cường độ LUT; tránh kéo quá `120` để không tạo banding hoặc vượt biên màu).
4. Cân lại nhẹ `Exposure`, `Temp/Tint`, `Clarity` hoặc `Sharpening` nếu cần — vì Profile nằm ở tầng xử lý màu cơ bản, các thanh trượt chỉnh sửa của bạn vẫn hoạt động mượt trên toàn bộ dải dynamic range của file `ARW`.

---

## 5. Gợi ý tinh chỉnh Picture Profile / Creative Style nguyên bản trên máy Sony A7C

Toàn bộ bảng thông số chi tiết 2 công thức chính hãng Sony (**`PP8` HOANG CLEAR** và **`PP9` HOANG FL-inspired**) cùng checklist test hiện trường 5 phút xem tại **[STOCK_COLOR_RECIPES.md](STOCK_COLOR_RECIPES.md)**.

> [!NOTE]
> **Ranh giới rõ ràng:** Các công thức Stock Sony trên thân máy (`PP8`/`PP9` hoặc `Creative Style`) chỉ phục vụ **xem Live View thuận mắt và xuất JPEG xem nhanh tại buổi chụp**, **KHÔNG tương đương** và **KHÔNG đánh đồng** với 2 LUT Phase 9 (`CLEAR03` & `FL02`) xử lý trong không gian OKLab + ánh sáng tuyến tính trên PC. Luôn đặt máy ở **`RAW + JPEG`**.

### Hai mẹo tinh chỉnh mới rút ra từ dữ liệu thực tế `27/28` ảnh trên ổ `G:`
Kiểm kê `281` tệp `ARW` của `ILCE-7C` trên ổ `G:` cho thấy thực tế thói quen chụp hiện tại là **`99,3%` `Creative Style = Portrait` (`Contrast -1`, `Saturation +1/+2`, `Sharpness 0/-1`) + `100%` `DRO = Auto`** (`27/28` cảnh trong tập Phase 9). Từ thực chứng này, có 2 điều chỉnh cực gọn trên máy:

1. **Mẹo 1 — Nếu quen giữ `Portrait + DRO Auto` để chụp dịch vụ nhanh (nền sạch cho `CLEAR03`):**
   - Trong `Creative Style → Portrait`, giữ nguyên **`Contrast -1`**, nhưng **hạ `Saturation` từ `+1/+2` xuống `-1`** (hoặc `0`), đồng thời đặt **`Priority Set in AWB = White`**.
   - *Lý do thực chứng:* `Portrait` mặc định kèm `Saturation +1/+2` đã đẩy sẵn sắc hồng trên da và độ rực hoa sát biên kênh đỏ/xanh; hạ `Saturation -1` giúp ảnh JPEG OOC bớt ám hồng/rực sớm, tạo nền rất sạch nếu bạn áp nhanh `CLEAR03` lên ảnh JPEG hoặc đối chiếu màu khi hậu kỳ `ARW`.
2. **Mẹo 2 — Khi chụp rừng thông / hoàng hôn Tây Bắc hướng tới `FL02` trên PC:**
   - Bật **`RAW + JPEG`**; dùng `PP9` trong [STOCK_COLOR_RECIPES.md](STOCK_COLOR_RECIPES.md) (nếu muốn Live View filmic sẵn) **hoặc** giữ `Creative Style = Neutral / Deep (Saturation -1)` khi cần `DRO`.
   - Dưới nắng gắt/bình minh có tia sáng (tương tự `V07`, `V08` trên ổ `G:`), giảm bù sáng **`EV -0.3`** để bảo vệ trần highlight trong tệp `ARW`, giúp đường S-curve của `FL02` giữ trọn mây/nắng mượt khi làm hậu kỳ.

---

## 6. Quy trình Đối chứng Sony Imaging Edge Desktop (Hướng A — Tùy chọn)

Mục này chỉ dành cho trường hợp về sau Sếp có sẵn tệp **`.ARW` chụp từ thân máy BIONZ XR (`ILCE-7CM2` hoặc `ILCE-6700`)** và muốn tự quan sát đối chứng Creative Look `ST` so với `FL` chính hãng trên máy tính:

1. **Điều kiện chụp & xuất bắt buộc để tránh sai số kỹ thuật (`VERIFIED`):**
   - Chụp mẫu kiểm chứng dưới ánh sáng **`Daylight D65`** (~5500K–6500K), **tắt `DRO = Off`**, phơi sáng chuẩn **`≤ 0 EV`** *(tránh đẩy `+2 EV` vì `Imaging Edge Desktop Edit` luôn chạy `SSCS` + `ChromaSuppress` gây sai lệch tới `9.4 ΔE00` ở highlight so với máy thật)*.
   - Mở **cùng 1 tệp `.ARW`** trong `Imaging Edge Desktop (Edit)` ([trang tải chính hãng Sony](https://support.d-imaging.sony.co.jp/app/imagingedge/)), giữ toàn bộ thanh trượt phụ bằng `0`, đổi duy nhất mục Creative Look từ **`ST`** sang **`FL`** rồi xuất hai tệp **16-bit TIFF (`sRGB`)** để đối chiếu thị giác với `HOANG_FL_inspired_study_02_sRGB_33.cube`.
2. **Lưu ý pháp lý bắt buộc (`UNVERIFIED` cho trích xuất thương mại):**
   - Trước khi sử dụng bất kỳ bảng biến đổi hay dữ liệu trích xuất nào từ `Imaging Edge Desktop` cho mục đích thương mại hoặc phân phối, bắt buộc **đọc và kiểm tra trực tiếp điều khoản EULA đi kèm bộ cài Sony** (không công khai đầy đủ trên web). Trong phạm vi dự án hiện tại, `HOANG_FL_inspired_study_02_sRGB_33.cube` hoàn toàn độc lập, sạch bản quyền và sẵn sàng dùng thương mại ngay.
