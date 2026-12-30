# 04 — Khoa học màu và bài học: CLEAR/FL, v5→v6, AWB, Adobe Amount, ROI

> **OWNER_ONLY mặc định:** công thức màu, dữ liệu LUT/XMP gốc, thông số chế tạo ứng viên và ảnh/ROI riêng **không** nằm trong tài liệu này. Ở đây chỉ có tri thức chẩn đoán, lịch sử phiên bản ở mức hành vi, kết quả đo tổng hợp đã ghi trong báo cáo và bài học quy trình. Chưa có bản thắng v6; không thay v5/S8; màu đóng băng.
> Bằng chứng nền: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`; `HOANG_A7C_DEC29_READINESS/03_MAKEUP_PRESERVATION.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/color/COLOR_AUDIT_VI.md`.

## 1. Chuỗi màu — chẩn đoán đúng lớp trước khi sửa

Chuỗi RAW: phổ sáng/phản xạ → sensor/CFA (metamerism, clip kênh) → black/white level, demosaic → WB gains → ma trận + HueSatMap của Camera Matching profile → LookTable/RGBTable của Look XMP theo Amount → tone curve/HSL/grading/calibration → gamut map khi xuất → màn hình. Chuỗi JPEG máy đi qua ISP Sony (Creative Style/Picture Profile/DRO/WB/sharpen/NR, 8-bit), **không** qua profile Adobe hay XMP CLEAR. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.

Nguyên tắc chẩn đoán đã chốt: ám đều trên neutral thật → WB/base; ám chỉ vùng bão hòa hoặc chỉ da/môi/lá → profile/Look/HSL; ám chỉ shadow/highlight → tone curve/grading/DRO; ám chỉ một phía khung → bounce sáng thật, không sửa toàn cục. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.

Phân biệt bắt buộc: dữ liệu CFA trong ARW không “nướng” Creative Style/DRO/WB; metadata As-Shot là gợi ý render. ACR lấy As-Shot WB làm điểm đầu nhưng không cam kết tái tạo Creative Style Sony; Camera Portrait/Standard là profile Adobe, không phải bản sao ISP. “RAW + CLEAR khác JPEG Portrait” tự nó không phải lỗi. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.

## 2. Lịch sử CLEAR/FL ở mức hành vi

- **FL** là họ mang phong cách; **CLEAR** là nền trung tính dễ dùng hằng ngày, tint ổn định, giữ makeup, không ép chất điện ảnh; phong cách để FL gánh. Màu ưa thích hơi lạnh cho gu khách không đồng nghĩa CLEAR được lạnh tím; da hồng tự nhiên không đồng nghĩa makeup bị dịch. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.
- **CLEAR v5** chỉ hợp bộ hoàng hôn/đồi thông; ở sáng thường/râm và bộ đôi đã ghi nhận: xanh gắt, ám hồng-tím, dịch makeup/foundation. Trục xám v5 sạch; lỗi nằm off-axis: đẩy chroma magenta/blue/green/red-skin và xoay hue da về hồng/magenta. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`; `memory/topics/sony-a7c-hoang-creative-look.md`.
- **v5.1:** lịch sử danh tính từng mâu thuẫn giữa các báo cáo (có lúc coi là v5 ở mức 75% mặc định, không tìm thấy cube riêng). Đo Lightroom cuối 29/12 ghi v5 và v5.1 là hai tile/group khác nhau và render khác nhau đo được; vì vậy **không** còn được viết “v5.1 chỉ là v5 giảm 25%” như sự thật đã chốt — danh tính chế tạo vẫn `OWNER_ONLY/UNVERIFIED` trong bộ bàn giao này. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`; `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- **v6A/v6B/v6C (sandbox, tách đóng băng S8/v5):** v6A cắt ám yếu nhất, gần v5 nhất ở hoàng hôn/thông nắng; v6B cân bằng khử cool/pink theo lab+synthetic; v6C như hướng v6B cộng kiểm soát magenta/purple ở shadow/da, cắt lệch da/môi/makeup mạnh nhất trong synthetic. Cả ba chủ yếu **nén chroma**; hue xanh và son đỏ xoay cam **chưa sửa hết**. Bằng chứng: `HOANG_A7C_DEC29_READINESS/01_EXECUTIVE_REPORT_VI.md`; `HOANG_A7C_QA_CONTINUE_DEC29/rc1_color/COLOR_ROOT_CAUSE_SPEC_VI.md`.
- **Không bản thắng:** chấm mù A–I đã sẵn sàng, chủ dự án chưa chấm, decode để riêng; không bản nào thay v5/S8 trước mắt chủ dự án. ΔE synthetic nhỏ hơn không tuyên thắng. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.

## 3. Benchmark Camera Light và các cảnh

