# Hai look trong RAM · thiết kế tối giản

**Đã triển khai trên PC.** Lớp CaptureSession dùng lại OfflineSession ở commit 10671ab để kiểm tra kích thước hai lưới, công bố cả cặp, chọn tham chiếu bất biến, giữ frame và trả snapshot gốc. FL trong test là buffer giả. CLEAR có LUT nghiên cứu 17³ sRGB riêng. Mô hình chưa đóng gói LUT cho camera. Lớp quản lý frame (`../simulation/capture_session.py`) · Hai slot Phase 2 (`../simulation/offline_session.py`)

| Lựa chọn | Tài nguyên và thời điểm | Điều kiện và giới hạn |
|---|---|---|
| Nhúng hai look tự sở hữu | Hai lưới RGB8 17³ cần 29.478 byte dữ liệu thô. Nếu dùng đúng record Studio, bundle hai record cần 4.336 byte gồm header và CRC. Hai cách biểu diễn cho kết quả màu khác nhau. | Tránh được việc mở thẻ kể cả lúc chọn look. Đổi dữ liệu cần bản mới. Chưa chứng minh định dạng nào được backend thân thật tiêu thụ đúng. |
| Nạp một lần trước phiên | Chuẩn bị cả hai buffer, kiểm toàn bộ cặp rồi mới công bố. Đường nạp kết thúc trước khi cho phép chụp. | Có thể đổi cặp giữa các phiên. Thiếu file, sai kích thước, lỗi slot thứ hai hoặc thiếu RAM phải giữ màu gốc. Cần giới hạn byte và validator theo đúng định dạng thật. |
| Khi đang chụp | Không tìm file hay module. Mỗi frame giữ tham chiếu đến bộ tham số đang dùng. | Loại bộ quét của picker, đường đọc lại theo danh mục, fallback filesystem hãng/block, rescan khi mở menu của core và reader boot. Đối với loader hiện tại, cấu hình “ưu tiên RAM” vẫn chưa đủ. Đối chiếu từng đường (`../audit/PHASE2_STORAGE.md`) |

**Chuyển và khôi phục.** Cùng một khóa tuần tự hóa frame mới, sự kiện từng đầu ra, xác nhận idle, đổi màu và reset. Một vé idle cũ mất hiệu lực sau mỗi sự kiện hoặc reset. JPEG/RAW có thể hoàn tất độc lập và các frame có thể kết thúc ngược thứ tự. Nguồn phải xác nhận idle sau completion cuối cùng. Sự kiện ngoại lai, trùng, sai thứ tự, hết chỗ theo dõi hoặc disconnect khóa phiên. Reset lúc bận bị từ chối. Reset lặp sau xác nhận idle mới trả cùng snapshot gốc. Khi mất kết nối, trạng thái khôi phục trên máy là chưa biết.

**Tập thành phần.** Thiết kế chỉ cần hai asset gốc có quyền phù hợp, bộ kiểm dữ liệu trước phiên, quản lý tham chiếu và cổng đổi/khôi phục. Không có Auto-Boot, sửa boot, menu thay thế, USB, ghi Flash/NVRAM hay bộ quản lý module động trong mô hình. Chưa có giao diện điều khiển chính thức và backend JPEG/Live View phù hợp trên ILCE-7C. Không tạo payload thiết bị.

**Điểm chưa ánh xạ.** Giới hạn 16 frame, khóa Python, định danh bằng đối tượng, byte snapshot và nguồn xác nhận idle đều thuộc PC. Thiếu bằng chứng cho ngân sách RAM, định dạng ISP, tính nguyên tử khi đổi, thời gian sống của DMA/ISP/Live View, đồng bộ giữa CPU và khôi phục mọi tham số màu trên camera. Test chặn năm API mở file/liệt kê thư mục trong phiên mock. Kết quả không định lượng I/O của plugin upstream. Test (`../tests/test_capture_session.py`) · Trạng thái thực tế (`../firmware-analysis/CAPTURE_STATE_ANALYSIS.md`)
