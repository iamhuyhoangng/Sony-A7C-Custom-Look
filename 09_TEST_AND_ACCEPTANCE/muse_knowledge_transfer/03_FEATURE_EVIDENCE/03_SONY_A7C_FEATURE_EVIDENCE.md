# 03 — Bằng chứng tính năng Sony ILCE-7C: tách FW/model, giới hạn, giả thuyết, điều đã bác bỏ

> Quy tắc đọc bắt buộc: bằng chứng chỉ có giá trị cho đúng **model + firmware + điều kiện đo** đã ghi. FW 2.00/2.02 không chứng minh FW 2.03; A7C II (ILCE-7CM2)/A6400/A6700 (ILCE-6700)/A7 IV không chứng minh ILCE-7C gốc. Thân máy dự án: ILCE-7C FW 2.03, **0/18** chức năng kiểm chứng độc lập trên thân, máy thật NO-GO. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`.

## 1. Tách bằng chứng theo firmware

| FW | Ai ở đó | Giá trị cho ILCE-7C FW 2.03 |
|---|---|---|
| **2.00** | `waisiwei17/sony-a7c-open-plugin` v1.0.1 gốc; LOOK Picker v5.2 cũng FW 2.00 (không phải open-plugin v1.x) | Lịch sử/rủi ro kiến trúc. Không tương thích trực tiếp 2.03; tác giả gốc chưa nghiệm thu từng hạng mục của adapter 2.03. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `PHASE22E_MUSE_RESEARCH/03_OPEN_SOURCE_INTELLIGENCE.md` |
| **2.02** | `tinthien7918/sony-a7c-lut-and-menu` v1.2.1 mô tả đầy đủ hơn ở 2.02; 2.03 là port/beta phụ thuộc thành phần transport ngoài, đã superseded | Tiền nhiệm đã superseded. Claim 2.02 không chứng minh 2.03, không chuyển sang dự án kế nhiệm. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv` |
| **2.03** | ABayCine v4.4.1 Beta (claim tác giả); fw203-adapter V051 (báo cáo chủ máy do maintainer chuyển tiếp); AlphaPrism E0888 (thân máy của project + emulator) | Đúng FW nhưng đều author/relayed/emulator, ngắn ngày, thiếu độc lập/soak/parity. Chưa đủ cho máy chính/chụp dịch vụ. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md` |
| **Model khác** | A6400: bảng sensor fallback trong AlphaPrism Stage 2. ILCE-7CM2/ILCE-6700/A7 IV: Creative Look PT | Không bao giờ là bằng chứng trực tiếp cho ILCE-7C. Số parity dùng fallback A6400 phải ghi kèm điều kiện đó mỗi lần trích. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`; `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md` |

## 2. Điều chính hãng đã xác nhận cho đúng ILCE-7C

