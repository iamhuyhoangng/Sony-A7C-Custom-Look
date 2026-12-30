# KIỂM CHỨNG SỐ LIỆU LAB QUANG HỌC — TAMRON 28-75MM G2 (A063) & VILTROX 85MM EVO

> **Phạm vi:** Nghiên cứu nguồn lab độc lập công khai + trích xuất EXIF chỉ-đọc (`0` sửa ảnh, `0` sidecar).
> **Trạng thái quản trị:** `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0`.

## 1. Xác định chính xác `LensModel` từ EXIF ảnh mẫu OOC (chỉ đọc)

Trích xuất trực tiếp thẻ EXIF `0xA434 (LensModel)` trên bộ 8 ảnh mẫu OOC (`work\PHASE17B_RAW_ACCEPTANCE\ooc_jpegs\P17B_S01..S08_ooc.jpg`, `Model = ILCE-7C`):

| Cảnh mẫu | Chuỗi `LensModel` trong EXIF | Tên thương mại đầy đủ |
| :--- | :--- | :--- |
| `P17B_S01_ooc.jpg`, `P17B_S02_ooc.jpg` | **`Viltrox 85mm F2.0 FE`** | **Viltrox AF 85mm F2.0 EVO FE** (ngàm Sony E) |
| `P17B_S03_ooc.jpg` – `P17B_S08_ooc.jpg` | **`E 28-75mm F2.8 A063`** | **Tamron 28-75mm F/2.8 Di III VXD G2 (Model A063)** (ngàm Sony E) |

---

## 2. Đối chiếu Lab độc lập vs Cộng đồng vs Khoảng trống cần đo Cấp C

| Ống kính | (a) Số liệu đo lab công khai có nguồn/URL | (b) Nhận xét cộng đồng / đánh giá chủ quan | (c) Khoảng trống `UNVERIFIED (REAL CAMERA REQUIRED)` (đo 24–28/12) |
| :--- | :--- | :--- | :--- |
| **Tamron 28-75mm F/2.8 Di III VXD G2 (`A063`)** | - **LensTip** ([lenstip.com](https://www.lenstip.com/)): đánh giá lớp phủ BBAR-G2 kiểm soát flare/ghost tốt; **không công bố** bảng dịch Kelvin hay đường cong phổ truyền dẫn màu (spectral transmission) riêng cho bản mirrorless `A063`.<br>- **DXOMARK** ([dxomark.com](https://www.dxomark.com/)): chỉ có điểm T-stop truyền thống (`3.4 T-stop`) cho đời DSLR cũ (`SP AF 28-75mm XR Di`), **chưa có** bảng T-stop/Color Transmission độc lập cho bản mirrorless `A063` trên Sony E.<br>- **Sony Alpha Blog** ([sonyalpha.blog](https://sonyalpha.blog/)) & **Dustin Abbott** ([dustinabbott.net](https://dustinabbott.net/)): ghi nhận màu sắc trung tính–giàu tương phản, không cảnh báo ám vàng bất thường. | - Một số bài thảo luận diễn đàn ([dpreview.com](https://www.dpreview.com/)) so sánh lịch sử cho rằng zoom Tamron đời cũ (`A036`/DSLR) hơi ấm hơn Sony GM/Zeiss; với `A063` G2, đa số đánh giá độ ấm nhẹ (nếu có) ở mức rất nhỏ.<br>- Cảm nhận của William *"Tamron G2 hơi vàng ở một số điều kiện"* là **giả thuyết chủ quan chưa có số đo**. | **CHƯA ĐO ĐƯỢC TRÊN BỘ ĐÔI MÁY/ỐNG CỦA WILLIAM:**<br>1. Chênh lệch thực tế `Δa*`, `Δb*`, `ΔE00` và tỷ lệ `R/B` giữa `A063` (ở ~75mm) và `Viltrox 85mm F2.0 FE` trên cùng `ILCE-7C FW 2.03`.<br>2. Tách biệt **lệch truyền dẫn quang học cố định** (khóa WB Kelvin) vs **lệch AWB do góc nhìn/đo sáng** khi đổi tiêu cự 28–75mm. |
| **Viltrox AF 85mm F2.0 EVO (`Viltrox 85mm F2.0 FE`)** | - **Dustin Abbott** ([dustinabbott.net](https://dustinabbott.net/)), **Photography Life** ([photographylife.com](https://photographylife.com/)), **Phillip Reeve** ([phillipreeve.net](https://phillipreeve.net/)), **PetaPixel** ([petapixel.com](https://petapixel.com/)), **Christopher Frost** (YouTube): đồng thuận lớp phủ đa tầng hiện đại cho màu trung tính, độ tương phản tốt; **chưa có** báo cáo đo phổ truyền dẫn (Kelvin shift / Δb*) chuẩn phòng lab độc lập từ DXOMark/LensTip. | - Đánh giá thực địa cho thấy màu da sạch, không ám ấm/lạnh kiểu ống vintage, dễ khớp với các ống Sony hiện đại mà không cần bù WB mạnh. | **CHƯA ĐO ĐƯỢC:**<br>1. Chênh lệch `Δb*` thực tế khi chuyển nóng từ `A063` sang `Viltrox 85mm F2.0 FE` dưới cùng ánh sáng nắng/bóng râm/đèn nhà sàn.<br>2. Mức cần (hoặc không cần) bù WB Shift riêng khi thay ống giữa buổi chụp. |

---

## 3. Kết luận thực chứng & Giao thức đo ngày 24–28/12

- **Kết luận trung thực:** Hiện **chưa có số liệu lab độc lập** nào chứng minh Tamron `28-75mm G2 (A063)` bị ám vàng quang học đáng kể so với `Viltrox 85mm F2.0 FE`. Không mặc định giả thuyết "Tamron G2 hơi vàng" là đặc tính quang học đã đo.
- **Cách chốt khách quan ngày 29/12:** Trong chuyến đi 24–28/12, chụp 1–2 cặp đối chứng cùng cảnh, khóa `M` (cố định khẩu/tốc/ISO), chụp ở **~75mm trên `A063`** và **85mm trên `Viltrox 85mm F2.0 FE`** (ưu tiên 1 cặp khóa WB cố định như `Daylight/5500K` và 1 cặp `AWB`), sau đó chạy lệnh `python phase22e_level_c_analyzer.py lens-compare` để đo chính xác `ΔL*`, `Δa*`, `Δb*`, `ΔE00` và tỷ lệ `R/B`.
