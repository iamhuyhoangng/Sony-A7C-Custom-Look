# Ma trận năng lực màu theo Firmware · Sony ILCE-7C

## 1. Phạm vi

Tài liệu này hợp nhất toàn bộ kết quả kiểm toán Phase 1–4 thành một ma trận năng lực màu duy nhất trên **Sony ILCE-7C** (so sánh đối chiếu với các tính năng tham chiếu của **ILCE-7C II**), phân tách theo từng phiên bản firmware (`2.00`, `2.02`, `2.03`, `Khác/Chưa rõ`) và từng phương thức triển khai (`Stock Sony`, `waisiwei17`, `tinthien7918`, `ivica00`, `EOSHD #90686`, `PC Clean`).

---

## 2. Phương pháp

1. **Tổng hợp bằng chứng đã xác thực ở các báo cáo chuyên đề**: Kết nối số liệu từ `COMPATIBILITY_MATRIX.md`, [LUT_FORMAT_LIMITATIONS.md](LUT_FORMAT_LIMITATIONS.md), COLOR_LIMITATIONS.md (`../docs/COLOR_LIMITATIONS.md`), KERNEL_BINARY_DIFF.md (`../audit/KERNEL_BINARY_DIFF.md`), `JPEG_PIPELINE_ANALYSIS.md`, `LIVE_VIEW_PIPELINE_ANALYSIS.md`, và LICENSE_COMMERCIAL_AUDIT.md (`../audit/LICENSE_COMMERCIAL_AUDIT.md`).
2. **Gán nhãn phân loại chặt chẽ**: Tách bạch rõ phần đã kiểm chứng (`VERIFIED`), suy luận có điều kiện (`INFERRED`), thiếu bằng chứng (`UNVERIFIED`), và bác bỏ trực tiếp (`CONTRADICTED`).

---

## 3. Bằng chứng

- **Build ID các đời firmware ILCE-7C**:
  - **FW 2.00**: `39119_05.2021111501` (`waisiwei17@e012378:release/beta-stage1-ram/deploy_a7c_beta.py`).
  - **FW 2.02**: `39119_07.2025061901` (`tinthien7918@df785ac:a7c-lut-studio/desktop_app.py`).
  - **FW 2.03**: `39119_08.2026013101` (`tinthien7918-p2@c4fc140:a7c-lut-studio/fw203_manager.py`, `ivica00@f41c54f:a7c_203.toml`).
- **Tính năng gốc Sony trên ILCE-7C vs A7C II**:
  - A7C gốc có **Creative Style** (13 presets, `Contrast/Saturation/Sharpness` dải `±3`) và **Picture Profile `PP1–PP10`** (Gamma, Black Level, Black Gamma, Knee, Color Mode, Saturation, Color Phase, **Color Depth `±7` trên 6 kênh `R/G/B/C/M/Y`**, Detail).
  - A7C II có **Creative Look** (10 presets gồm `FL`, sau mở rộng `FL2/FL3` ở máy mới hơn) và **8 tham số** (`Contrast`, `Highlights`, `Shadows`, `Fade`, `Saturation`, `Sharpness`, `Sharpness Range`, `Clarity`).
  - Trong `HOANG CLEAR study 01`, phép fit 4 khối `ZVLOOK01` đạt trung vị `ΔE00 = 0,509`, P95 = `1,263` trên mô phỏng PC (`4.096` điểm).

---

## 4. Kết quả

### 4.1 Ma trận năng lực theo phiên bản Firmware & Kiến trúc triển khai

