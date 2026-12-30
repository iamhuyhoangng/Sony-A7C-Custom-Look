# Tầm Nhìn Sản Phẩm & Triết Lý Nhiếp Ảnh (`PRODUCT_VISION_BY_HOANG.md`)

> **KHÓA QUẢN TRỊ BẮT BUỘC (GOVERNANCE LOCKS — BẤT BIẾN)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO`

Tài liệu này khóa chặt "ngọn hải đăng sản phẩm" (Product North Star) từ góc nhìn người dùng thật — nhiếp ảnh gia **Nguyễn Huy Hoàng (William)** — để mọi kỹ sư phần mềm, nhà nghiên cứu màu và hệ thống AI tiếp quản không bao giờ đánh mất mục đích thực chiến đằng sau các dòng mã và bảng chỉ số.

---

## 1. Chân Dung Người Dùng & Bộ Thiết Bị Thực Tế

- **Nhiếp ảnh gia:** Nguyễn Huy Hoàng (William) — chuyên chụp dịch vụ ngoại cảnh, chân dung và kể chuyện bằng hình ảnh (storytelling).
- **Thân máy mục tiêu:** **Sony ILCE-7C** (A7C đời 1, bộ xử lý BIONZ X; bối cảnh nghiên cứu liên quan đến phân nhánh `ILCE-7C FW 2.03` và thực tế thân máy gốc được ghi nhận tại dự án là thân máy kiếm sống duy nhất của anh).
- **Hệ ống kính chính:**
  - **Tamron 28-75mm F2.8 G2** — ống kính đa dụng chủ lực khi di chuyển liên tục ngoài trời.
  - **Ống kính chân dung tiêu cự cố định (như 85mm)** — chụp đặc tả khuôn mặt, xóa phông mềm và bắt cảm xúc cận cảnh.
- **Đặc thù bối cảnh chụp:**
  - Chân dung ngoại cảnh **Tây Bắc**, phong cách **nàng thơ**, **storytelling**.
  - Môi trường ánh sáng biến thiên phức tạp: **đồi thông**, **đồi chè**, **suối và thác nước**, **hoàng hôn**, bóng râm xen nắng gắt.
  - Chủ thể & trang phục đa dạng: **áo dài**, **quân phục**, **couple**, váy trắng/voan sáng và đặc biệt là **makeup nữ** (phấn nền, má hồng, màu son môi dễ bị biến sắc khi màu lệch trục).

---

## 2. Thói Quen Tác Nghiệp Hiện Trường (Real Field Workflow)

Bất kỳ giải pháp kỹ thuật nào không khớp với 5 thói quen thực tế sau đều bị coi là thất bại về mặt sản phẩm:

1. **Luôn chụp `RAW + JPEG`:** File JPEG dùng để xem nhanh, cho khách kiểm tra ngay và giao ảnh sớm; file `.ARW` (RAW) là "bảo hiểm" tuyệt đối để cứu sáng, cân màu sâu hoặc hậu kỳ thương mại khi cần.
2. **Thường xuyên dùng `Auto White Balance (AWB)`:** Khi tác nghiệp dịch vụ ngoài trời, nhiếp ảnh gia không thể đứng lại đo gray card hay chỉnh Kelvin thủ công cho từng bước di chuyển.
3. **Di chuyển liên tục qua nhiều vùng sáng và bối cảnh:** Từ nắng gắt đồi chè sang bóng râm rừng thông, từ bờ suối lạnh sang ánh nắng xiên hoàng hôn chỉ trong vài phút. Màu sắc phải đủ ổn định trước biến thiên ánh sáng thực tế.
4. **Rút ngắn tối đa thời gian hậu kỳ:** Mục tiêu kinh tế cốt lõi là giảm gánh nặng ngồi chỉnh tay hàng trăm ảnh trên máy tính sau mỗi buổi chụp mà vẫn giữ chất lượng thương mại đồng đều.
5. **Khách hàng xem và chọn ảnh trực tiếp trên màn hình LCD máy ảnh:** Đây là điểm chạm quyết định trải nghiệm dịch vụ. Nếu ảnh hiển thị trên LCD Sony A7C bị ám vàng/lục hoặc xỉn tối, khách sẽ mất cảm hứng ngay tại buổi chụp — kể cả khi file RAW về nhà có thể cứu được.

---

## 3. Bốn Mục Tiêu Cốt Lõi Của Sản Phẩm

| # | Mục tiêu sản phẩm | Tiêu chuẩn cảm nhận thực tế |
| :---: | :--- | :--- |
| **1** | **OOC JPEG đẹp ngay từ máy ảnh** | Ảnh JPEG xuất trực tiếp đủ sạch, trong, có gu thẩm mỹ rõ ràng để khách xem trên LCD là ưng ngay và có thể gửi xem nhanh mà không cần qua nhiều bước chỉnh sửa. |
| **2** | **Live View phản ánh đúng tinh thần Look kỳ vọng** | Những gì nhiếp ảnh gia nhìn thấy khi ngắm chụp trên LCD/EVF khớp với hướng màu của ảnh JPEG ghi ra, giúp canh sáng và bố cục tự tin. |
| **3** | **Bảo toàn nguyên vẹn 100% dữ liệu RAW (`.ARW`)** | Tuyệt đối không phá hủy hay làm sai lệch dữ liệu cảm biến RAW; luôn duy trì đường lùi an toàn cho hậu kỳ chuyên sâu. |
| **4** | **Màu có cá tính nhưng vẫn tự nhiên** | Không nhợt nhạt đơn điệu như màu phẳng thiếu sức sống, nhưng cũng không gắt điện tử, không làm hỏng tông da hay bóp méo trang phục/makeup của khách. |

---

## 4. Hai Creative Look Cốt Lõi (Định Vị Thẩm Mỹ)

Dự án thống nhất đóng băng thiết kế xoay quanh **đúng 2 Creative Look** bổ trợ lẫn nhau (cùng trạng thái `STOCK / OFF` nguyên bản):

### 4.1 `HOANG CLEAR` — Nền Thương Mại Hằng Ngày & Dịch Vụ Giao Nhanh
- **Bản chất:** Sạch sẽ, trung tính, hơi mát nhẹ tạo cảm giác trong trẻo hiện đại, nhưng **ổn định Tint** và **tuyệt đối không ngả lạnh tím/magenta**.
- **Da & Makeup nữ:** Da sáng tự nhiên, hồng hào khỏe khoắn; ưu tiên cao nhất là **bảo toàn trung thực lớp makeup nữ** (không làm lệch sắc son môi, má hồng, phấn nền giữa mặt và cổ).
- **Mốc neo thẩm mỹ (Aesthetic Anchor):** **`Sony Camera Matching Light`** là chuẩn tham chiếu thẩm mỹ định hướng cho độ trong, độ sáng da và cảm giác nhẹ nhàng của `HOANG CLEAR` (lưu ý kỹ thuật: không đồng nhất cơ học Adobe Camera Matching Light với Creative Style Light trong ISP máy ảnh).
- **Vai trò:** Look dùng hằng ngày cho đa số bộ ảnh dịch vụ, chân dung khách, áo dài, váy trắng và cảnh ánh sáng phức tạp.

### 4.2 `HOANG FL` — Chiều Sâu Điện Ảnh & Kể Chuyện (`FL-inspired`)
- **Bản chất:** Lấy cảm hứng từ tinh thần **Sony FL hiện đại** (nhấn mạnh quy chuẩn trung thực: luôn gắn nhãn kỹ thuật **`FL-inspired`**, không tuyên bố sao chép hay tương đương 1:1 với Creative Look `FL` chính hãng trên thế hệ BIONZ XR).
- **Thẩm mỹ:** Giàu chiều sâu filmic và cảm xúc storytelling; kiểm soát chặt độ bão hòa tổng thể cùng sắc xanh lá (đồi thông, rừng núi) và xanh dương (trời, suối), **tránh xa kiểu ám teal-orange rập khuôn/công nghiệp**.
- **Chính sách RAW tách biệt:** Ở bản đóng băng hiện tại, `HOANG FL` áp dụng chính sách **`Strict JPEG-ONLY`** (không mở rộng XMP RAW song song), tập trung trọn vẹn cho chất ảnh filmic trên nhánh JPEG/Look.
- **Vai trò:** Dành cho các bộ ảnh nàng thơ, rừng thông Tây Bắc, hoàng hôn, quân phục và khung hình cần chiều sâu cảm xúc.

---

## 5. Đích Đến Cuối Cùng & Nguyên Tắc An Toàn Phần Cứng Tuyệt Đối

### 5.1 Đích Đến Là Sony A7C — Ứng Dụng PC Chỉ Là Phương Tiện
- **Đích đến cuối cùng (Final Destination):** Trải nghiệm trực tiếp trên **màn hình LCD và quy trình bấm máy của Sony ILCE-7C** (chọn Look nhanh, Live View phản ánh màu, chụp `RAW + JPEG` ổn định, bảo vệ ảnh/thẻ nhớ an toàn).
- **Vai trò của PC App & LCD Simulator (`03_SOURCE_CODE/04_LCD_SIMULATOR/`):** Là môi trường **R&D, kiểm chứng thuật toán màu, thiết kế giao diện LCD 640×480, kiểm thử hợp đồng an toàn dữ liệu và hỗ trợ hậu kỳ**. Không ai trong dự án được phép coi việc đạt `PASS OFFLINE` trên PC là đã hoàn thành sản phẩm trên máy ảnh thật (`BODY VERIFIED = 0/18`).

### 5.2 An Toàn Phần Cứng Là Ưu Tiên Số 1 Không Thể Thương Lượng
- **Ràng buộc sinh kế thực tế:** William hiện chỉ có **MỘT thân máy Sony A7C chính duy nhất** để đi chụp kiếm sống và phục vụ khách hàng.
- **Hệ quả kỹ thuật bắt buộc:**
  1. **Cấm tuyệt đối** thử nghiệm mã firmware chưa kiểm chứng, nạp `.mod`/`.ko` rủi ro, ghi đè Flash/NVRAM hoặc nâng cấp firmware một chiều lên thân máy kiếm sống.
  2. Mọi bước tiến sang phần cứng thật trong tương lai **bắt buộc phải tách ly trên một thân máy test dự phòng riêng biệt**, có quy trình khôi phục 1 bước (recovery) đã kiểm chứng thực địa và vượt qua đầy đủ các cổng an toàn (`GATE-02`, `Gate A–F`, chữ ký xác nhận của chủ sở hữu).
  3. Chừng nào các điều kiện an toàn phần cứng chưa được chứng minh đầy đủ, toàn bộ dự án giữ nguyên khóa cứng: **`FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`**.
