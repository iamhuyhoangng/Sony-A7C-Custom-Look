# 02 — Cơ sở tri thức nghiên cứu HOANG Creative Look (Sony ILCE-7C)

> Phạm vi: chỉ dự án HOANG Creative Look cho Sony ILCE-7C (α7C gốc). Tài liệu này tổng hợp báo cáo/bộ nhớ sẵn có trong workspace, **không** nghiên cứu mới, **không** thêm tính năng. Mọi kết luận chính kèm đường dẫn bằng chứng tương đối hoặc nhãn `UNVERIFIED`.
> Khóa hiện hành: màu đóng băng, kỹ thuật firmware đóng băng, máy thật **NO-GO**, `isp_sync_gate=0`, **0/18** chức năng được kiểm chứng độc lập trên thân ILCE-7C FW 2.03. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`; `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.

## 1. Dự án là gì, không là gì

- Mục tiêu: đưa hai họ look nội bộ **HOANG CLEAR** (nền trung tính, dễ dùng hằng ngày) và **HOANG FL** (họ mang phong cách) vào hệ thống thân máy ILCE-7C gốc: màu Live View, JPEG khớp preview, RAW nguyên vẹn, playback LCD, điều khiển chạm/phím cứng, giảm hậu kỳ. Không phải thêm ứng dụng desktop, biến thể preset hay công thức màu mới. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.
- Tên gọi dễ gây nhầm và đã bị reviewer bắt sửa: “Creative Look selector” (ID01) và “Film Simulation CLEAR/FL” (ID02) là **tên nội bộ dự án trong simulator**, không phải Sony Creative Look của đời máy sau; ILCE-7C gốc chỉ có Creative Style + Picture Profile. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/FEATURES_16_STILLS_MATRIX.md`; `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.
- Tương tự, HOANG CLEAR (Look hậu kỳ) khác Creative Style “Clear” trong máy; Adobe Camera Matching “Light/Portrait” khác Creative Style Light/Portrait trên thân. Trộn ba lớp thuật ngữ này là lỗi đã lặp lại nhiều lần. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`; `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.

## 2. Bản đồ bằng chứng theo giai đoạn (chỉ tóm tắt, không mở lại)

| Giai đoạn | Trạng thái ghi nhận | Ý nghĩa đúng | Bằng chứng |
|---|---|---|---|
| Phase 20 | PASS OFFLINE SIMULATOR, đóng | Simulator/logic offline đạt; không phải bằng chứng thân máy | `memory/topics/sony-a7c-phase20.md` |
| Phase 21 | Kiểm toán độc lập nguồn cộng đồng | Nguồn gốc của sáu tuyên bố tuyệt đối chưa đủ bằng chứng (xem 03/08) | `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md` |
| Phase 22E | BLOCKED / chỉ chẩn đoán | Nghiên cứu màu/AWB/OSS/QA; không mở lại tùy tiện | `PHASE22E_MUSE_RESEARCH/00_SYNTHESIS.md` |
| S2.3 | PASS OFFLINE | Một lỗi treo/dangling được đóng trong môi trường offline | `memory/topics/sony-a7c-hoang-creative-look.md` |
| S4, S5 (vòng đầu) | BLOCKED sau các vòng vá | Bằng chứng âm: kiến trúc cũ có lỗi nghiêm trọng dù stress test đẹp | `memory/topics/sony-a7c-hoang-creative-look.md` |
| S8 | PASS OFFLINE — Golden Snapshot | Mốc vàng đóng băng để quay về; không phải PASS trên máy | `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv` |
| S9–S10.1 | BLOCKED, giữ S8 | Không thay mốc vàng khi chưa qua cổng | `memory/topics/sony-a7c-hoang-creative-look.md` |
| GATE-02 | Chuẩn bị offline đạt; cổng **NO-GO** | Chờ chủ dự án ký duyệt + chạy thật trên PC; không ai ký thay | `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md` |
| CLEAR v6 sandbox | Tách khỏi đóng băng S8/v5 | Ứng viên hậu kỳ để chấm mù; chưa thay v5/S8, chưa có bản thắng | `HOANG_A7C_DEC29_READINESS/01_EXECUTIVE_REPORT_VI.md` |
| Adobe/LR 29/12 | Nhiều cổng đo thật trên bản sao được phép | Xem 04; vẫn 0/18 thân máy | `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md` |

