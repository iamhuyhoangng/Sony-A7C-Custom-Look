# Đánh giá các kiến trúc màu thay thế · Sony ILCE-7C

## 1. Phạm vi

Vì toàn bộ đường dẫn `zvc_fl4*.ko` (FW 2.00 & FW 2.02) và nhánh FW 2.03 của `tinthien7918` đều không đạt chuẩn an toàn kỹ thuật lẫn tuân thủ giấy phép, tài liệu này phân tích và so sánh **4 kiến trúc màu thay thế** khả dĩ cho dự án Sony A7C Hoang Custom Look:
- **(A)** Tận dụng 100% tính năng gốc Sony (**Creative Style** + **Picture Profile `PP1–PP10`**).
- **(B)** Khai thác **Hidden Color Correct** (`Extract`/`Revise`, Color Depth `±12`) theo báo cáo cộng đồng EOSHD `#90686`.
- **(C)** Kiến trúc **Clean-Room MIT `/dev/mem` `mmap2` 2-Slot** (dựa trên nghiên cứu `ivica00` FW 2.03 + hợp đồng khóa phiên của dự án).
- **(D)** Kiến trúc **PC Hybrid** (`Stock JPEG` tại máy + xử lý màu `HOANG CLEAR` / `HOANG FL` từ `ARW` trên máy tính).

---

## 2. Phương pháp

1. **Đối chiếu tính năng chính hãng Sony ILCE-7C (`VERIFIED`)**: Xác minh danh mục 13 preset Creative Style (`±3`), 10 slot Picture Profile (`PP1–PP10`) cùng bảng thông số `Color Depth ±7` trên 6 kênh màu (`R, G, B, C, M, Y`) qua Sony Help Guide (`TP1000139964`, `TP1000115511`).
2. **Đánh giá nguồn EOSHD `#90686` (`UNVERIFIED`)**: Kiểm tra thông tin công khai từ bài đăng của Samuel Cabral trên diễn đàn EOSHD về chế độ `Color Correct` trên A7C FW 2.03.
3. **Tổng hợp yêu cầu kiến trúc Clean-Room MIT (`VERIFIED` ở mức thiết kế/Unicorn)**: Ghép thông số phần cứng `a7c_203.toml` (`ivica00@f41c54f`), giới hạn `SET_FILE2` (`E0846`), với bộ bất biến an toàn từ `MINIMAL_CAPTURE_ARCHITECTURE.md` và LICENSE_COMMERCIAL_AUDIT.md (`../audit/LICENSE_COMMERCIAL_AUDIT.md`).

---

## 3. Bằng chứng

### 3.1 Thông số kỹ thuật các phương án thay thế

1. **Phương án (A) — Sony Stock Creative Style & Picture Profile (`VERIFIED`)**:
   - **Creative Style**: **13 presets** (`Standard`, `Vivid`, `Neutral`, `Clear`, `Deep`, `Light`, `Portrait`, `Landscape`, `Sunset`, `Night Scene`, `Autumn Leaves`, `Black & White`, `Sepia`), `6 Style Boxes`, 3 trục chỉnh `Contrast`, `Saturation`, `Sharpness` dải **`-3 .. +3`**. Hiển thị chính xác trên Live View khi bật `Setting Effect = ON`.
   - **Picture Profile (`PP1–PP10`)**: Cho phép tinh chỉnh `Black Level`, `Gamma` (`Movie`, `Still`, `Cine1–4`, `ITU709`, `S-Log2`, `S-Log3`, `HLG1–3`), `Black Gamma`, `Knee`, `Color Mode`, `Saturation`, `Color Phase`, `Detail`, và **`Color Depth` dải `-7 .. +7` cho riêng từng vùng sắc độ 6 kênh (`R`, `G`, `B`, `C`, `M`, `Y`)**.
