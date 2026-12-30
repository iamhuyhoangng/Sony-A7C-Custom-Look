# 10 — Khuyến nghị cho nhà phát triển tiếp theo

> Khuyến nghị này không mở khóa: màu/firmware đóng băng, máy thật NO-GO, `isp_sync_gate=0`, 0/18 thân máy, GATE-02 chờ chủ dự án. Chủ dự án là người quyết định; cố vấn/kiểm toán không tự mở rộng phạm vi.
> Bằng chứng khóa: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.

## 1. Đọc và tôn trọng thứ tự cổng

1. Đọc 02→03→04→05→08→09→11 trước khi chạm mã/tài liệu. Mọi kết luận phải kèm đường dẫn bằng chứng tương đối hoặc `UNVERIFIED`.
2. Giữ S8 Golden Snapshot và v5 đóng băng; ứng viên sandbox tách riêng, không tự merge vào mốc vàng. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.
3. Ưu tiên P0 an toàn/chụp tĩnh trước P1 chạm/LCD/custom và movie; thứ tự G1 dữ liệu → G2 capture → G4 LCD/touch. Bằng chứng: `your_files/phase22e-18-chuc-nang-roadmap-lcd.md`.
4. Builder ≠ QA ≠ Critic; self-test không phải PASS ứng viên; không lặp kiểm thử PASS khi mã không đổi; quá vòng vá cho phép thì BLOCKED kèm bằng chứng, giữ mốc vàng. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.

## 2. Việc nên làm tiếp (offline / bản sao được phép)

- **Chấm mù màu:** chờ chủ dự án chấm A–I (rút gọn Top-3 hoặc đầy đủ 11 tiêu chí) rồi mới decode/chọn vai trò v6A/B/C; không tuyên winner từ synthetic/ΔE. Hai lượt: cố định WB/Exposure và tách luminance. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`; `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- **Gate D thật:** chỉ khi chủ cấp khung được phép rõ ràng cho makeup/áo dài/quân phục/chè/ngược sáng/râm; cùng WB/slider 0, so Camera Light với các ứng viên, chấm quan hệ makeup (04 §4) + mắt chủ. Không lấy ảnh khách. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
- **Lightroom workflow:** áp workflow chọn trực tiếp profile, không tin kế thừa import; kiểm Read Metadata trên catalog mới tinh nếu chủ muốn dùng CLEAR trong LR thường quy. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- **AWB screening:** chỉ khi chủ duyệt; log tay cấu hình thật hiển thị, một biến một lần, cặp đối chứng cùng khung, không kết luận recipe/Priority từ screening. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.
- **QA ứng viên:** nghiệm thu độc lập trên đúng ứng viên được bàn giao, fail-closed, marker phiên bản; đóng khoảng trống tài liệu không nâng verdict tính năng. Bằng chứng: `HOANG_A7C_QA_CONTINUE_DEC29/harness_v2/HARNESS_AUDIT_VI.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
- **OSS:** pin commit + audit giấy phép/NOTICE/SBOM trước mọi tái sử dụng; ABayCine giữ HOLD, PolyForm-NC không cho việc có phí, copyleft cần quyết định tuyến rõ. `OWNER_REPORTED_PERMISSION` không chuyển nhượng. Bằng chứng: `08_OSS_REFERENCE_AND_PERMISSION.md`.

## 3. Điều không làm

- Không kết nối/nạp/can thiệp máy thật, firmware/bootloader/module, USB deployer khi khóa còn hiệu lực; không ký thay GATE-02; không mở Phase 23 hay dự án ngoài phạm vi. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.
- Không sửa công thức/LUT/XMP đóng băng, không tạo ứng viên màu mới, không tuyên v6 winner trước chấm mù. Dữ liệu màu riêng là `OWNER_ONLY`.
- Không sao chép code/tài sản/phụ thuộc cộng đồng quyền chưa rõ; không hồi sinh giả thuyết đã bác bỏ (03 §5, 02 §6) không bằng chứng mới.
- Không dùng ROI đã rút lại, manifest ROI lệch, ảnh khách/cá nhân, catalog chính; nghiệm thu trên bản sao/test catalog cô lập. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- Không suy bằng chứng chéo FW/model, không quy đổi shift↔Tint, không khôi phục cấu hình chụp từ EXIF, không kết luận màu từ LCD chưa hiệu chuẩn.

## 4. Tiêu chí nghiệm thu tối thiểu cho bất kỳ tuyên bố mới nào

| Tuyên bố | Bằng chứng tối thiểu |
|---|---|
| Màu ứng viên tốt hơn | Chấm mù chủ dự án + khung được phép nhiều cảnh + quan hệ makeup + cố định WB/Exposure/base/Amount |
| Amount/profile đúng | Đo TIFF16 trên đúng phiên bản Adobe, chọn trực tiếp profile, ghi workflow import/kế thừa |
| RAW không đổi | Diff Bayer/MakerNote/WB/embedded-JPEG trên cặp copy-read, hash ARW trước/sau |
| Preview khớp JPEG | Parity ΔE Live–Playback–EVF–JPEG trong ngưỡng chủ duyệt |
| AF/touch không hại | Hit-rate/latency so stock, palm rejection, thoát modal, Protect không bị gesture xóa |
| Ổn định | Soak nhiều buổi/burst/nhiệt/pin/thẻ thật, không false-success |
| Recovery | Drill + rollback hash-sạch ở đúng lớp tuyên bố; không hứa cứu brick 100% |
| OSS dùng được | Commit pin + giấy phép/NOTICE nhất quán + đúng model/FW + bằng chứng độc lập |

Bằng chứng tiêu chí: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.

## 5. Bàn giao tiếp theo nên gồm gì

Một gói duy nhất, tự chứa: phán quyết, bằng chứng, hash manifest (không tự băm chính manifest), khoảng trống, quyết định cần chủ dự án; đường dẫn tương đối; phân loại SHAREABLE/OWNER_ONLY từng nguồn; không dữ liệu khách/bí mật/đường dẫn cá nhân. Bài học đóng gói manifest tự chứa hash đã ghi trong báo cáo Patch04. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
