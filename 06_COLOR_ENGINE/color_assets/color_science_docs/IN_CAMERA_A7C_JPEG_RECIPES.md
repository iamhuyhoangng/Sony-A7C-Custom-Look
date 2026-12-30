# Công Thức Màu Trực Tiếp Trên Máy Sony ILCE-7C (Body Ver. 2.00) — Thẻ Menu Thực Chiến

> [!IMPORTANT]
> - **TRẠNG THÁI MENU GỐC SONY:** **`GO`** — 100% thiết lập chính hãng có sẵn trong menu `Picture Profile` / `Creative Style` của Sony ILCE-7C (Ver. 2.00), **KHÔNG đụng chạm firmware, KHÔNG mod máy, KHÔNG cài phần mềm thứ 3**.
> - **AN TOÀN HỆ THỐNG:** **`FIRMWARE ENGINEERING: FROZEN`** · **`REAL CAMERA DEPLOYMENT: NO-GO`**.
> - **NGUYÊN TẮC VÀNG KHI BẮN `RAW + JPEG`:** Cả `PP8` và `PP9` đều dùng gamma **`Still` / `Cine2` giữ nguyên `ISO 100` (0 ISO penalty)**. File JPEG ăn màu đẹp ngay trên màn hình LCD Sony A7C và gửi nhanh điện thoại khách, trong khi file **`.ARW` RAW vẫn sạch 100%** để hậu kỳ khi cần!
> - **NHÃN TRUNG THỰC:** `PP9` là màu **`FL-inspired`** lấy cảm hứng phim cảm xúc — **KHÔNG phải** Sony Creative Look FL gốc của A6700/A7C II (`0% similarity claim`).

---

## 1. Vì Sao Tinh Chỉnh Riêng Cho Màn Hình LCD Sony A7C?

Màn hình LCD sau của Sony A7C có độ tương phản hơi phẳng và hơi ám xanh lục nhẹ ngoài trời nắng, khiến ảnh JPEG gốc dễ trông xỉn/vàng khi đưa khách xem trực tiếp tại hiện trường. Hai công thức `PP8` và `PP9` dưới đây được cân chỉnh sẵn trục **`Color Depth` + `WB Shift` + `Knee`** để:
1. Khử ánh vàng/lục trên da ngay trên LCD A7C -> khách nhìn màn hình là **"wow" ngay**.
2. Giữ váy trắng, mây trời và hoa sáng không bị gãy vùng sáng (`Knee Manual 85% / 80%`).
3. Giữ **`ISO 100` chuẩn** (không bị ép lên ISO 500/800 như S-Log2/S-Log3).

---

## 2. Thẻ Cài Đặt Nhanh `PP8` & `PP9` (Menu -> Camera1 -> Picture Profile)

| Tham số Menu Sony ILCE-7C | **`PP8` — HOANG CLEAR (Màu kiếm tiền)** | **`PP9` — HOANG FL-inspired (Màu cảm xúc)** |
| :--- | :--- | :--- |
| **Mục đích thực chiến** | Chụp khách giao nhanh, chân dung trong trẻo, da sáng hồng hào, váy trắng sạch, trời xanh tươi | Storytelling, nàng thơ, rừng thông/kiến trúc, chiều sâu điện ảnh, xanh lá trầm sang |
| **Base ISO tối thiểu** | **`ISO 100`** (không bị đẩy ISO) | **`ISO 100`** (không bị đẩy ISO) |
| **Black Level** | **`+2`** (bóng sạch, thoáng, không đục) | **`-3`** (neo đen sâu, nổi khối phim) |
| **Gamma** | **`Still`** | **`Cine2`** |
| **Black Gamma** | **`Range: Middle` · `Level: +3`** | **`Range: Narrow` · `Level: -2`** |
| **Knee** | **`Mode: Manual` · `Point: 85%` · `Slope: -2`** | **`Mode: Manual` · `Point: 80%` · `Slope: -3`** |
| **Color Mode** | **`Pro`** | **`Pro`** |
| **Saturation** | **`+5`** | **`-1`** |
| **Color Phase** | **`+1`** (nhích da về hướng hồng hào tươi) | **`0`** |
| **Color Depth** | **`R-2 · G0 · B+2 · C+2 · M+1 · Y-3`** | **`R+1 · G+5 · B+3 · C+2 · M+1 · Y+1`** |
| **Detail** | **`-2`** (da mịn tự nhiên, không gai nét) | **`-3`** (mềm mại chất phim) |
| **White Balance** | **`AWB: White`** | **`Daylight`** hoặc **`AWB: Ambience`** |
| **WB Shift (A-B / G-M)** | **`B1.0 .. B1.5, M0.75 .. M1.0`** | **`A0.5 .. A1.0, M0.5`** |
| **Đo sáng khuyên dùng** | `Multi` hoặc `Highlight`, bù sáng `+0.3` đến `+0.7 EV` | `Multi`, bù sáng `0.0` đến `-0.3 EV` |