- Gate A trên ACR thật với RAW ILCE-7C được phép xác nhận Camera Matching có Light/Portrait/Standard/Neutral cho đúng body; **Light là benchmark thẩm mỹ ưu tiên**. Không đồng nhất Adobe Camera Light với Creative Style Light trên thân. Bằng chứng: `HOANG_A7C_DEC29_ADOBE_ACCEPTANCE/01_EXECUTIVE_REPORT_VI.md`; `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
- Gate C mới render một khung chân dung/đồi thông được phép ở WB cố định, slider 0. Các cảnh makeup cận mặt, áo dài trắng, quân phục, đồi chè, trời xanh, ngược sáng, râm lạnh/ấm: `UNVERIFIED` trên Adobe thật vì chưa có khung được phép rõ ràng; không lấy ảnh khách thay thế. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
- Quy tắc khung râm đã chốt: bounce xanh chỉ dưới cằm/cổ/tay/váy trắng trong bóng với da mặt sạch là ám cục bộ cho mask WB, không trừ điểm ứng viên toàn cục. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.

## 4. Hành vi theo vùng màu (synthetic + lab, không phải ROI thật)

Mọi số dưới đây là mô phỏng patch/cube hoặc lab tương đối, **không** phải render Adobe, không phải phổ đo thật, không phải ROI ảnh thật. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/color/COLOR_AUDIT_VI.md`.

- **Da/makeup/môi:** v5 đẩy chroma môi mạnh nhất và xoay da/makeup hồng về tím; v6B/C bớt đẩy, v6C gần input synthetic nhất. Nhưng môi vẫn bị đẩy chroma ở mọi bản; v6B/C giảm tương phản đỏ môi–da so v5 trên patch — nghiên cứu môi gợi ý tương phản đỏ là tín hiệu tích cực nên đây là điểm kiểm mắt, không tự động là cải tiến. Son đỏ là ngoại lệ: v6 xoay cam mạnh hơn v5 trong synthetic, phải kiểm riêng, không suy từ son pink/magenta. Bằng chứng: `HOANG_A7C_DEC29_READINESS/03_MAKEUP_PRESERVATION.md`; `HOANG_A7C_QA_CONTINUE_DEC29/rc1_color/COLOR_ROOT_CAUSE_SPEC_VI.md`.
- **Foundation–cổ:** foundation vốn làm da sáng hơn/ít đỏ/ít vàng; Look cắt thêm đỏ có thể chồng thành bợt trên makeup đậm trong khi vừa trên da trần. Cảnh báo khi mặt–cổ tách hue mạnh hơn tham chiếu. Bằng chứng: `HOANG_A7C_DEC29_READINESS/03_MAKEUP_PRESERVATION.md`.
- **Quân phục olive / thông / chè / lá:** v6 thắng về **chroma** xanh (bớt gắt/neon) nhưng không thắng về **hue** — hue xanh còn xoay đáng kể trên pine/tea/army trong synthetic; lá có thể bớt gắt mà vẫn ngả vàng. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- **Áo dài/váy trắng:** trục xám sạch; váy ấm/lạnh gần như không đổi giữa các v6 trong synthetic; rủi ro chính là mất chi tiết ren ở highlight/clip và ám môi trường đúng vật lý bị chẩn đoán nhầm thành lỗi LUT. Tiêu chí: da không lạnh/tím hơn váy trong cùng vùng râm. Bằng chứng: `HOANG_A7C_DEC29_READINESS/03_MAKEUP_PRESERVATION.md`.
- **Highlight/shadow:** highlight ấm mất chroma tương tự ở các bản; khác biệt ngược sáng nằm chủ yếu ở shadow da, không ở rim/highlight. Cool shadow: v6 giảm mạnh ám tím so v5 trong synthetic. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- **Trời cyan/blue:** v6 bớt “điện” nhưng hue trời vẫn dịch; kéo HSL Green/Aqua sửa lá sẽ đụng trời cùng lúc. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.
- **Chân dung/đồi thông thật:** mới có một khung Gate C; chưa chấm mù nên chưa kết luận thẩm mỹ. `UNVERIFIED` cho mọi cảnh còn lại trên Adobe thật.

Tiêu chí makeup đúng là **quan hệ trong cùng khung** (môi–da, blush–da, da–váy, da nắng–da râm, foundation–cổ, thứ tự hue môi/blush/da, highlight da–váy), không phải đích Lab tuyệt đối: Lab đổi theo phổ sáng/WB/base/Amount/gamut/lớp makeup. Chưa có ngưỡng PASS/FAIL cứng vì chưa có ROI thật để hiệu chuẩn. Bằng chứng: `HOANG_A7C_DEC29_READINESS/03_MAKEUP_PRESERVATION.md`.

## 5. AWB — tách trục, không recipe tối ưu

