# Khả năng biểu diễn CLEAR bằng định dạng của plugin

**Phạm vi xác minh.** Đã đọc encoder, decoder và bộ preview trên PC tại c4fc140. Studio xuất ZVLOOK01 v1 với header 20 byte, record 2.156 byte/slot, CRC cho record và toàn gói. Record chứa matrix 3×3 số nguyên, 8 hệ số chroma, 96 giá trị tone và tối đa 405 ô hiệu chỉnh Y/Cb/Cr (5×9×9). Fitter làm tròn matrix theo thang 1.024, ép tone đơn điệu về 0–1.023 và lượng tử hóa phần dư có dấu. Bước nội suy và thứ tự xử lý trong ISP thật chưa được xác nhận. [Mã định dạng và evaluator](https://github.com/tinthien7918/sony-a7c-fw202-open-plugin/blob/c4fc1405193bd7d99c19b4d51c2a9b298ee33713/a7c-lut-studio/zvlook.js)

**Phép thử.** Nạp CLEAR study 01 17³, nội suy ba tuyến tính. Bộ đo mã hóa một record rồi giải mã qua CRC trong RAM, nhận 2.180 byte. Phải qua bước này vì evaluator Studio ưu tiên thuộc tính `_cube` còn trong bộ nhớ sau khi import. So preview ngay sau import với LUT gốc sẽ bỏ sót tổn thất chuyển định dạng. Lưới kiểm gồm 4.096 tâm ô RGB, cùng sRGB, Lab D65, ΔE00. Bản curve + matrix giữ nguyên hệ số của cùng phép fit rồi tắt grid để đo riêng tác động của grid.

| Mô hình PC so với LUT 3D đầy đủ | Trung vị ΔE00 | P95 ΔE00 | Max ΔE00 |
|---|---:|---:|---:|
| Matrix + tone + grid của recipe | 0,509 | 1,263 | 1,947 |
| Cùng matrix + tone, tắt grid | 0,530 | 0,898 | 1,350 |

Grid giảm nhẹ sai lệch trung vị và làm tăng sai lệch ở đuôi phân bố đối với riêng CLEAR study 01. Sai lệch lớn nhất của bản có grid ở RGB (0,03125 / 0,40625 / 0,65625). Bản có grid trả 0,01564 ở mỗi kênh cho đầu vào đen và 1,0 ở trắng. LUT đầy đủ giữ hai đầu mút. Kết quả này chỉ mô tả preview 8-bit/tone lookup của Studio. Chưa đo được cách BIONZ X nội suy grid, xử lý gamut, thứ tự tone/matrix và màu cuối của JPEG hay Live View. Chưa có kết quả cho HOANG FL.

**Tái lập trên PC.** Node 26.13.0 chỉ chạy module toán màu đã khóa SHA-256, không có installer hay payload trong phép đo. Chạy từ gốc dự án, với bản sao nguyên byte của zvlook.js đã ghim. Lệnh thứ hai cần NumPy và Pillow. Chương trình so sánh (`../tools/compare_recipe.mjs`) · Công cụ đo (`../tools/phase3_color_metrics.py`)

```powershell
node tools/compare_recipe.mjs ../../work/snap/tinthien7918/a7c-lut-studio/zvlook.js lut/CLEAR/HOANG_CLEAR_study_01_sRGB.cube > comparison.json
python tools/phase3_color_metrics.py --recipe comparison.json
```

---

## Cập nhật Phase 4 · Kiểm toán sâu `zvlook.js` & Khả năng biểu diễn Study 02 / FL-inspired (`09/12/2026`)

### 1. Phạm vi
Kiểm toán sâu cấu trúc toán học của `a7c-lut-studio/zvlook.js` (`SHA-256 de244ece14fb25de0a50f106de3f0e05643120a1deb0ca4430cdec27285260ac`), phân tích căn nguyên các sai số khi chuyển đổi LUT 3D `.cube` sang định dạng `ZVLOOK01`, và đo kiểm định lượng trên `clear01`, `clear02` và `fl01` qua `tools/phase4_color_audit.py`.

### 2. Phương pháp
1. Đọc từng dòng `zvlook.js` (`fitColorFnToRecipe` dòng `193-280`, `buildPreviewEvaluator` dòng `402-445`) và kiểm tra ma trận Q10 / `gamma96[0]` thực tế sinh bởi Node.js.
2. Chạy `tools/compare_recipe.mjs` cho cả 3 tệp `.cube` trong `lut/` (`4.096` tâm ô mỗi tệp), tính sai số CIEDE2000 cho hai chế độ `curve+matrix (3×3+1D)` và `curve+matrix+grid405`.

### 3. Bằng chứng

1. **Hai lỗi kỹ thuật cốt lõi trong `zvlook.js` (`VERIFIED`)**:
   - **Lỗi 1 — Nâng điểm đen tại `toneLut[0]` (`zvlook.js:17,407-416`)**: Bảng `STOCK_GAMMA96` bắt đầu từ `15` (không phải `0`), nên trong `buildPreviewEvaluator` (`x = 0 <= STOCK_GAMMA96[0]`), đầu vào đen `(0,0,0)` luôn bị ánh xạ thành `recipe.gamma96[0] / 1023.0` → **`0,015640`** (`16/1023` với `clear01`) và **`0,014663`** (`15/1023` với `clear02` và `fl01`), làm xám vùng đen tuyệt đối.
   - **Lỗi 2 — Cộng lặp nâng sáng trong `grid405` + nhiễu chéo lục `+19/1024` trong ma trận (`zvlook.js:232-265,421-443`)**:
     - Ma trận fit cho `clear01` trên lưới `4×4×4` là `[1004, 19, 1, 3, 1007, 14, 5, 19, 1000]`, xuất hiện thành phần nhiễm chéo lục `+19/1024` trên hàng Đỏ và Xanh dương (`[0,1]=19`, `[2,1]=19`).
     - Trong `fitColorFnToRecipe`, `grid405` tính phần dư `(yTgt - yMat)` giữa LUT gốc (đã chứa đường tone curve nâng sáng) với đầu ra ma trận chuẩn hóa (`rowSum = 1024`, chưa có tone lift). Nhưng trong `buildPreviewEvaluator`, `grid405` được cộng **trước** `toneLut` (`426-437`), rồi `toneLut` lại nâng sáng **lần thứ hai** (`439-443`) — tạo hiệu ứng **double-counted tone lift**!
2. **Bảng sai số định dạng `ZVLOOK01` trên 4.096 điểm mẫu (`phase4_color_metrics.json`, `VERIFIED`)**:

| Tệp LUT `.cube` (17³) | Điểm đen đầu ra (`limited(0,0,0)`) | `curve+matrix (3×3+1D)` (`p50 / p95 / max`) | `curve+matrix+grid405` (`p50 / p95 / max`) | Tác động của `grid405` hiện tại |
|---|---:|---:|---:|---|
| `HOANG_CLEAR_study_01_sRGB.cube` | `0,01564` | `0,5304 / 0,8982 / 1,3504` | `0,5094 / 1,2629 / 1,9475` | Làm tăng P95 và Max (+40%..+44%); vùng da/lá/trời thực đạt P95 `1,34..1,47`, Max `1,95` (`>2×` shift gốc `0,6692`). |
| `HOANG_CLEAR_study_02_sRGB.cube` | `0,01466` | `0,9095 / 2,2527 / 4,1022` | `1,6774 / 3,4159 / 6,1938` | **Phá hỏng độ chính xác**: tăng gấp đôi sai số trung vị và đẩy Max lên `6,1938 ΔE00` do cộng lặp nâng sáng. |
| `HOANG_FL_inspired_research_01_sRGB.cube` | `0,01466` | `1,0680 / 2,3467 / 3,6400` | `0,9898 / 2,3125 / 4,1620` | Cải thiện nhẹ p50/p95 nhưng làm tăng Max lên `4,1620 ΔE00`. |

### 4. Kết quả
1. Nếu dùng LUT có nâng sáng/làm tối phi tuyến rõ (như `study 02`), thuật toán fit `grid405` và evaluator hiện tại của `A7C LUT Studio` **tạo sai số chuyển đổi lớn hơn cả hiệu ứng màu cần giữ**.
2. Đối với mọi ứng dụng trên PC, bắt buộc đọc trực tiếp LUT 3D `17³` (hoặc xuất từ `tools/look_lab.py`), **không** dùng `zvlook.js` hoặc `ZVLOOK01` làm chuẩn xem trước.

### 5. Giới hạn
Số liệu trên đo sự sai lệch giữa 3D LUT `.cube` đầy đủ và bộ giải mã/mô phỏng `zvlook.js` trên PC; chưa đo trực tiếp trên bộ nội suy phần cứng của BIONZ X (xem `JPEG_PIPELINE_ANALYSIS.md` và `LIVE_VIEW_PIPELINE_ANALYSIS.md`).

### 6. Những vấn đề chưa giải quyết
1. Thứ tự chính xác của các khối `matrix → chroma → grid → gamma` bên trong pipeline `Stage_Develop` của ILCE-7C thật (khi dùng `zvc_fl4*.ko`) chưa từng được xác minh trên ảnh RAW/JPEG chụp từ thân thật.
2. Không có mô hình phần cứng hỗ trợ lọc không gian (`Clarity`, `Sharpness Range` của A7C II) trong bất kỳ định dạng LUT hay `ZVLOOK01` nào ([FIRMWARE_COLOR_CAPABILITY_MATRIX.md](FIRMWARE_COLOR_CAPABILITY_MATRIX.md)).

### 7. Bước tiếp theo
1. Giữ nguyên tệp `.cube` 17³ chuẩn cho quy trình hậu kỳ PC (`Lightroom Classic` / `Photoshop` / `tools/look_lab.py`).
2. Nếu một dự án R&D trong tương lai muốn nhắm định dạng `ZVLOOK01` hoặc `/dev/mem` `ec_gamma_pa`/`fc_gamma_pa`/`cc_tuning_pa`, phải viết lại fitter tách rời thành phần `tone` trước khi tính `matrix` và `grid405` và kiểm tra trực tiếp trên máy test độc lập.