> [!TIP]
> **Mẹo đọc nhanh `Color Depth` của Sony:** Số **dương (`+`)** làm màu đó **đậm/trầm hơn**, số **âm (`-`)** làm màu đó **sáng/trong hơn**. Vì vậy `PP8` dùng `R-2, Y-3` để da mặt sáng trong và khử vàng, còn `PP9` dùng `G+5, B+3` để kéo lá thông và bầu trời xuống sâu có chiều sâu phim!

---

## 3. Tinh Chỉnh 1 Dòng Theo 3 Mức Độ (`Commercial` / `Balanced` / `Signature`)

- **Cho `PP8` (HOANG CLEAR — Màu kiếm tiền):**
  - **`Commercial` (mặc định ăn khách):** giữ nguyên bảng chuẩn (`Sat +5`, `Black Level +2`, `WB Shift B1.5 M1.0`).
  - **`Balanced` (tự nhiên đa dụng):** giảm `Saturation -> +3`, `Black Gamma -> +2`, `WB Shift B1.0 M0.75`.
  - **`Signature` (trong rực nổi khối mạnh):** tăng `Saturation -> +6`, `Black Gamma -> +4`, `Color Depth B+3 C+3 Y-4`, `WB Shift B1.5 M1.0`.
- **Cho `PP9` (HOANG FL-inspired — Màu cảm xúc):**
  - **`Commercial` (dễ nhìn cho khách):** giảm sâu bóng nhẹ -> `Black Level -2`, `Black Gamma Narrow -1`, `Saturation 0`, `Color Depth G+4 B+2`.
  - **`Balanced` (cân bằng storytelling chuẩn):** giữ nguyên bảng chuẩn (`Black Level -3`, `Cine2`, `Saturation -1`, `Color Depth G+5 B+3`).
  - **`Signature` (đậm chất nàng thơ / moody):** hạ `Black Level -> -4`, `Black Gamma Narrow -3`, `Saturation -2`, `Color Depth G+6 B+4`, `WB Shift A1.0 M0.5`.

---

## 4. Phương Án Dự Phòng Ngược Sáng Gắt: `Creative Style + DRO Auto`

Khi chụp **ngược nắng gắt ngoài trời** (ví dụ váy trắng ngược sáng, mặt chủ thể nằm trong bóng râm) và anh muốn máy tự kéo vùng tối ngay lập tức bằng **`DRO (D-Range Optimizer)`**:

1. Chuyển **`Picture Profile = Off`** *(bắt buộc, vì Sony ILCE-7C khóa `DRO` khi `Picture Profile` đang bật)*.
2. Bật **`D-Range Optimizer = DRO Auto`** (hoặc `DRO Lv3` khi ngược nắng gắt).
3. Chọn `Creative Style`:
   - **Hướng CLEAR (tươi sáng giao khách):** `Creative Style = Portrait` (`Contrast -1`, `Saturation +1`, `Sharpness -1`) + `AWB: White` (`WB Shift B1.0, M0.75`).
   - **Hướng FL-inspired (có chiều sâu):** `Creative Style = Deep` (`Contrast +1`, `Saturation -1`, `Sharpness -1`) + `AWB: Ambience` (`WB Shift A0.5, M0.5`).

---

## 5. Ghép Đôi Quy Trình Chụp -> Hậu Kỳ Với Bộ Profile Phase 12

| Tình huống làm việc | Cài đặt trên Sony A7C | Profile hậu kỳ tương ứng trong `Phase12_JPEG_First/` |
| :--- | :--- | :--- |
| **Giao nhanh JPG tại chỗ (không qua máy tính)** | Bật **`PP8`** (CLEAR) hoặc **`PP9`** (FL-inspired) -> chụp `RAW + JPEG` -> bắn JPG qua điện thoại | Không cần áp thêm LUT (vì JPG đã ăn màu PP trên máy). Nếu chỉnh file `.ARW` đi kèm, áp **`02_RAW_Match_XMP/`**. |
| **Ưu tiên #1: Hậu kỳ siêu tốc trên OOC JPEG sạch (`PP = Off`)** | Tắt `Picture Profile = Off` (`Creative Style = Standard` hoặc `Portrait`, `DRO Auto`) -> chụp `RAW + JPEG` | Áp **`01_JPEG_First_XMP/`** (1 click ra đúng màu CLEAR v5 hoặc FL-inspired v4 ở `Amount 100%`). |
| **Ưu tiên #2: Cứu sáng / hậu kỳ sâu từ file `.ARW` đồng bộ màu với JPEG** | Bất kỳ chế độ chụp nào miễn có lưu `.ARW` | Áp **`02_RAW_Match_XMP/`** (tự kế thừa nền `Camera Portrait` / `Camera Standard` chuẩn Sony ILCE-7C để bám sát tinh thần bản JPEG-First). |

> [!WARNING]
> **Tránh áp chồng 2 lần (Double-Grade):** Nếu ảnh OOC JPEG đã chụp sẵn với `PP8` hoặc `PP9` (đã đẩy màu/tương phản trên máy), **KHÔNG áp `01_JPEG_First_XMP/` ở mức `100%`** lên chính file JPEG đó (nếu muốn pha thêm nhẹ, chỉ để `Amount 25%–40%`, hoặc dùng file `.ARW` đi kèm với `02_RAW_Match_XMP/`).