Bảy trục không được trộn: Priority Set in AWB (chỉ khi WB Auto), WB Shift B/M, Kelvin cố định, Adobe Temp/Tint, Creative Style, Camera Matching, RAW As-Shot/JPEG OOC. Cấm quy đổi số shift sang Tint; cấm suy cấu hình từ EXIF; LCD chưa hiệu chuẩn chỉ để phát hiện, không kết luận. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.

Bảng quyết định sáu cấu hình C1–C6 và mười cảnh (nắng, mây, thông, chè/cỏ, ngược sáng, hoàng hôn, quân phục+áo dài, makeup hồng, sáng hỗn hợp, JPEG giao nhanh) là **giả thuyết điểm bắt đầu + dấu hiệu chuyển dự phòng**, không phải optimum; Quick screening không phải tối ưu hoá; recipe chỉ chốt khi hiệu ứng lặp lại ở nhiều điều kiện sáng hoặc có cơ chế rõ. Độ hạt shift hiển thị thật trên FW 2.03 (bước 0.25/0.5/1) là `UNVERIFIED` — phải ghi giá trị thật máy hiển thị, không lặng lẽ làm tròn. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.

## 6. Adobe Amount — giảm kép và kế thừa XMP Lightroom (bài học đắt nhất 29/12)

- Bản có hậu tố `_75` ở Amount 100 **đã là 75%**; đặt thêm slider 75 là giảm lần hai xuống vùng khoảng 56,25%, không dùng thường quy. Đo trực tiếp ACR v6B_75 Amount 75 cho kết quả ở vùng giảm kép đó; không tuyên bằng tuyệt đối vì MAE phi tuyến/clipping. Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.
- v6B Amount 75 và v6B_75 Amount 100 pixel-identical trên khung đo; Amount 0 được hỗ trợ; quan hệ 0–75–100 tuyến tính trên khung đã đo. Không suy ra mọi khung/mọi phiên bản Adobe. Bằng chứng: `HOANG_A7C_DEC29_ADOBE_ACCEPTANCE/01_EXECUTIVE_REPORT_VI.md`.
- **Đính chính quan trọng:** kết luận trung gian “Lightroom không áp Amount” đã bị bản parity cuối sửa lại. Nguyên nhân đã chứng minh là **workflow import/kế thừa XMP lần đầu**: export kế thừa lúc import rơi hoàn toàn Look, chỉ còn base, dù UI hiện tên profile/Amount và slider disabled. Chọn trực tiếp trong Lightroom khớp ACR tương ứng với residual nhỏ phù hợp khác biệt phiên bản Camera Raw. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- Workflow dùng ngay: chọn trực tiếp profile `_75` để Amount 100, hoặc bản thường Amount 75 — hai đường pixel-identical trên khung test. Sau import mới, nếu slider Amount disabled/không có hàng Amount thì không tin trạng thái kế thừa, chọn lại profile trực tiếp. Không Reset khung có crop nếu muốn giữ crop. Cơ chế nội bộ của lỗi kế thừa và hành vi Read Metadata trên catalog mới tinh: `UNVERIFIED`. Bằng chứng: `HOANG_A7C_LR_PARITY_FINAL_DEC29/01_BAO_CAO_LR_PARITY_FINAL_VI.md`.
- Amount mô phỏng blend trong synthetic **không** phải semantics Adobe; dải Amount hỗ trợ/ngoại suy trên 100 cho chính các Look này chưa kiểm chứng, không dùng. Bằng chứng: `HOANG_A7C_DEC29_READINESS/02_CLEAR_COLOR_SCIENCE.md`.

## 7. ROI đã rút lại và kỷ luật đo

- ROI đã rút lại không được dùng lại làm bằng chứng; synthetic patch tự chế không thay ROI thật. Manifest ROI research lệch layout không dùng làm khóa; bản QA khớp manifest là bản canonical để trích dẫn hình học/phân loại, nhưng ngưỡng Lab tuyệt đối vẫn `UNVERIFIED` khi chưa có protocol khóa. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/color/COLOR_AUDIT_VI.md`; `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`.
- Gate D ROI makeup/da trên render Adobe thật: `UNVERIFIED` — chưa chạy đo ROI ngữ nghĩa; synthetic chỉ là chẩn đoán. Bằng chứng: `HOANG_A7C_DEC29_ADOBE_ACCEPTANCE/01_EXECUTIVE_REPORT_VI.md`.
- ICC: lỗi không gian trắng giữa ICC Adobe sRGB và công cụ đo TIFF16 đã được chứng minh và có ứng viên sửa sandbox; công cụ đo không tự tuyên hai ảnh tương đương. Chi tiết vận hành thuộc báo cáo QA, không lặp công thức tại đây. Bằng chứng: `HOANG_A7C_QA_CONTINUE_DEC29/icc/ICC_INVESTIGATION_VI.md`.