- ILCE-7C gốc có **Creative Style** (Standard/Vivid/Neutral/Clear/Deep/Light/Portrait/Landscape/Sunset/Night/Autumn/B&W/Sepia + Style Box, Contrast/Saturation/Sharpness −3…+3), bị khóa Standard nếu Picture Effect/Profile khác Off; **không** có Creative Look PT như ILCE-7CM2/ILCE-6700. Bằng chứng: `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.
- Priority Set in AWB (Standard/Ambience/White) chỉ tác động khi WB = Auto; mặc định Standard. Sony mô tả White ưu tiên tái tạo trắng ở nhiệt độ màu nguồn sáng thấp — độ lớn/hướng trên thân này từng cảnh là `UNVERIFIED`. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.
- Adobe xác nhận Camera Matching có cho đúng ILCE-7C; tên hiển thị cụ thể sau đó đã được kiểm trên ACR thật 29/12: Light, Portrait, Standard, Neutral cùng các tile khác (chi tiết 04). Camera Matching không bằng JPEG máy. Bằng chứng: `HOANG_A7C_DEC29_ADOBE_ACCEPTANCE/01_EXECUTIVE_REPORT_VI.md`; `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`.
- Cập nhật firmware chính hãng 2.03 qua USB từ máy tính, không có bản thẻ nhớ; không tìm thấy công cụ chính hãng khôi phục trạng thái tùy biến/hạ cấp/cứu brick cho ILCE-7C. Bằng chứng: `HOANG_A7C_DEC29_READINESS/10_SOURCE_AND_LICENSE.md`; `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`.
- Hành vi thuật toán AWB/BIONZ của ILCE-7C không công khai; điều khiển có thật không đồng nghĩa biết thuật toán. Bằng chứng: `PHASE22E_MUSE_RESEARCH/01_SONY_COLOR_SCIENCE.md`; `PHASE22E_MUSE_RESEARCH/02_ADAPTIVE_AWB_PORTRAIT.md`.

## 3. Mười tám chức năng: bằng chứng offline, giới hạn, bước tiếp

Tóm tắt từ hai ma trận 29/12; cột “thân máy” của mọi dòng đều là 0/18 — không dòng nào được đọc thành đã chạy trên máy. Bằng chứng toàn bảng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`.

| ID | Chức năng (tên nội bộ) | Bằng chứng offline | Giới hạn / điều chưa chứng minh | Bước tiếp hợp lệ |
|---|---|---|---|---|
| 01 | Selector STOCK/CLEAR/FL | State/selector simulator; S8 QA+Critic PASS OFFLINE | Không ISP/menu thân máy; tên trùng Sony Creative Look đời sau | Đổi tên hiển thị; parity thân máy chỉ sau GATE-02 |
| 02 | Film CLEAR/FL | Render LUT đóng băng bit-exact offline | Bit-exact chứng minh tái tạo LUT đóng băng, không chứng minh chất lượng màu hay parity BIONZ; v5 giới hạn cảnh, v6 chưa thay v5/S8 | Chấm mù v6 trên bản sao; ROI Level C theo ngưỡng chủ duyệt |
| 03 | Custom cube import | Cơ chế import/rollback trong staging + adapter sandbox | **BLOCKED**: thành phần lõi vắng trong S8, chưa merge/cấp; giấy phép từng cube chưa có | Cấp qua intake GATE-02 kèm test/hash |
| 04 | Photo Live View | Simulator LCD 640×480, 9 màn; render nhanh, hash JPEG không đổi trong sim | Không sensor/EVF/metering thật; màn desktop khác LCD ngoài nắng | Protocol parity preview↔JPEG sau các cổng |
| 05 | JPEG 24MP | Pipeline synthetic 24MP offline, bit-exact | Thời gian/RAM máy ảo không suy ra BIONZ/thẻ; burst/card-busy/nhiệt/pin chưa đo | Fault-injection hàng đợi/thẻ offline trước |
| 06 | RAW preservation | Guard offline, kiểm tra không xóa; hash cặp sandbox bất biến | Bỏ qua/gác ARW offline không chứng minh Bayer/MakerNote/embedded-JPEG bất biến trên thân | Diff protocol trên cặp copy-read Level C |
| 07 | EXIF/MakerNote | Sanitize sim; verifier sandbox trên một cặp | Một cặp + synthetic; chưa diff WB/MakerNote nhiều cặp thật; lõi vắng | Cấp lõi; diff nhiều cặp copy-read, không bịa MakerNote |
| 08 | Playback color | Playback sim, hash file không đổi | Hash không đổi chứng minh không sửa file trong sim, không chứng minh màu playback đại diện JPEG | Parity Live–Playback–EVF–JPEG (+colorimeter nếu chủ chọn) |
| 09–10 | Movie PP Off / PP8 | Không có | DEFERRED toàn bộ | Chỉ mở sau stills PASS thân máy + chủ mở scope |
| 11 | MenuTouchFull | Hit-map/policy sim | Bằng chứng OSS là emulator-only; chạm phần cứng/xung đột AF chưa biết | Protocol phần cứng sau GATE-02 |
| 12 | Touch Fn / Touch AF policy | Policy fail-closed sim; lưới AF sim | AF chỉ đổi tọa độ sim; không Eye-AF/tracking hit-rate | Protocol thân máy: tắt = không dispatch, ngoài vùng không đổi AF/setting |
| 13 | Touch playback | Gesture/modal sim; Protect + xóa 2 bước trong sim | Gesture/database thân máy chưa biết | Protocol thân máy; gesture không bao giờ xóa Protect |
| 14 | LCD calibration | **MOCKUP** monitor-only | Không phải hiệu chuẩn LCD máy; chưa colorimeter; lưu ý giấy phép đường ScreenCal | Quyết định giấy phép + colorimeter; hiệu chuẩn không đổi file JPEG |
| 15 | Playback AF frame | **MOCKUP** biến đổi tọa độ sim | Khung vẽ chứng minh toán biến đổi, không chứng minh nguồn gốc AF | Protocol nguồn gốc AF từ bản ghi thân máy |
| 16 | Protect/trash | Fail-safe offline mạnh, kể cả lỗi quyền/IO mô phỏng | Database Protect/delete trên thân/thẻ lỗi chưa chứng minh | Protocol DB thân máy; không nới fail-safe |
| 17 | Stability/soak | Soak synthetic + fault injection, không mất frame | Không burst/nhiệt/pin/thẻ thật; scaling chưa tối ưu | Quyết định scaling offline; soak thân máy sau cổng |
| 18 | Recovery/rollback | Drill + rollback staging hash-sạch offline | Rollback staging không phải recovery thân máy; trạng thái không liên lạc được thì trung tâm dịch vụ, không hứa 100% | Chủ ký duyệt + chạy PC thật trước mọi bước thân máy |

