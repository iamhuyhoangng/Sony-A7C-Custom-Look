# 11 — Chưa biết và chưa kiểm chứng (UNVERIFIED)

> Danh sách này là một phần của bàn giao, không phải phần phụ: mọi mục dưới đây **không** được viết thành sự thật ở tài liệu khác. Khi một mục được đóng, ghi bằng chứng mới kèm điều kiện đo; đóng tài liệu không tự nâng verdict.
> Bằng chứng tổng: `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.

## 1. Thân máy / firmware

- Toàn bộ 18 chức năng trên ILCE-7C FW 2.03: **0/18** kiểm chứng độc lập. Menu/ISP parity, metering, burst/buffer/card/power/nhiệt, database Protect, recovery thân máy: `UNVERIFIED`.
- Hành vi thuật toán BIONZ/AWB của ILCE-7C: không công khai, `UNVERIFIED`. Bằng chứng: `PHASE22E_MUSE_RESEARCH/01_SONY_COLOR_SCIENCE.md`.
- Độ hạt WB Shift hiển thị thật trên FW 2.03 và việc shift lưu riêng theo preset: `UNVERIFIED`, phải ghi giá trị thật khi test. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.
- Hiệu ứng Priority White/Ambience trên chính thân này từng cảnh: `UNVERIFIED`. Cấu hình AWB tối ưu: chưa tồn tại kết luận.
- Có thân máy kiểm chứng riêng không phải máy chính hay không: chưa quyết. Thời điểm/điều kiện mở khóa NO-GO/GATE-02: `UNVERIFIED`, thuộc chủ dự án.

## 2. Màu / Adobe

- Bản thắng v6 và vai trò v6A/B/C: chưa chấm mù, chưa decode — `UNVERIFIED`. Không thay v5/S8.
- Danh tính chế tạo v5.1: báo cáo từng mâu thuẫn; đo LR cuối cho thấy tile/render khác v5, nhưng công thức/dữ liệu gốc `OWNER_ONLY/UNVERIFIED` trong bộ này. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- Makeup cận mặt, áo dài trắng, quân phục, đồi chè, trời xanh, ngược sáng, râm lạnh/ấm trên Adobe thật: `UNVERIFIED` (chưa khung được phép rõ ràng). Gate D ROI thật: `UNVERIFIED`.
- Hue xanh còn xoay là chất nắng hay lỗi; son đỏ xoay cam mức chấp nhận được; tương phản môi–da giảm có hại cảm nhận không: chờ mắt chủ trên khung thật.
- Dải Amount hỗ trợ/ngoại suy trên 100 cho chính các Look này và không gian nội suy nội bộ Adobe: `UNVERIFIED`. Semantics Amount synthetic không phải Adobe.
- Cơ chế nội bộ lỗi kế thừa XMP lúc import Lightroom; Read Metadata trên catalog mới tinh chưa từng chọn trực tiếp có sửa được không: `UNVERIFIED`. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- Ngưỡng Lab/ΔE PASS cứng cho da/makeup/lá/váy: chưa hiệu chuẩn ROI thật — `UNVERIFIED`. ROI đã rút lại không dùng; manifest ROI research lệch không làm khóa.
- Màn hình/gamut xuất chuẩn cho mọi lần kiểm mắt tương lai phải ghi lại; so sánh cũ thiếu ghi chép này không nâng thành chuẩn.

## 3. LCD / UX / AF / chạm

- Parity màu Live–Playback–EVF–JPEG, colorimeter LCD, nguồn histogram/level trên thân, độ trễ HUD: `UNVERIFIED`.
- Chạm phần cứng, palm rejection, MenuTouchFull trên thân (nguồn cộng đồng emulator only), xung đột chạm/AF, thoát modal: `UNVERIFIED`.
- Eye-AF/tracking/touch-AF hit-rate/latency so stock; AF provenance cho playback frame: `UNVERIFIED`.
- LCD calibration ID14 và Playback AF frame ID15 vẫn MOCKUP ở mức readiness.

## 4. Dữ liệu / ổn định / recovery

- Bayer/black-white level/As-Shot WB/MakerNote/embedded-JPEG Stock-vs-Mod trên thân: `UNVERIFIED`.
- Soak nhiều buổi, burst dài, nhiệt/pin/thẻ thật, format/database lỗi: `UNVERIFIED`.
- Recovery bootloop/gián đoạn nguồn/USB, cứu brick: không công cụ chính hãng tìm thấy; không hứa 100%. Rollback staging không phải recovery thân máy.
- ID03 Custom Look: lõi vắng trong S8, giấy phép/version/hash từng cube `UNVERIFIED`. Movie ID09/10: DEFERRED, mọi thứ `UNVERIFIED`.

## 5. OSS / giấy phép / quyền

- Commit pin open-plugin, lut-and-menu, prism-loader: `UNVERIFIED`. Tag target ABayCine: chưa chứng minh. Artifact hash nhiều dự án: không có.
- Giấy phép open-plugin/lut-and-menu/prism-loader: `UNVERIFIED`/không nhất quán. ABayCine xung đột giấy phép — HOLD. AlphaPrism NOTICE/từng file chưa audit. Wheel native notices thư viện QA chưa audit.
- `OWNER_REPORTED_PERMISSION`: không văn bản độc lập trong tài liệu local đã rà; không chuyển nhượng; trạng thái `UNVERIFIED`. Xem `08_OSS_REFERENCE_AND_PERMISSION.md`.
- Claim cộng đồng về stills, RAW invariance, AF, playback, touch, ổn định dài hạn trên FW 2.03: thiếu kiểm chứng độc lập như bảng sáu tuyên bố ở `03_SONY_A7C_FEATURE_EVIDENCE.md`.

## 6. Mâu thuẫn đã hòa giải — không mở lại nhầm

- “Lightroom không áp Amount” (trung gian) → đã sửa thành lỗi workflow import/kế thừa XMP; chọn trực tiếp đúng. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- “Tên Camera Light/Portrait/Standard/Neutral UNVERIFIED” (readiness trước gate) → đã xác nhận trên ACR/LR thật 29/12 cho đúng ILCE-7C; vẫn không bằng JPEG máy/Creative Style. Bằng chứng: `HOANG_A7C_DEC29_ADOBE_ACCEPTANCE/01_EXECUTIVE_REPORT_VI.md`.
- “v5.1 = v5 ở 75%” → không còn viết như sự thật chốt sau đo LR cuối; danh tính chế tạo vẫn OWNER_ONLY/UNVERIFIED.
- Gate B/F/E/D trong báo cáo Adobe đầu ngày một phần đã được các báo cáo tiếp nối/LR parity cuối cập nhật; khi trích phải dùng trạng thái mới nhất và ghi rõ mốc. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`; `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
