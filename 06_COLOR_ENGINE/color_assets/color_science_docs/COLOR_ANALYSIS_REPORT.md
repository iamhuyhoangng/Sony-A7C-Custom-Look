# Khả thi của HOANG FL và HOANG CLEAR

**Kết quả Phase 1.** Có cơ sở phát triển cả hai trên PC. Chưa có phép đo đủ để đặt tên một LUT hiện có là HOANG FL, định lượng độ giống FL hoặc công nhận JPEG đã đạt yêu cầu.

## HOANG FL

Sony mô tả FL của A7C II bằng tương phản rõ, màu nền trầm và sự nổi bật của bầu trời, cây xanh. Ảnh minh họa chính hãng hữu ích để đối chiếu cảm nhận. Chưa xác minh được bộ ARW + JPEG FL cùng lần chụp kèm ảnh đối chứng phù hợp để suy ra đường cong, ma trận hoặc hue mapping. FL, FL2 và FL3 được cộng đồng đóng gói cùng nhau không chứng minh chúng xuất phát từ ILCE-7CM2. [Sony Help Guide](https://helpguide.sony.net/ilc/2360/v1/en/contents/0411B_creative_look.html) · [Ảnh ví dụ Sony Asia](https://experience.sony-asia.com/sg/home/exploredetail/170)

Nếu có bộ ảnh tham chiếu, cần giữ nguyên ARW/JPEG, thông tin model, FL mặc định hay đã chỉnh, WB và shift, DRO, ISO, lens, phơi sáng, không gian màu và EXIF. Ưu tiên có cặp A7C và A7C II cùng cảnh tĩnh, ánh sáng, ống kính và phơi sáng đo được; ảnh cặp gốc từ A7C II một mình chỉ xác định phía đích. Cặp chụp thêm ở ST cùng điều kiện giúp tách tác động riêng của FL. Không dùng JPEG qua mạng xã hội hay preview ARW làm chuẩn định lượng.

| Thành phần cần tái tạo | Phương pháp trên PC | Giới hạn với converter đã đọc |
|---|---|---|
| Tone, contrast, shadow response, highlight roll-off | Đo L* từng mảng xám, giữ phần trắng chưa clip; so đường cong và độ dốc vùng sáng/tối. | Curve đơn điệu lượng tử hóa, không khôi phục kênh đã cháy. |
| Color matrix, saturation, hue mapping và color separation | Fit ma trận cơ sở, sau đó đo phần dư theo hue/chroma, đặc biệt da, lá và hoa. Kiểm tra màu khác cùng độ sáng. | Lưới dư thưa có thể tách một số vùng màu. Ranh giới hẹp hoặc đường cong phi tuyến mạnh có thể sai. |
| Gamut mapping, WB, màu da | Quy đổi ảnh có ICC về cùng chuẩn, giữ một bản unclipped để chẩn đoán; đo patch trung tính, da và màu bão hòa theo từng nguồn sáng. | Ma trận/lưới tĩnh không biết vật thể, nguồn sáng hoặc vùng da; không có bảo đảm giữ da khi nền cùng hue. |

## HOANG CLEAR

Điểm xuất phát cho ảnh dịch vụ là JPEG Creative Style Standard hoặc Portrait có ghi đầy đủ thiết lập, và bản dựng ARW cố định trong Lightroom Classic làm đối chứng. Chọn profile sau khi đánh giá cùng một cảnh. Style Box của A7C hỗ trợ nhiều biến thể với contrast, saturation và sharpness; Setting Effect ON có thể phản ánh Creative Style lên Live View. Đây là phương án dùng tính năng hãng nếu JPEG trực tiếp quan trọng. Chưa có recipe CLEAR đã thử trên thân. [Creative Style](https://helpguide.sony.net/ilc/2020/v1/en/contents/TP1000139964.html) · [Live View](https://helpguide.sony.net/ilc/2020/v1/en/contents/TP1000115511.html)

**Tách ám vàng Tamron khỏi cân bằng trắng.** Dùng ảnh sẵn có nếu đủ đối chứng. Thiết kế phép so gồm cùng thân, thẻ xám và da trong một vùng sáng, cùng góc chiếu, cùng phơi sáng hiệu dụng, không filter màu, giữ profile và thiết lập RAW giống nhau. Tamron tối đa 75 mm, Viltrox cố định 85 mm: lấy cùng vùng patch, kiểm soát flare, tránh phản xạ lá cây/áo màu thay đổi khi đổi khung hình. Dùng WB theo thẻ xám **riêng cho từng điều kiện sáng**, kèm một loạt AWB để đánh giá sử dụng thực tế. Nếu b* của xám và da chỉ đổi ở AWB, chưa có cơ sở bù vàng cho ống kính trên mọi ảnh. Nếu lệch còn lặp lại sau chuẩn hóa, đo dấu, biên độ và độ ổn định trước khi cân nhắc hiệu chỉnh.

**Nghiệm thu màu.** Chia dữ liệu theo buổi/cảnh để tập kiểm không chứa bản gần trùng từ tập fit. Bao phủ nắng sáng, trưa, chiều, râm, âm u, ngược sáng, đèn trong nhà, ISO thấp/cao. Báo cáo ΔE00 trung vị, phân vị 95 và cực đại theo nhóm patch, sai góc hue cho màu đủ chroma, sai chroma, độ trung tính của trắng, phần trăm clip mỗi kênh và banding trên gradient. Ghi kết quả riêng cho da, trời, lá, hoa hồng/tím/trắng. So 3 mức: JPEG gốc, áp LUT trên PC, JPEG thực trên máy khi được phép. Chốt ngưỡng với người dùng sau baseline. Hiện chưa có số đo, ảnh trước/sau hay file .cube đạt chuẩn.