Bài học xuyên suốt: **PASS offline/simulator/synthetic không bao giờ tự nâng thành PASS thân máy**, và đóng một khoảng trống tài liệu không nâng phán quyết tính năng nào. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/FEATURES_16_STILLS_MATRIX.md`.

## 3. Mười tám chức năng — trạng thái đếm được

Theo ma trận readiness 29/12: 16 chức năng stills gồm 13 TESTED OFFLINE (kèm giới hạn sim/partial ghi rõ), 2 MOCKUP (ID14 LCD calibration, ID15 Playback AF frame), 1 BLOCKED (ID03 Custom Look cube import); ID09/ID10 movie DEFERRED; thân máy 0/18. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`.

Nhóm ưu tiên đã chốt trong roadmap: P0 an toàn/chụp tĩnh (selector, film, live view, JPEG, RAW, EXIF, playback, Protect, stability, recovery) trước P1 UX/chạm/LCD/AF; movie hoãn sau stills; không đánh đổi P0 lấy touch/custom/movie. Bằng chứng: `your_files/phase22e-18-chuc-nang-roadmap-lcd.md`.

## 4. Năm nhánh nghiên cứu Phase 22E — kết luận còn dùng được

1. **Khoa học màu Sony:** thuật toán BIONZ X của ILCE-7C không công khai; FL chính hãng của đời sau là tham chiếu thẩm mỹ, không phải công thức chép sang; CLEAR là bài toán màu highlight chứ không chỉ độ sáng highlight; bảo vệ hue da thay vì ép một tâm màu phổ quát; màu ưa thích (preferred) khác màu tham chiếu (reference) ở trời/lá. Bằng chứng: `PHASE22E_MUSE_RESEARCH/01_SONY_COLOR_SCIENCE.md`.
2. **AWB thích ứng/chân dung:** ước lượng nguồn sáng là bài toán suy đoán, màu chiếm ưu thế trong khung phá giả định thống kê cảnh; da làm neo tốt hơn thống kê cảnh nhưng biến thiên cá nhân là thật; một WB toàn cục không đúng mọi vùng khi sáng hỗn hợp/bounce; điều khiển AWB của ILCE-7C có thật nhưng hành vi thuật toán không công khai. Bằng chứng: `PHASE22E_MUSE_RESEARCH/02_ADAPTIVE_AWB_PORTRAIT.md`.
3. **Tình báo nguồn mở:** các dự án cộng đồng đổi nhanh theo ngày, claim của tác giả không thay kiểm chứng độc lập; phân biệt rõ FW/model (chi tiết ở 08). Bằng chứng: `PHASE22E_MUSE_RESEARCH/03_OPEN_SOURCE_INTELLIGENCE.md`.
4. **Kỹ thuật QA độc lập:** kiến trúc test nhiều lớp để giết các họ false-PASS khác nhau; ΔE00 một mình chưa đủ; ROI thiếu phải báo thiếu chứ không lấp bằng placeholder; chống nhiễm/overfit khi chấm màu. Bằng chứng: `PHASE22E_MUSE_RESEARCH/04_INDEPENDENT_QA_ENGINEERING.md`.
5. **Nghiên cứu sản phẩm nhiếp ảnh:** look nằm ở đâu trong pipeline quyết định hợp đồng base; slider ngữ nghĩa ít ma sát hơn nhưng che cơ chế; hệ mở nhất vẫn cần hợp đồng base bắt buộc. Bằng chứng: `PHASE22E_MUSE_RESEARCH/05_PHOTOGRAPHY_PRODUCT_RESEARCH.md`.

## 5. Nguyên tắc bằng chứng đã trả giá mới có

