# Hướng Dẫn Tương Thích Ngược `CLEAR v5` & Ẩn An Toàn Khỏi Giao Diện Lightroom Classic

## 1. Kết luận nhanh
- **KHÔNG xóa** `HOANG_CLEAR_v5_Commercial_RAWMatch.xmp` khỏi `%APPDATA%\Adobe\CameraRaw\Settings\`.
- **Cài song song `v5.1` + `FL-inspired Soft Film` không làm thay đổi 0 byte / 0 pixel** của 4 ảnh cũ dùng `v5` (khác hoàn toàn `UUID` và `Group`).
- **Muốn gọn danh sách Profile khi chọn ảnh mới:** ẩn riêng nhóm **`HOANG CLEAR RAW-Match`** qua **`Manage Profiles...`** của Lightroom Classic. File `v5` vẫn nằm trên đĩa nên 4 ảnh cũ render bình thường và không cảnh báo `Missing Profile`.

---

## 2. Bằng chứng tương thích ngược (đọc chỉ-đọc `Lightroom Catalog.lrcat`)
Truy vấn SQLite URI `mode=ro&immutable=1` trên `D:\Lightroom_Data\Catalog\Lightroom Catalog.lrcat` (SHA-256 catalog không đổi):
- `Adobe_libraryImageDevelop3DLUTColorTable`: **`0` dòng** — bảng màu 3D (`RGBTable = 5627E9DA341E05922D042C665419EF0D`) **KHÔNG** được nhúng trong SQLite catalog; mỗi bản ghi `Adobe_imageDevelopSettings` chỉ dài `2.608–2.695` byte và chỉ lưu siêu dữ liệu (`UUID`, `Name`, `Group`, `Amount`, mã băm `RGBTable`).
- Do đó, trên máy mới hoặc sau khi dọn cache Adobe, Lightroom **cần** file `CameraRaw\Settings\HOANG_CLEAR_v5_Commercial_RAWMatch.xmp` (`SHA-256: 20e1be443e317543c7787a416e5de357f4cf8ec1b821292395fd0956fef20f15`) để giải mã bảng màu.

| Ảnh | `Look.Name` | `Look.UUID` | `Look.Amount` | `CameraProfile` | `WhiteBalance` | `Temp / Tint` | `Exposure2012` | `RGBTable` nhúng SQLite? |
| :--- | :--- | :--- | :---: | :--- | :--- | :---: | :---: | :---: |
| `DSC00341.ARW` | `HOANG CLEAR Commercial [RAW-Match]` | `D55335C0A59B5A17A80FFC1E13891B3E` | `1.00` | `Camera Portrait` | `As Shot` | `4500 / +15` | `0.00` | **Không** (`2.608 B`) |
| `DSC00412.ARW` | `HOANG CLEAR Commercial [RAW-Match]` | `D55335C0A59B5A17A80FFC1E13891B3E` | `1.00` | `Camera Portrait` | `As Shot` | `5000 / +20` | `0.00` | **Không** (`2.608 B`) |
| `DSC00788.ARW` | `HOANG CLEAR Commercial [RAW-Match]` | `D55335C0A59B5A17A80FFC1E13891B3E` | `1.00` | `Camera Portrait` | `As Shot` | `5850 / +17` | `0.00` | **Không** (`2.608 B`) |
| `DSC09705.ARW` | `HOANG CLEAR Commercial [RAW-Match]` | `D55335C0A59B5A17A80FFC1E13891B3E` | `1.04` | `Camera Portrait` | `Custom` | `4805 / +12.896` | `+0.29` | **Không** (`2.695 B`) |

- Số ảnh catalog tham chiếu **`v5.1`** (`7D7FBAEAD7F1581D845F05A5F0E9BEA2`): **`0`**.
- Số ảnh catalog tham chiếu **`FL-inspired Soft Film`** (`B953DDD699CD50D48BCDA28A39D45B1B`): **`0`**.

| Profile | `crs:Group` | `crs:UUID` | Trạng thái khuyến nghị |
| :--- | :--- | :--- | :--- |
| `HOANG CLEAR Commercial [RAW-Match]` (v5 cũ) | `HOANG CLEAR RAW-Match` | `D55335C0A59B5A17A80FFC1E13891B3E` | Giữ trên đĩa, **ẩn nhóm** trong UI |
| `HOANG CLEAR v5.1` | `HOANG Creative Look` | `7D7FBAEAD7F1581D845F05A5F0E9BEA2` | Hiển thị chính (`Amount 100%` = `v5 @ 75%`) |
| `HOANG FL-inspired Soft Film` | `HOANG Creative Look` | `B953DDD699CD50D48BCDA28A39D45B1B` | Hiển thị chính (dẫn xuất từ Phase 14 JPEG LUT) |

---

## 3. Cách ẩn an toàn nhóm `HOANG CLEAR RAW-Match` (chính thức từ Adobe)
Vì `v5` nằm riêng trong nhóm **`HOANG CLEAR RAW-Match`**, khác hẳn nhóm **`HOANG Creative Look`** của `v5.1` và `FL-inspired Soft Film`, anh có thể ẩn sạch `v5` khỏi Profile Browser mà không ảnh hưởng `v5.1` hay `FL`:

1. Mở **Lightroom Classic** → chuyển sang module **Develop**.
2. Ở bảng **Basic** (bên phải), bấm biểu tượng **Profile Browser** (4 hình vuông nhỏ cạnh dropdown `Profile`).
3. **Chuột phải** lên tiêu đề bất kỳ nhóm profile nào (ví dụ `HOANG CLEAR RAW-Match`) → chọn **`Manage Profiles...`**.
4. Bỏ dấu tick tại **`HOANG CLEAR RAW-Match`** (giữ nguyên dấu tick ở **`HOANG Creative Look`**).
5. Bấm **`Save`**.

### Hoàn tác khi cần hiện lại
- Chuột phải lên bất kỳ tiêu đề nhóm nào trong **Profile Browser** → chọn **`Reset Hidden Profiles`**, hoặc mở lại **`Manage Profiles...`** và tick lại `HOANG CLEAR RAW-Match`.

### Lưu ý kỹ thuật về `FavoriteStyles.xmp`
- Lightroom Classic lưu trạng thái nhóm bị ẩn vào:
  `%APPDATA%\Adobe\CameraRaw\Defaults\FavoriteStyles.xmp` → thẻ `<crs:HiddenProfileGroups2>`.
- **KHÔNG chỉnh sửa tay file `FavoriteStyles.xmp`** (file hiện có sẵn `4` mục `HiddenProfileGroups2` khác của anh): Adobe dùng mã `crs:ID` nội bộ riêng, không phải MD5 trực tiếp của tên nhóm. Luôn thao tác bằng UI `Manage Profiles...` trong Lightroom Classic.

---

## 4. Kết quả kiểm chứng thực nghiệm `133%` vs `133.333%` trên `HOANG CLEAR v5.1`
Chạy trực tiếp trên **bản final `HOANG_CLEAR_v5_1_Commercial_RAWMatch.xmp`** (`UUID 7D7FBAEA...`, `crs:RGBTableAmount="0.75"`, `SHA-256 0eff7efe...`) trong Lightroom Classic `15.4.1` (catalog cô lập, cảnh `S01` `4000×6000` sRGB Q95):
- `crs:Amount="1.00"` → Lightroom đọc lại `Look_Amount = 1`, `MAE = 0.0000`, `max = 0`, `ΔE00 = 0.0000` so với `v5 @ 75%`.
- `crs:Amount="1.33"` (kéo thanh trượt `133%`) → đọc lại `1.33`, **`MAE = 0.0000`, `max = 0`, `ΔE00 = 0.0000`** so với `v5 @ 100%`.
- `crs:Amount="1.333333"` → **Lightroom Classic `15.4.1` tự làm tròn về `1.33`** cả trong `getDevelopSettings().Look.Amount` lẫn sidecar XMP (`saveMetadata()`), **`MAE = 0.0000`, `max = 0`, `ΔE00 = 0.0000`** so với `v5 @ 100%` và so với `133%`.
- Giải thích toán học: `0.75 × 1.33 = 0.9975`; với biên độ tối đa trên `S01` là `55 u8`, sai số lý thuyết tối đa `0.0025 × 55 = 0.1375 u8` (< `0.5 u8`), làm tròn thành `0` trong ảnh sRGB 8-bit.
