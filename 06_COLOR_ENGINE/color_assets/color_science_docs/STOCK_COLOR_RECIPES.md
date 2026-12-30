# Công thức màu gốc Sony ILCE-7C · Thực chiến ngay (`09/12/2026`)

> **Trạng thái: `GO` 100% · Chính hãng Sony · Không mod · Không cắm USB · Không rủi ro thẻ SD.**
> Mọi thông số dưới đây sử dụng thuần túy tính năng tích hợp sẵn trong firmware gốc của **Sony ILCE-7C (A7C đời 1, BIONZ X)** theo tài liệu hãng [Sony ILCE-7C Help Guide · Picture Profile (TP0002722127)](https://helpguide.sony.net/ilc/2020/v1/en/contents/TP0002722127.html). Có thể phục hồi nguyên bản bằng lệnh `Reset` trong menu bất kỳ lúc nào.

---

## 1. Quy tắc bắt buộc trên Sony ILCE-7C trước khi cài đặt (`VERIFIED`)

1. **A7C đời 1 KHÔNG có `S-Cinetone`, `709tone` hay Creative Look `FL`:** Đây là các hồ sơ màu trên thế hệ BIONZ XR (A7C II / A7S III / A7 IV). Mọi công thức dưới đây tối ưu trực tiếp trên **Picture Profile (`PP1–PP10`)** và **Creative Style** sẵn có của ILCE-7C.
2. **Picture Profile khóa `Creative Style` và đặt `DRO/Auto HDR = Off`:**
   - Khi chọn `PP1..PP10`, máy sẽ tự khóa mục `Creative Style` và tắt `DRO`. Nếu bạn chụp cảnh **ngược sáng gắt cần `DRO Auto`**, hãy chuyển sang **Biến thể Creative Style** đi kèm ở mỗi công thức (đặt `Picture Profile = Off`).
3. **Chọn `Gamma = Still` / `Movie` / `Cine2` để giữ nguyên ISO 100:**
   - Tuyệt đối không dùng `S-Log2` / `S-Log3` cho JPEG dịch vụ nhanh vì sẽ đẩy base ISO tối thiểu lên cao (`ISO 500–800`) và làm khó nhìn trên EVF nếu không gắn LUT màn hình. `Still`, `Movie`, và `Cine2` giữ nguyên **`ISO 100`** bình thường.
4. **Quy ước dấu `Color Depth` của Sony (`VERIFIED`):**
   - Số **dương (`+1 .. +7`)** = màu **đậm hơn, sâu hơn, tối/chắc màu hơn** (giảm độ sáng của vùng màu đó).
   - Số **âm (`-1 .. -7`)** = màu **sáng hơn, nhạt/trong hơn, thanh thoát hơn**.
5. **Quy ước `Color Phase`:**
   - Giá trị **âm (`-1 .. -7`)** = dịch nhẹ sang sắc **lục / mát sạch** (giảm ám đỏ/vàng quá tay trên da).
   - Giá trị **dương (`+1 .. +7`)** = dịch sang sắc **đỏ / hồng ấm**.
6. **Ảnh hưởng lên file `RAW (ARW)`:**
   - `Picture Profile` tác động trực tiếp lên **Live View (EVF/LCD) và file JPEG** xuất tại máy, **KHÔNG làm hỏng dữ liệu cảm biến trong file `ARW`** (bạn vẫn mở `ARW` trên Lightroom/Photoshop để chỉnh màu lại từ đầu bình thường; chỉ lưu ý thanh đo sáng/histogram trên máy sẽ đọc theo gamma của PP đang bật).

---

## 2. Công thức 1 · `HOANG CLEAR` (Stock A7C — Picture Profile)

**Mục đích sử dụng:** Chụp dịch vụ, khách du lịch, chân dung ngoài trời & tiệc sáng nhẹ. Da sáng sạch tự nhiên, hạn chế ám vàng đặc trưng của Sony đời cũ, trời xanh thiên cyan nhẹ, giữ sạch váy trắng và sắc hoa hồng/tím, highlight mềm, shadow sạch dễ giao ảnh ngay.

### 2.1 Bảng thông số Picture Profile (khuyên lưu vào `PP8` hoặc `PP1` tùy slot trống)

| Mục trong Menu `Picture Profile` | Giá trị cài đặt | Giải thích tác dụng thực tế |
|---|---|---|
| **Black Level** | **`+2`** | Nâng nhẹ chân vùng tối để tóc/áo tối sạch sẽ, không bị bệt đen hoặc bạc xám. |
| **Gamma** | **`Still`** *(hoặc **`Cine2`** khi nắng gắt)* | `Still` giữ độ tương phản ảnh tĩnh quen thuộc và **ISO 100**. Đổi sang `Cine2` nếu chụp ngoài trời nắng gắt cần giữ chi tiết váy trắng/mây tốt hơn (vẫn giữ **ISO 100**). |
| **Black Gamma** | **Range: `Middle` · Level: `+2`** | Mở nhẹ phần shadow trung gian trên khuôn mặt khi chụp ngược sáng nhẹ hoặc dưới bóng râm. |
| **Knee** | **Mode: `Manual` · Point: `85%` · Slope: `-2`** | Làm dịu điểm chuyển tiếp highlight trên gò má nắng, voan/váy trắng để không bị cháy gắt đột ngột. |
| **Color Mode** | **`Pro`** | Tách dải màu sạch và trung tính nhất trên BIONZ X, ít bị ngả vàng-nâu trên da hơn `Still`/`Movie`. |
| **Saturation** | **`+2`** | Tăng độ tươi vừa phải cho cảnh ngoài trời trong trẻo mà không bết màu. |
| **Color Phase** | **`-1`** | Giảm nhẹ sắc đỏ-cam dư, làm nền da sạch hơn. |
| **Color Depth** | **`R -1 · G 0 · B +1 · C +1 · M 0 · Y -2`** | `R -1` giúp da sáng hồng tự nhiên; `Y -2` **khử ám vàng trên da & váy trắng**; `B +1, C +1` làm trời xanh sâu nhẹ thiên cyan; `G 0, M 0` giữ tự nhiên lá và hoa hồng/tím. |
| **Detail** | **Level: `-2` · Mode: `Auto`** | Làm mịn bề mặt da tự nhiên, tránh gắt viền tóc/áo ren. |

- **Gợi ý Cân bằng trắng (`WB`):** Đặt **`AWB`** với **`Priority Set in AWB = White`** (khử ám vàng đèn/nắng nhẹ). Nếu dùng ống **Tamron 28–75mm G2** dưới nắng gắt thấy hơi ấm, nhích nhẹ WB Shift khoảng **`B0.5` đến `B1`, `M0.25`** (chỉ chỉnh theo cảnh thực tế, không khóa cứng một thông số cho mọi nguồn sáng).

### 2.2 Biến thể nhanh giữ được `DRO Auto` (khi chụp ngược sáng gắt)
- Tắt `Picture Profile = Off`.
- **Creative Style:** **`Clear`** (hoặc **`Portrait`** khi chụp cận mặt) → **`Contrast -1`**, **`Saturation 0`**, **`Sharpness 0`**.
- **DRO:** **`Auto`** · **Priority Set in AWB:** **`White`**.

---

## 3. Công thức 2 · `HOANG FL-inspired` (Stock A7C — Picture Profile)

> **Nhãn định danh bắt buộc:** Đây là công thức **`FL-inspired` nguyên bản trên máy Sony A7C đời 1** để đạt chất ảnh filmic giàu chiều sâu, **KHÔNG phải** Creative Look `FL` chính hãng của Sony A7C II.

**Mục đích sử dụng:** Chụp storytelling, chân dung nghệ thuật, cảnh núi rừng Tây Bắc, bản làng và buổi chiều hoàng hôn. Highlight cuộn mềm kiểu film, mảng xanh lá đậm sâu giàu chất thơ, tương phản chắc nhưng không nuốt chi tiết shadow, bão hòa dịu tinh tế và không đẩy teal-orange cực đoan.

### 3.1 Bảng thông số Picture Profile (khuyên lưu vào `PP9` hoặc `PP2` tùy slot trống)

| Mục trong Menu `Picture Profile` | Giá trị cài đặt | Giải thích tác dụng thực tế |
|---|---|---|
| **Black Level** | **`-2`** | Tăng độ chắc và chiều sâu vùng tối kiểu film mà chưa gây bệt chi tiết. |
| **Gamma** | **`Cine2`** | Đường gamma kinh điển trên BIONZ X cho highlight roll-off mượt ở mây/trời Tây Bắc và vẫn giữ nguyên **ISO 100**. |
| **Black Gamma** | **Range: `Narrow` · Level: `-1`** | Giữ độ đằm phần tối sâu nhưng không làm tối sầm khuôn mặt hay trang phục thổ cẩm tối màu. |
| **Knee** | **Mode: `Manual` · Point: `80%` · Slope: `-3`** | Cuộn dịu vùng sáng mạnh từ 80% trở lên, cho chất highlight mềm mại kiểu phim. |
| **Color Mode** | **`Pro`** *(hoặc **`Cinema`** nếu muốn trầm ấm hơn)* | `Pro` giữ màu da thật khi chụp cả người lẫn cảnh; chọn `Cinema` nếu muốn không khí trầm cổ điển hơn (lưu ý `Cinema` hơi ấm vàng hơn `Pro`). |
| **Saturation** | **`-4`** | Hạ bão hòa chung về mức dịu mắt tinh tế của phong cách filmic, tránh rực gắt. |
| **Color Phase** | **`-1`** | Giữ vùng trung tính sạch, hạn chế ám cam quá đà khi nâng chiều sâu màu. |
| **Color Depth** | **`R +1 · G +3 · B +2 · C +1 · M +1 · Y +1`** | **`G +3` làm mảng lá rừng và ruộng bậc thang sâu/đằm rõ rệt**; `B +2, C +1` làm nền trời trầm sâu không gắt; `R +1, M +1, Y +1` tăng độ đằm cho trang phục thổ cẩm, hoa và ánh nắng chiều. |
| **Detail** | **Level: `-3` · Mode: `Auto`** | Giảm nét điện tử, giữ độ chuyển khối mềm kiểu phim. |

- **Gợi ý Cân bằng trắng (`WB`):** Ngoài trời Tây Bắc/hoàng hôn đặt **`Daylight (5500K)`** hoặc **`AWB: Ambience`**, có thể nhích nhẹ **`A1, G0.5`** để lấy chất ấm dịu núi rừng. Khi chụp chân dung trong nhà hoặc dưới ánh đèn hỗn hợp, đưa WB Shift về **`0, 0`** để giữ da chuẩn.

### 3.2 Biến thể nhanh giữ được `DRO Lv1` (khi cần thao tác tối giản)
- Tắt `Picture Profile = Off`.
- **Creative Style:** **`Deep`** (hoặc **`Neutral`**) → **`Contrast +1`**, **`Saturation -1`**, **`Sharpness -1`**.
- **DRO:** **`Lv1`** hoặc **`Off`**.

---

## 4. Quy trình hậu kỳ kết hợp trên PC (`ARW` + `.cube` dự án)

1. Đặt máy ở chế độ **`RAW + JPEG`** (thẻ UHS-I V30/V60 hoặc chia thẻ tùy nhu cầu) với 1 trong 2 PP trên để khách/mẫu xem Live View và nhận JPEG xem ngay đẹp, đúng tinh thần ảnh cuối.
2. Khi về máy tính làm ảnh chất lượng cao từ file **`ARW` gốc**:
   - Đọc bộ ảnh đã render sẵn ở **`work/phase5-preview/review_gallery.html`** để chọn gu `50% / 75% / 100%`.
   - Áp HOANG_CLEAR_study_02_sRGB.cube (`../lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube`) (dịch vụ trong sáng) hoặc nghiên cứu HOANG_FL_inspired_research_01_sRGB.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube`) (filmic nghiên cứu) trong Lightroom Classic / Photoshop (kèm `tools/look_lab.py` trên bản export sRGB).

---

## 5. Checklist Test Hiện Trường 5 Phút (100% Menu Hãng)

Thực hiện trước khi dùng cho buổi chụp khách chính thức:

1. **Chuẩn bị (1 phút):** Gắn lần lượt **Tamron 28–75mm G2** và **Viltrox 85mm F2.0** lên máy, bật **`RAW + JPEG`** và **`Setting Effect = ON`**.
2. **Thiết lập (2 phút):** Lưu Công thức 1 vào **`PP8`** và Công thức 2 vào **`PP9`** (tìm `PP` đang trống; ghi nhớ cách bấm `Reset` ở dòng cuối trang PP để về mặc định nếu cần).
3. **Chụp đối chứng 1 cảnh ngoài trời có da người + áo trắng + lá cây + trời (1 phút):**
   - Shot 1: `PP = Off` (`Creative Style = Standard`) để làm mốc.
   - Shot 2: `PP8` (`HOANG CLEAR`), đo xem áo trắng có bị cháy không (`Point 85%`) và da có còn hơi vàng dưới Tamron không → nếu còn hơi vàng, hạ **`Y`** từ `-2` xuống **`-3`**; nếu da hơi tái, tăng **`R`** từ `-1` về **`0`**.
   - Shot 3: `PP9` (`HOANG FL-inspired`), kiểm tra độ sâu màu xanh lá (`G +3`) và shadow vùng tóc (`Black Level -2`) → nếu shadow hơi gắt dưới nắng trưa, nâng `Black Level` lên **`-1`** hoặc **`0`**.
4. **Kiểm tra lại trên PC (1 phút):** Mở cả `JPEG` từ máy và `ARW` gốc trên Lightroom để xác nhận dữ liệu RAW không bị mất chi tiết vùng sáng/tối và mức phơi sáng Live View phù hợp thói quen đo sáng của bạn.