- **Fail-closed:** dữ liệu thiếu/hỏng, ngưỡng vô nghĩa, hai giá trị rỗng không được cho PASS; đo thành công không đồng nghĩa hai ảnh tương đương hay nghiệm thu đạt. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`; `HOANG_A7C_QA_CONTINUE_DEC29/harness_v2/HARNESS_AUDIT_VI.md`.
- **Hash MATCH chỉ chứng minh bất biến**, không chứng minh nội dung đúng. Bằng chứng: đính chính reviewer trong `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- **ΔE nhỏ về input tổng hợp chỉ nghĩa gần input hơn**, không nghĩa đẹp hơn; xếp hạng ứng viên bằng ΔE-về-input là thiên vị đã bị reviewer chỉ ra. Bằng chứng: `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md` (P0-3).
- **Một biến một lần** khi tách trục AWB/shift/Style/EV/DRO; cặp khác hai biến chỉ kết luận được tổ hợp. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.
- **Log tay là nguồn sự thật cấu hình chụp**, không khôi phục Priority/shift/Style từ EXIF; Sony không cam kết trường EXIF chuẩn cho các mục đó. Bằng chứng: `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.
- **Không lặp lại kiểm thử PASS khi mã liên quan không đổi; không vòng lặp sửa vô hạn** — quá các vòng vá cho phép thì BLOCKED kèm bằng chứng và giữ mốc vàng. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.
- **Builder ≠ QA ≠ Critic**; tự kiểm (self-test) không bao giờ là PASS của ứng viên. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`; `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.

## 6. Điều đã bị bác bỏ / không được hồi sinh không bằng chứng mới

- Tuyên bố tuyệt đối kiểu “không ảnh hưởng RAW / không mất ảnh / Live View khớp JPEG / không ảnh hưởng AF / khôi phục hoàn toàn / ổn định dài hạn” cho các giải pháp cộng đồng FW 2.03: thiếu bằng chứng hoặc có bằng chứng phản bác ở tiền nhiệm/disclaimer. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
- Suy bằng chứng chéo FW 2.00/2.02 → 2.03, hoặc model khác (A7C II/A6400/A6700/A7 IV) → ILCE-7C. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
- Gọi toàn bộ một dòng dõi giải pháp là “không ghi gì vào máy” khi một số bản có thành phần bền vững. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
- Dùng ROI đã rút lại / manifest ROI lệch layout làm bằng chứng khóa; bản ROI canonical là bản QA khớp manifest, bản research lệch không dùng làm khóa. Bằng chứng: `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/color/COLOR_AUDIT_VI.md`.
- Kết luận recipe AWB từ Quick screening, hoặc khẳng định một cấu hình shift/Priority là tối ưu. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.

## 7. Giả thuyết còn mở (chưa phải kết luận)

- CLEAR v6A/B/C: ứng viên nào giữ vai trò nào (hoàng hôn/thông, nền hằng ngày, da/ngược sáng) — chờ chấm mù của chủ dự án, chưa decode, chưa bản thắng. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
- Hue xanh còn xoay ở v6 là “chất nắng” mong muốn hay lỗi — chỉ mắt chủ dự án trên khung thật quyết. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- Hiệu ứng Priority White trên chính thân máy này, từng cảnh: độ lớn/hướng `UNVERIFIED` tới khi có cặp đối chứng cùng khung. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.
- Cơ chế nội bộ khiến Lightroom import lần đầu rơi Look khi kế thừa XMP: hiện tượng đã chứng minh, cơ chế `UNVERIFIED`. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.

## 8. Cách đọc kho tài liệu này

Thứ tự đọc cho người tiếp quản: 02 (bản đồ) → 03 (bằng chứng tính năng/FW) → 04 (màu) → 05 (LCD/UX) → 08 (OSS/giấy phép) → 09 (khoảng trống phần cứng) → 11 (chưa biết) → 10 (khuyến nghị). File kiểm kê nguồn kèm phân loại SHAREABLE/OWNER_ONLY nằm cùng thư mục docs. Dữ liệu màu riêng, công thức, LUT/XMP gốc **không** nằm trong bộ bàn giao này và được ghi `OWNER_ONLY` mặc định.