## 4. Sáu tuyên bố tuyệt đối — phán quyết giữ nguyên từ Phase 21

| Tuyên bố | Phán quyết bằng chứng |
|---|---|
| Không ảnh hưởng RAW | Thiếu bằng chứng; rủi ro cao nếu RAW là bản cứu hộ duy nhất |
| Không mất ảnh | Có bằng chứng phản bác ở tiền nhiệm/disclaimer; chưa đo burst/buffer/card/power FW 2.03 |
| Live View khớp JPEG | Thiếu parity ΔE độc lập LCD–EVF–Playback–JPEG |
| Không ảnh hưởng AF | Thiếu hit-rate/latency so với stock |
| Khôi phục hoàn toàn | Có bằng chứng phản bác “sạch tuyệt đối mọi trường hợp” |
| Ổn định dài hạn | Tuổi đời công khai tính bằng ngày/tuần; chưa soak nhiều buổi/hàng nghìn shot |

Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.

## 5. Giả thuyết / điều đã bác bỏ / bước tiếp

- **Giả thuyết còn mở:** selector ≤2 thao tác và preview=JPEG cùng look trên thân; parity màu Live/Playback/EVF/JPEG trong ngưỡng chủ duyệt; touch không cướp AF. Tất cả là tiêu chí nghiệm thu tương lai, chưa phải kết quả. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.
- **Đã bác bỏ cách đọc:** PASS simulator = PASS máy; claim README/tag = bằng chứng stills; số parity có fallback A6400 = số ILCE-7C thuần; emulator MenuTouchFull = chạm thân máy. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- **Bước tiếp hợp lệ duy nhất theo khóa hiện hành:** việc offline/sandbox và test Adobe trên bản sao được phép; mọi bước thân máy chờ GATE-02 (chủ ký duyệt + chạy PC thật) và quyết định riêng của chủ dự án. `UNVERIFIED`: thời điểm/điều kiện mở khóa — không suy đoán trong tài liệu này.