| Firmware / Nhánh | Build ID | Backend áp màu | Live View | Still JPEG | `ARW` RAW Integrity | 6-Axis / Color Depth | Thương mại & An toàn | Quyết định |
|---|---|---|---|---|---|---|---|---|
| **ILCE-7C (Mọi FW)** · **Sony Stock Creative Style** | Mọi bản | Firmware gốc Sony | **`VERIFIED`** (`Setting Effect ON`) | **`VERIFIED`** (13 presets, `±3`) | **`VERIFIED`** (nguyên vẹn) | Chỉ `±3` Contrast, Sat, Sharp | **100% An toàn & Hợp pháp** | **`GO`** |
| **ILCE-7C (Mọi FW)** · **Sony Stock Picture Profile (`PP1–PP10`)** | Mọi bản | Firmware gốc Sony | **`VERIFIED`** | **`VERIFIED`** | Ảnh hưởng đo sáng / gamma / base ISO khi bật `PP` trên RAW+JPEG | **`VERIFIED`**: Color Depth `±7` (6 màu), Gamma, Knee, Black Level | **100% An toàn & Hợp pháp** | **`GO`** (lưu ý ảnh hưởng RAW) |
| **FW 2.00 (`waisiwei17`)** | `39119_05.2021111501` | `zvc_fl4.ko` (`cc8bc5de...`) | `INFERRED` / `UNVERIFIED` đo thật | `INFERRED` / `UNVERIFIED` đo thật | `UNVERIFIED` | 6 trục (`look_picker`) | **Lỗi D-Cache 4/5 hooks** + SD block fallback + **PolyForm NC** | **`NO-GO`** |
| **FW 2.02 (`tinthien7918` v1.1.0)** | `39119_07.2025061901` | `zvc_fl4_fw202.ko` (`fc3f551b...`) | `UNVERIFIED` | `UNVERIFIED` | `UNVERIFIED` | 6 trục (`look_picker`) | **Lỗi D-Cache 4/5 hooks** + thiếu source GPL + **PolyForm NC** | **`NO-GO`** |
| **FW 2.03 (`tinthien7918@c4fc140`)** | `39119_08.2026013101` | **Không có `.ko`** (`-EBADF -9`) | **`CONTRADICTED`** (`0%` đổi màu, chỉ OSD `" !"`) | **`CONTRADICTED`** (`0%` đổi màu) | Không tác động (do backend off) | UI hiển thị, không áp vào ISP | Không hoạt động + vi phạm notice PolyForm NC | **`NO-GO`** |
| **FW 2.03 (`ivica00@f41c54f`)** | `39119_08.2026013101` | `/dev/mem` `mmap2` (`a7c_203.toml`) + `FilmPost` | `UNVERIFIED` thật (`62/62` Unicorn; USB `SET_FILE2` fail `0x1000001c`) | `UNVERIFIED` thật (QEMU 0 JPG; USB `SET_FILE2` fail) | `UNVERIFIED` | Preset + `FilmPost` (Halation/Grain) | **MIT clean**; cần sửa upload & kiểm thử phần cứng | **`NO-GO`** (R&D tương lai) |
| **FW 2.03 (`EOSHD #90686`)** | Chưa rõ chính xác sub-rev | RAM write (`sonymenu`) | `UNVERIFIED` (1 báo cáo) | `UNVERIFIED` (1 báo cáo) | `UNVERIFIED` | Hidden **Color Correct** (`Extract`/`Revise`), Color Depth **`±12`** | Không có source kiểm toán công khai | **`NO-GO`** |
| **PC Clean (`tools/look_lab.py` + Lightroom)** | Độc lập phần cứng | Xử lý trên PC từ `ARW`/JPEG | Không áp dụng lên thân | Tạo ảnh đầu ra PC (`VERIFIED` CLEAR `01`) | **`VERIFIED`** (`ARW` gốc nguyên vẹn 100%) | Toàn bộ công cụ `.cube` / PC grading | **An toàn 100% & Sạch pháp lý** | **`GO`** |

### 4.2 Khoảng cách tính năng so với Sony ILCE-7C II (`FL`, `Clarity`, `Sharpness Range`)

| Tham số / Khả năng trên A7C II | Tình trạng trên ILCE-7C + LUT/Plugin | Lý do kỹ thuật |
|---|---|---|
| **Preset `FL` (Film)** | **`UNVERIFIED`** (0 cặp A7C II FL hợp chuẩn/hợp quyền) | Chưa có cặp `ARW + JPEG FL` chuẩn cùng cảnh với A7C để đo và fit `HOANG FL`. |
| **Contrast, Highlight, Shadow, Fade, Saturation** | Xấp xỉ được qua 96-pt tone + matrix 3×3 (`ZVLOOK01`) hoặc PC `.cube` | `LookPicker` có 6 thanh trượt; không đồng nhất thang đo với Sony A7C II. |
| **Clarity & Sharpness Range** | **`UNSUPPORTED`** bởi bất kỳ 3D LUT / 1D tone / matrix nào | Đây là **toán tử lọc không gian 2D** (local contrast / tần số biên cạnh), không thể biểu diễn bằng ánh xạ màu từng pixel độc lập (`pixel-wise LUT`). |
| **Color Depth (`±7` 6 hues)** | Có sẵn gốc Sony trong **`Picture Profile`** | Trên Creative Style không có, nhưng Picture Profile hỗ trợ `±7` cho `R, G, B, C, M, Y`. |

---

## 5. Giới hạn

- Phiên bản firmware thực tế trên thân máy ILCE-7C của người dùng vẫn **chưa được kiểm tra** (`MENU -> Setup6 -> Version -> Body` chưa ghi nhận vào hồ sơ dự án); EXIF lịch sử trong 18 file mẫu trên ổ G chỉ phản ánh `ILCE-7C v2.00` (`17` mẫu 10-12/2026) và `v1.00` (`1` mẫu 06/2026), không đảm bảo firmware hiện tại chưa cập nhật.
- Ma trận không bao gồm các máy khác (`ILCE-7CM2`, `ILCE-7CR`, `ILCE-7M3`, `ZV-E10`) ngoài vai trò tham chiếu đối chứng.

---

## 6. Những vấn đề chưa giải quyết

1. Xác nhận `Body Version` thực tế hiện nay của thân máy ILCE-7C mục tiêu.
2. Thu thập bộ cặp ảnh hợp pháp cho `HOANG FL` để đưa vào kiểm thử định lượng `ΔE00` trên PC.
3. Nghiên cứu khắc phục nút chặn USB `SET_FILE2` và kiểm chứng phần cứng đối với kiến trúc sạch `/dev/mem` `mmap2` nếu quyết định theo đuổi giải pháp trên thân máy trong tương lai.

---

## 7. Bước tiếp theo

1. Chọn kiến trúc vận hành thực tế từ bảng đánh giá chi tiết tại [ALTERNATIVE_COLOR_ARCHITECTURES.md](ALTERNATIVE_COLOR_ARCHITECTURES.md).
2. Thực hiện ngay luồng **GO** (Stock Creative Style / Picture Profile + PC `ARW` workflow) cho chụp dịch vụ hiện tại, giữ nguyên lệnh **NO-GO** cho mọi plugin upstream trên thân máy chính.
