# 08 — Tham chiếu mã nguồn mở, giấy phép và quyền sử dụng

> **Không sao chép code/tài sản/phụ thuộc** từ bất kỳ nguồn cộng đồng nào trong tài liệu này. Không hướng dẫn bypass/cài đặt/can thiệp firmware. ABayCine = `LICENSE_CONFLICT_HOLD`, 0 code. Ô nào tài liệu local không ghi thì `UNVERIFIED`, không suy từ repo/model khác.
> Bằng chứng nền: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`; `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.

## 1. OWNER_REPORTED_PERMISSION — đọc đúng, không chuyển nhượng

- Trong tài liệu local đã rà soát, **không tìm thấy văn bản giấy phép/cho phép độc lập** có thể kiểm chứng cho việc tái sử dụng code cộng đồng ngoài giấy phép ghi tại từng repo; bất kỳ “cho phép” nào do chủ dự án báo lại (`OWNER_REPORTED_PERMISSION`) đều là **báo cáo của chủ dự án, không phải giấy phép chuyển nhượng được** cho người tiếp quản, không thay văn bản tại commit đã pin, và không mở khóa `LICENSE_CONFLICT_HOLD`. Trạng thái kiểm chứng độc lập: `UNVERIFIED`.
- Hệ quả: người tiếp quản mặc định **clean-room / chỉ học khái niệm**, không copy code/repo khi quyền chưa rõ; muốn dùng lại phải có văn bản nhất quán tại commit đã pin + quyết định của chủ dự án (và pháp lý khi liên quan thương mại). Bằng chứng quy tắc: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `memory/topics/sony-a7c-hoang-creative-look.md`.

## 2. Bảng dự án cộng đồng

URL công khai dưới đây ghi theo owner/repo đã lưu trong tài liệu local; commit/tag chỉ ghi khi tài liệu local đã xác minh, còn lại `UNVERIFIED`.

| Dự án | URL công khai | Commit/tag đã xác minh | Model/FW tuyên bố | Mức bằng chứng | Học được gì (khái niệm) | Đã dùng? | Giấy phép | Phân phối lại |
|---|---|---|---|---|---|---|---|---|
| sony-a7c-open-plugin | https://github.com/waisiwei17/sony-a7c-open-plugin | `UNVERIFIED` (v1.0.1 theo Phase 21) | ILCE-7C FW 2.00 | Lịch sử/rủi ro; issue beta cũ: restart khi chụp/playback, sửa database, mất ảnh vừa chụp | Kiến trúc plugin có thể gây mất ảnh — bác bỏ tuyên bố tuyệt đối | Không | `UNVERIFIED` trong ledger local | Không; hồi sinh cần pin+licence+bằng chứng FW 2.03 từ đầu |
| sony-a7c-fw203-adapter | https://github.com/yyffqq261020-yu/sony-a7c-fw203-adapter | V051 path `12801d5eeff1e407af85f831cf7e6b8d50b353ca`; KNOWN_ISSUES `da341bd436733e8597f836b3d431e67dc7b53aed` | ILCE-7C FW 2.03 adapter của upstream FW 2.00 | Một báo cáo chủ máy chuyển tiếp cho ScreenCal; bản trước treo/tháo pin, chớp màn/restart | Rủi ro toggle nhanh, rollback không tự động, uninstall xóa cả file không rõ | Không tích hợp | PolyForm Noncommercial 1.0.0 + Required Notice | Không cho việc có phí khi chưa quyết định owner/pháp lý |
| sony-a7c-lut-and-menu | https://github.com/tinthien7918/sony-a7c-lut-and-menu | `UNVERIFIED` (v1.2.1, superseded) | FW 2.02 đầy đủ hơn; 2.03 port/beta | Tiền nhiệm superseded; có thành phần bền vững ở một số bản | Không gọi toàn bộ là “không ghi gì vào máy” | Không | Không nhất quán trong hiển thị/tài liệu | Không; lịch sử/rủi ro only |
| ABayCine | https://github.com/tinthien7918/ABayCine | Tag target **chưa chứng minh**; main head lúc truy cập `7a555d9c8ab7438336767859a2e4a5042da3f9d5` không khẳng định là tag; v4.4.1 Beta | ILCE-7C FW 2.03 claim tác giả | README claim LookPicker/Custom cube; tác giả tự ghi test clip ngắn, xin feedback dài/freeze/nhiệt; không tester độc lập, không đo stills/burst/card/power/soak | Danh sách rủi ro: glitch/freeze khi đổi format, disclaimer crash/hỏng thẻ/quá nhiệt, không emergency brick-recovery | **0 code/tài sản/phụ thuộc** | Xung đột GPL-3.0 vs MIT trong NOTICE vs PolyForm NC module đóng gói + kernel GPL | **Cấm** theo `LICENSE_CONFLICT_HOLD` tới khi có văn bản làm rõ tại commit pin + bằng chứng stills độc lập |
| AlphaPrism prism-research (FilmSimulations/E0888) | https://github.com/AlphaPrism-dev/prism-research | Evidence path `9aac9f102f685b6ae2cc19df1d769f4b0ad77972`; film_sims README path `931551399e52ffc07cd81c3a71e66694332dfd14` | ILCE-7C FW 2.03 thân máy của project + emulator; fallback bảng sensor A6400 | Sweep 22–54 giây, một body; parity ΔE có fallback A6400/JPEG resize/cảnh tối; MenuTouchFull emulator only; As-Shot WB preservation chính project nói chưa verified | Xung đột hook là thật; live-view check không lập parity file ghi; tháo pin không luôn undo ma trận màu | Chỉ khái niệm clean-room trong simulator (xem §3), 0 phụ thuộc ngoài | MIT cấp repo; root NOTICE/copyright-holder thiếu, notice từng file chưa audit | Không nâng verdict; cần replication độc lập + audit NOTICE/từng file trước mọi tái sử dụng |
| prism-loader | https://github.com/AlphaPrism-dev/prism-loader | `UNVERIFIED` (chỉ nhắc qua issue #3) | `UNVERIFIED` | Mention-only | Không suy từ prism-research | Không | `UNVERIFIED` | Không |
| AlphaPrism devices (schema FW profile) | https://github.com/AlphaPrism-dev/devices | `18854585da73b8e3da31b58cc8938049db6fe551` theo kiểm toán LCD | Metadata model/FW | Chỉ cấu trúc trường danh tính | Chuẩn hóa hiển thị trạng thái NO-GO chỉ-đọc | Clean-room schema trong simulator, cấm deployer | MIT theo kiểm toán LCD | Chỉ khái niệm/schema; audit lại trước khi dùng ngoài |

