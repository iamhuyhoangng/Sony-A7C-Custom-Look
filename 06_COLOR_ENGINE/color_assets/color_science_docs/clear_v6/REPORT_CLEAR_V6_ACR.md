# CLEAR v6 ACR + cặp thật 2026-12-24 — báo cáo sandbox

Khóa giữ nguyên: 0/18 body-verified ILCE-7C FW 2.03, REAL CAMERA NO-GO, isp_sync_gate=0, S8 COLOR DESIGN FREEZE, FIRMWARE FROZEN. Ứng viên sandbox, chưa thay v5/S8.

## Bất biến / bảo mật
- S8 ZIP SHA-256 `7140ec973cb2ec0c80235426e2ba5a3102c6ae45b477e832e74f0efb82fbb13d` trước=sau; v5 cube `8b10a2c30d9b85e73bfe94fb0f3479ff9232c7a089ccd67697ed9cc41bf47289` trước=sau.
- Drive chỉ-đọc: đọc 94 file (30 ARW `RAW/Lọc` + 30 OOC JPG khớp tên + 34 Hoàn chỉnh), MD5+size trước=sau **94/94**, tải theo lô vào `/tmp/a7c_v6_pair_eval/` rồi xóa sạch (thư mục không còn tồn tại). 0 ảnh khách trong báo cáo/ZIP.

## 7 XMP (Phase 10 generator `tools/cube_to_xmp.py`)
Camera Portrait: v6A, v6B, v6B_75 (`RGBTableAmount=0.75`), v6C. Camera Standard: v6A, v6B, v6C. Nhóm `Hoang CLEAR v6 Lab`, `CameraModelRestriction=Sony ILCE-7C`, 7 UUID duy nhất, XML hợp lệ, 0 slider ẩn (không có Temperature/Tint/ToneCurve/Calibration/SplitToning/Blacks...), round-trip `crs:Table_*` vs cube 33³→32³ tetrahedral max err 7.63e-06 (≤1/65535). Chi tiết `logs/xmp_verify.json`. Lưu ý: nếu ACR không tự nhận `RGBTableAmount=0.75` làm mặc định, đặt Amount slider 75 tay cho bản _75.

## Cặp thật 2026-12-24
- Khớp tên **30/30** ARW (`RAW/Lọc`) ↔ OOC JPG (`JPG/DSCxxxxx.JPG`). Hoàn chỉnh có 34 file đánh số lại `0 N (2)...`, **0 file trùng mã DSC** và 0 khớp EXIF DateTimeOriginal với 30 cặp, nên chỉ dùng làm mốc gu tổng hợp (aggregate), không ΔE theo từng khung.
- Verifier GATE-02 trên **30/30 cặp: PASS 30, WARN 0, FAIL 0** (Orientation 8: 25 cặp, 1: 5 cặp; không thấy biến thể MakerNote/SubIFD lạ ngoài dạng Sony đã biết). Log `logs/verifier_pairs.json`.

## Số liệu (As-Shot, 100%; LibRaw half-size sRGB, chưa phải ACR)
| variant | mean L/a/b | p01/p05/p95 | contrast | cool p95 C | magenta % | neutral a/b | mid a/b | ΔE00 vs OOC (mean/median) |
|---|---|---|---|---|---|---|---|---|
| OOC JPG | 51.71/3.44/-4.01 | 5.3/12.6/99.0 | 86.4 | 45.75 | 4.19 | 3.54/-2.40 | 6.08/-5.32 | — |
| RAW input | 30.30/2.45/-3.88 | 0.9/2.1/97.4 | 95.3 | 34.50 | 2.19 | 3.54/-3.08 | 5.71/-11.68 | — |
| v5 | 31.22/2.58/-5.55 | 0.9/2.2/96.9 | 94.7 | 48.00 | 3.19 | 3.39/-2.73 | 5.97/-16.68 | 19.09/19.83 |
| v6A | 31.23/2.38/-4.57 | 0.9/2.2/96.9 | 94.7 | 39.25 | 3.04 | 3.39/-2.83 | 5.43/-13.42 | 19.02/19.65 |
| v6B | 31.23/2.21/-4.06 | 0.9/2.2/96.9 | 94.7 | 35.75 | 2.70 | 3.36/-3.05 | 4.95/-11.78 | 19.01/19.60 |
| v6C | 31.23/2.12/-4.09 | 0.9/2.2/96.9 | 94.7 | 35.75 | 2.35 | 3.40/-2.98 | 4.77/-11.87 | 19.02/19.61 |
| Hoàn chỉnh (34, aggregate) | 44.79/-0.01/-2.52 | 1.6/4.1/88.0 | 83.9 | 51.50 | 3.51 | 1.71/-3.03 | 3.49/-3.92 | ΔE mean-Lab vs OOC 8.38 |

75% cùng xu hướng, mức khử nhỏ hơn (cool p95: v5 44.75, v6A 38.00, v6B/C 35.25). Daylight 100%: cool p95 v5 44.00 → v6B/C 41.25, magenta 1.08% → 0.51/0.40%.

Cảnh báo diễn giải: ΔE00 vs OOC ~19 bị chi phối bởi chênh tông LibRaw `no_auto_bright` (mean L ~31) vs JPEG máy (51.7), không phải thuần màu; chỉ so tương đối giữa các LUT trên cùng nền RAW. Trên nền đó v6B/v6C bớt xanh gắt rõ nhất (cool p95 48.0→35.75), mid b* về gần input (-16.68→-11.78 vs input -11.68), magenta thấp nhất ở v6C (2.35%), contrast giữ nguyên 94.7. Gu Hoàn chỉnh sáng hơn hẳn (mean L 44.79, p95 88.0) — phần sáng/tông do hậu kỳ tay, LUT không tự đạt; ΔE mean-Lab vs Hoàn chỉnh nhỏ nhất v6C 12.05, v6B 12.08, v6A 12.18, v5 12.37 (aggregate, không theo khung).

Khuyến nghị mắt kiểm 29/12: **v6B CamPortrait (100% và bản 75)** chính cho sáng thường/râm, v6C cho ngược sáng/da nhạy tím, v6A giữ chất hoàng hôn/đồi thông; thử thêm nhóm CamStandard để xem bỏ thiên hồng nền Portrait.

## Grid tool
`tools/compare_v5_vs_v6_grid.py --wb as_shot|daylight --amount 0.75|1.0 [--ooc JPG]`, chỉ-đọc nguồn, ghép 2×2 v5|v6A/v6B|v6C (+OOC). Unit test tổng hợp 2/2 PASS, nguồn không đổi hash.
