# Giới hạn của pipeline màu

VERIFIED trong Studio 2.02: đọc .cube 3D rồi nội suy ba tuyến tính để lấy mẫu đầu vào. Bộ fit dựng curve trung tính 96 vị trí lượng tử hóa 0–1023, ma trận 3×3, tám hệ số chroma mặc định và lưới dư Y/Cb/Cr 5×9×9. Lưới ghi sai số có dấu giới hạn biên. Gói ZVLOOK01 dùng CRC32 theo record và toàn file. 1D .cube bị trình đọc này từ chối. [Mã converter](https://github.com/tinthien7918/sony-a7c-fw202-open-plugin/blob/df785acd2499bb28bdd15b90e4bd86c3a5aefe4e/a7c-lut-studio/zvlook.js#L112)

Đây là phép xấp xỉ; hai màu ở cùng ô có thể cần hiệu chỉnh khác nhau. Preview của converter làm tròn đến ô lưới gần nhất và dùng bảng tone 256 mức. Chưa biết nội suy, gamut và thứ tự các khối đúng của từng mode JPEG/Live View. Chênh lệch preview với ảnh file phải đo riêng. Bộ đọc thiếu kiểm tra chặt cho mọi giá trị hữu hạn và thứ tự miền. Công cụ offline tương lai cần kiểm tra domain, số mẫu, hữu hạn và kích thước trước khi fit.

| Điều chỉnh | Khả năng đã có bằng chứng |
|---|---|
| Contrast, Saturation, Sharpness | Menu Creative Style nguyên bản có cả ba. Tham số cùng tên giữa hai đời không có chứng cứ về dải/tác động tương đương. |
| Highlight, Shadow, Fade, Strength | Picker 2.02 có trường và đường chuyển trạng thái cùng Contrast/Saturation. Chưa đo trên JPEG hoặc xác minh mapping phần cứng. |
| Sharpness Range, Clarity | Đây là thao tác liên quan cấu trúc không gian ảnh. LUT ánh xạ từng pixel không xác định độ nét cục bộ; chưa tìm thấy điều khiển tương đương đã được xác minh. |
| Temperature bias, tint, hue, selective color, color depth | Có thể mô hình hóa một số tác động lên màu sau WB trên PC. Chưa có API an toàn hoặc thang đo tương ứng trên đúng firmware A7C. |

Sony A7C II có tám tham số và một số hạn chế theo mode. Chép cùng tên hay giá trị sang A7C chưa tạo ra cùng phép xử lý. Ảnh RAW chứa mosaic, metadata và preview JPEG; checksum toàn ARW giữa hai lần chụp sẽ khác ngay cả ở cấu hình gốc. Phép thử tương lai phải giải mã mosaic, so black/white level và phân bố tín hiệu, kiểm metadata và preview riêng dưới phơi sáng/WB/ISO không đổi, có nhiều ảnh baseline để lượng hóa nhiễu. [Sony A7C II](https://helpguide.sony.net/ilc/2360/v1/en/contents/0411B_creative_look.html) · [Picker 2.02](https://github.com/tinthien7918/sony-a7c-fw202-open-plugin/blob/df785acd2499bb28bdd15b90e4bd86c3a5aefe4e/fw202_src/mods/look_picker/look_picker.c#L969)