2. **Phương án (B) — EOSHD `#90686` Hidden Color Correct (`UNVERIFIED`)**:
   - Báo cáo đơn lẻ của Samuel Cabral (diễn đàn EOSHD, topic `#90686`) trên **A7C FW 2.03**: sử dụng ghi RAM tạm thời qua giao diện `sonymenu` để mở khóa chế độ **`Color Correct`** ẩn vốn dành cho dòng máy quay FX/camcorder (gồm hai chế độ **`Extract`** giữ 1 màu và chuyển phần còn lại sang đen trắng, **`Revise`** dịch chuyển hue/saturation của 1 màu chọn sẵn) và mở rộng dải **`Color Depth` vượt quá `±7` lên tới `±12`**.
   - **Khoảng trống bằng chứng**: Không có mã nguồn kiểm toán công khai trong kho, không có kiểm chứng S1/S2/burst/SD/RAW/rollback độc lập, chưa rõ hành vi trên FW 2.00/2.02.
3. **Phương án (C) — Kiến trúc Clean-Room MIT `/dev/mem` `mmap2` 2-Slot (`ivica00` `a7c_203.toml`)**:
   - **Loại bỏ hoàn toàn `.ko`**: Không hook `sys_call_table`, không `stop_machine`, không lỗi D-Cache `flush_patch_data`, không dính GPL thiếu source.
   - **Ghi trực tiếp PA ISP qua `/dev/mem` `mmap2`** (trên FW 2.03 `39119_08.2026013101`): `ec_gamma_pa = 0x03EC0E84`, `fc_gamma_pa = 0x03EFF90A`, `cc_tuning_pa = 0x044DEC38`, `cc_out0/1` (`0x04457EA0`/`0x04459120`), `cc_buf_idx_pa = 0x0454EA77`, `pp_mode_pa = 0x044B62E8`.
   - **Rào cản cần giải quyết trước khi thử**: (1) `FilmSimulations.mod` bản 13 look (`93,416 B`) từng bị `SET_FILE2` trên A7C 2.03 từ chối với lỗi `0x1000001c` (`E0846`) → mô hình 2-slot gọn nhẹ nhúng `.rodata` + chunked upload `<= 32 KiB` vào `/tmp_bt` có thể khắc phục được lỗi gói đơn; (2) chưa có kiểm chứng trên JPEG/LV/RAW của thân thật A7C; (3) cho FW 2.00/2.02, `ivica00` ghi rõ `a7c.toml` `addresses_known = false`.
4. **Phương án (D) — PC Hybrid Clean Workflow (`VERIFIED` trên PC)**:
   - Dùng `tools/look_lab.py` + `lut/CLEAR/HOANG_CLEAR_study_01_sRGB.cube` (và sau này `HOANG FL`) xử lý trên PC, giữ `ARW` gốc làm chuẩn, kết hợp với Creative Style tại máy khi cần giao nhanh.

---

## 4. Kết quả

### Bảng so sánh 4 kiến trúc thay thế

| Tiêu chí đánh giá | (A) Stock Sony CS + PP (`PP1–PP10`) | (B) EOSHD `#90686` Hidden Color Correct | (C) Clean-Room MIT `/dev/mem` `mmap2` 2-Slot | (D) PC Hybrid (`Stock JPEG + PC LUT`) |
|---|---|---|---|---|
| **Hỗ trợ FW hiện có** | Mọi FW (2.00, 2.02, 2.03) | Chỉ có 1 báo cáo trên FW 2.03 | Chỉ có bảng PA cho FW 2.03 (`a7c_203.toml`); `a7c.toml` (2.00) chưa có PA | Độc lập 100% firmware máy |
| **Chất lượng & Độ sâu chỉnh màu** | Trung bình–Khá (`±3` CS; `Color Depth ±7` 6 kênh trên PP) | Khá hơn ở `Color Depth ±12` & `Extract`/`Revise`, chưa bằng 3D LUT | **Cao nhất trên thân máy** (EC/FC gamma + 3×3 matrix + double-buffered `cc_out`) | **Tuyệt đối** (full 3D LUT + kiểm soát từng vùng sáng/da/lens) |
| **Live View & JPEG đồng bộ** | **`VERIFIED` 100%** (`Setting Effect ON`) | `UNVERIFIED` | `UNVERIFIED` trên thân thật (`62/62` Unicorn PASS) | N/A (LV theo Stock CS/PP; PC áp 100% lên JPEG/TIFF/ARW export) |
| **Rủi ro dữ liệu thẻ SD / Brick / Crash** | **Bằng 0 (`0%`)** | **Chưa biết (`UNVERIFIED`)** | Thấp nếu tuân thủ `Session-Locked + /tmp_bt-only + 0 SD I/O` | **Bằng 0 (`0%`)** |
| **Ảnh hưởng lên file `ARW` gốc** | `Creative Style`: Không đổi RAW; `PP`: Đổi base ISO & gamma đo sáng | `UNVERIFIED` | `UNVERIFIED` (cần test kiểm toàn vẹn mosaic + thumbnail ARW) | **`ARW` gốc an toàn 100%** |
| **Pháp lý thương mại** | **`GO` 100%** | **`NO-GO`** (thiếu mã/giấy phép rõ) | **`GO` về giấy phép** (MIT sạch, tự viết lại phần tối giản) | **`GO` 100%** |
| **Trạng thái triển khai ngay** | **Dùng được ngay hôm nay** | **Cấm / Không khuyến nghị** | **Hướng R&D duy nhất đáng cân nhắc cho on-camera** | **Dùng được ngay hôm nay** |

