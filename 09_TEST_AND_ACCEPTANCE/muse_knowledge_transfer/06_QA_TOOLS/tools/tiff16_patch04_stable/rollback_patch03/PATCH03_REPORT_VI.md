# Patch03 Final — TIFF16 bounded correction

Chỉ sửa công cụ TIFF16 trong sandbox VM. Không sửa LUT/XMP/AWB/S8/repo chính/
firmware/Yichen; không dùng laptop hay ảnh khách. Gói readiness gốc, Patch01
và Patch02 giữ nguyên.

## Trước (tái hiện bằng công cụ Patch02, xem evidence)

- TIFF đen 0 vs trắng 65535 với `--max-mae nan` và `--max-mae inf` đều
  exit 0, `equivalence_status=PASS`, `gate_status=PASS`.
- Profile mang tên sRGB nhưng gTRC/bTRC là gamma 1.0 vẫn cho
  `icc_is_srgb=true`, perceptual `COMPUTED`, exit 0.

## Sau

### 1. Ngưỡng không còn false PASS

- `--max-mae` phải là số hữu hạn (`math.isfinite`) trong `0..65535`;
  `--max-abs` phải là số nguyên trong `0..65535`.
- NaN, Infinity, -Infinity (kể cả dạng `--max-mae -inf`), ngưỡng âm,
  vượt giới hạn, `--max-abs` thập phân và giá trị không phải số đều bị
  từ chối trước khi đo: exit 2, `INVALID_THRESHOLD`,
  `pixel_threshold_status=INVALID`, `overall_status=FAIL`.
- JSON xuất với `allow_nan=False` (strict JSON), không chứa hằng
  NaN/Infinity; test parse bằng `parse_constant` từ chối hằng không chuẩn.
- Biên hợp lệ đã kiểm: ngưỡng 0 và 65535 cho cả MAE/max-abs, gồm cặp
  đen/trắng có MAE = max = 65535 đúng tại biên trên.
- Phép đo hợp lệ không đổi: toàn bộ test Patch01/Patch02 về pixel, ICC,
  output safety và RAM vẫn PASS.

### 2. TRC sRGB kiểm đủ ba kênh

- `rTRC`, `gTRC`, `bTRC` được phân loại độc lập `SRGB` / `NOT_SRGB` /
  `UNKNOWN` bằng cách so đường cong giải mã với đường cong sRGB từng đoạn
  (dung sai lượng tử hoá 0,002; lệch từ 0,01 trở lên là `NOT_SRGB`;
  vùng giữa là `UNKNOWN`, không mặc định là sRGB).
- `curv`: kiểm độ dài khai báo khớp kích thước tag; count 0 (linear) là
  `NOT_SRGB`; gamma đơn 1.0 là `NOT_SRGB`; gamma 2.2 là xấp xỉ nên
  `UNKNOWN`; sampled curve phải đơn điệu, đầu/cuối hợp lý và khớp sRGB
  mới được `SRGB`.
- `para`: kiểm function type 0–4, số tham số và độ dài tag; tham số được
  đánh giá thành đường cong thật, không mặc định mọi parametric là sRGB.
- Độ dài tag mâu thuẫn khai báo làm profile `ICC_INVALID` và
  `icc_srgb_status=UNKNOWN`. Bất kỳ kênh nào `NOT_SRGB`/`UNKNOWN` đều
  không tính perceptual sRGB (`PERCEPTUAL_SRGB_REFUSED`, exit 2).
- Kiểm chứng phụ: profile sRGB thật của LittleCMS (qua Pillow) được nhận
  diện `SRGB` ở cả ba kênh và perceptual `COMPUTED`, không bị từ chối oan.

### 3. Verdict tách rõ

JSON và stderr tách `measurement_status`, `pixel_threshold_status`,
`gate_status`, `overall_status` (`equivalence_status` giữ làm alias của
pixel threshold để tương thích):

- Pixel PASS nhưng gate ICC/Orientation bắt buộc FAIL →
  `gate_status=FAIL`, `overall_status=FAIL`, exit 2.
- Không đặt ngưỡng → `pixel_threshold_status=NOT_EVALUATED`,
  `overall_status=NOT_EVALUATED`; exit 0 chỉ nghĩa đo xong và gate yêu
  cầu đã qua, không kết luận tương đương.
- Chỉ khi đo xong, gate qua và ngưỡng pixel PASS mới có
  `overall_status=PASS`.

## Kiểm thử

- 33 test cũ (gồm RAM 6048×4024) + 13 test Patch03 = **46/46 PASS**
  với `TIFF16_RAM_TEST=1`; RAM peak tiến trình con 464.428 KiB.
- Bằng chứng trước/sau: `evidence/before_after_reproduction.txt`;
  log test: `evidence/test_run.txt`.

Đây là vòng sửa giới hạn cuối cho công cụ TIFF16; dừng tại đây, chờ
nghiệm thu thực tế (gate Adobe Amount) như kế hoạch.