Bằng chứng bảng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`; `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_AUDIT.md`.

## 3. Điều dự án đã “dùng” — clean-room, 0 phụ thuộc ngoài

Kiểm toán LCD ghi ba áp dụng clean-room cho simulator offline: framing guides/aspect masks (toán thuần, loại trừ nguồn PolyForm-NC và ABayCine), event/input dispatch abstraction (khái niệm enum phím logic, không lấy mã phím FW), FW profile metadata schema (chỉ danh tính, cấm USB deployer). OSD bitmap/Morton của phần cứng bị **loại** vì font desktop cho tiếng Việt sắc nét hơn. Mọi mục đều 0 dòng sao chép từ nguồn `LICENSE_CONFLICT_HOLD`/PolyForm-NC/GPL. Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_AUDIT.md`.

## 4. Thư viện QA offline (không phải firmware máy ảnh)

- Kệ permissive (tifffile/colour-science/NumPy/SciPy/LittleCMS/Pillow/scikit-image/OpenCV/ExifRead/OpenColorIO/pytest): lõi BSD-3/MIT/MIT-CMU/Apache-2.0 như đã liệt kê, nhưng notice native đóng gói trong wheel chưa audit (OpenBLAS, Pillow natives, OpenCV wheel FFmpeg/Qt LGPL). Inventory không phải phê duyệt; cần pin artifact hash + SBOM/notices audit trước tích hợp. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- Kệ copyleft (rawpy/LibRaw, ExifTool): wrapper MIT không relicense LibRaw (LGPL-2.1-only OR CDDL-1.0); ExifTool Artistic-1.0-Perl OR GPL-1.0-or-later. Cần quyết định tuyến giấy phép rõ ràng; ExifTool chỉ comparator trừ khi được duyệt. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- Nguồn chính hãng/tài liệu (Sony Help Guide/spec, Adobe Help/DNG spec) chỉ trích dẫn URL, không sao chép bảng độc quyền Adobe/Sony vào bộ bàn giao. Bằng chứng: `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.

## 5. Điều kiện đóng một khoảng trống OSS

Chỉ đóng khi đủ đồng thời: commit đã pin + giấy phép/NOTICE chính xác + đúng ILCE-7C + đúng FW 2.03 + bằng chứng thân máy độc lập. Thiếu một yếu tố thì giữ nguyên phán quyết cũ. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