---

## 5. Giới hạn

- Phương án (A) khi dùng `Picture Profile` (`PP1–PP10`) cho ảnh tĩnh (RAW+JPEG) làm thay đổi dải ISO tối thiểu (ví dụ S-Log2/3) và thay đổi đường đo sáng của file `ARW` đi kèm, nên nếu ưu tiên bảo toàn `ARW` tối đa khi chụp dịch vụ thì `Creative Style` (`Standard`/`Portrait` + tinh chỉnh `Contrast/Sat/Sharpness`) an toàn hơn `PP`.
- Phương án (C) mới có bảng địa chỉ PA xác minh tĩnh & QEMU cho **FW 2.03**, chưa có bản đồ PA cho FW 2.00 hay FW 2.02.

---

## 6. Những vấn đề chưa giải quyết

1. Người dùng cần xác định trực tiếp `Body Version` thực tế của thân máy (`MENU -> Setup6 -> Version -> Body`) để biết máy đang chạy 2.00, 2.02, hay 2.03.
2. Nếu chọn theo đuổi hướng R&D (C) trên máy thử nghiệm riêng trong tương lai: phải giải quyết (i) chia chunk upload `<= 32 KiB` vào `/tmp_bt`, (ii) trích xuất PA chuẩn cho đúng firmware nếu không phải 2.03, và (iii) chạy đủ bộ kiểm thử JPEG, LV, RAW, burst, idle trước khi bỏ `NO-GO`.
3. Thiếu cặp ảnh mẫu Sony A7C II **FL** hợp pháp để tinh chỉnh `HOANG FL` cho cả nhánh (D) PC lẫn (C) on-camera.

---

## 7. Bước tiếp theo

1. **Hành động ngay (0 rủi ro, hợp pháp thương mại)**:
   - Dùng **Kiến trúc (A) + (D)** cho toàn bộ buổi chụp khách: đặt Creative Style gốc chuẩn (`Standard` hoặc `Portrait`, hoặc thử `PP` tối ưu nếu chấp nhận đặc tính đo sáng RAW) trên máy để có JPEG giao nhanh ngay, đồng thời giữ `ARW` áp profile/LUT sạch trên PC (`tools/look_lab.py` / Lightroom).
2. **Nếu tiếp tục Phase 5 (Nghiên cứu trên thân máy — chỉ khi Sếp phê duyệt thân test riêng và đọc xong `Body Version`)**:
   - Đóng băng hoàn toàn mọi nhánh `.ko` / `waisiwei17` / `tinthien7918`.
   - Phát triển nguyên mẫu sạch theo **Kiến trúc (C)** (Clean-Room MIT `/dev/mem` `mmap2` + Session-Locked Pre-Capture + 2 LUT trong `.rodata` + `/tmp_bt`-only upload `<= 32 KiB`), tuân thủ mọi chốt chặn tại `MINIMAL_CAPTURE_ARCHITECTURE.md`.
