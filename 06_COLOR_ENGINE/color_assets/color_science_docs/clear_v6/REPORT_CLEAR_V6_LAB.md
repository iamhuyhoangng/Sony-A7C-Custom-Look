# HOÀNG CLEAR v6 Lab — báo cáo R&D khử ám / chống chói xanh

Trạng thái: ứng viên sandbox, chưa chốt thay v5. Khóa giữ nguyên: 0/18 body-verified ILCE-7C FW 2.03, REAL CAMERA NO-GO, isp_sync_gate=0, S8 COLOR DESIGN FREEZE.

## Bất biến / bảo mật
- S8 ZIP SHA-256 `7140ec973cb2ec0c80235426e2ba5a3102c6ae45b477e832e74f0efb82fbb13d` trước=sau.
- v5 `HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube` SHA-256 `8b10a2c30d9b85e73bfe94fb0f3479ff9232c7a089ccd67697ed9cc41bf47289` trước=sau.
- Drive thư mục `Lọc`: 30 ARW, MD5/size/ID trước=sau 30/30. Chỉ tải tạm `/tmp/a7c_v6_lab/` theo 2 lô (tmpfs 512 MB không chứa nổi 750 MB), chấm xong xóa sạch thư mục tạm. Không ảnh khách trong báo cáo/ZIP.

## Giải phẫu v5 ngoài trục xám
Trục xám v5 sạch (max |a*|≈0,00002, |b*|≈0,00001), lỗi nằm off-axis:
- Magenta/purple (h 320–360°, C>35): ΔC trung bình +12,48, p90 +20,05; xem `tables/v5_node_anatomy.csv`; Δa* +9,78, Δb* −9,51 → hồng tím ám mạnh nhất.
- Blue/violet (270–320°, C>35): ΔC +7,41, p90 +19,02, Δb* −6,54 → xanh điện.
- Green (110–170°, C>35): ΔC +7,25, p90 +16,48, Δa* −10,0 → lá xanh gắt.
- Red/skin (0–70°, C>35): ΔC +7,38, Δa* +7,31; da mẫu Δh −12,9° (Dark Skin), −10,0° (Light Skin), −12,6° (da châu Á mid râm lạnh) → da bị kéo về hồng/magenta.
- Patch tiêu biểu v5: Blue Sky ΔC +40,9% Δb* −8,63; Foliage ΔC +39,5%; Green ΔC +27,0% ΔL* +8,34; Magenta ΔC +44,5% Δa* +19,48; Purple ΔC +41,0%.
- Midtone chroma thấp–vừa L40–60: Δb* trung bình −1,93, cực trị −19,43 ở nút bão hòa (không phải toàn khung).

## Ứng viên
- v6A SoftDecast: giảm chroma cool ~15% vùng mid-high, khử hồng nhẹ.
- v6B TrueNeutralClear: nén chroma cool ~27% + nén phần chroma vượt input, giữ 27% lực kéo −b* midtone (mức −3,7 → khoảng −1,0), khử hồng da/shadow rõ.
- v6C SkinClean Backlight: như v6B, tăng kiểm soát magenta/purple shadow và da.
Cả ba giữ L* của v5 (độ trong/tương phản tông không đổi), trục xám = v5, đen 0→0, trắng 1, 0 NaN/Inf, own-channel monotonicity 0 vi phạm, max neighbor delta 0,057–0,058 (v5: 0,071).

## Tổng hợp synthetic
| LUT | Checker18 ΔE00 | ΔC% | |Δh| | Da châu Á ΔE00 | |Δh| da | Cool sweep ΔC% |
|---|---:|---:|---:|---:|---:|---:|
| v5 | 6,82 | +26,9 | 5,61° | 5,18 | 9,78° | +21,7 |
| v6A | 5,69 | +12,6 | 4,78° | 4,09 | 5,96° | +9,0 |
| v6B | 5,29 | +3,6 | 4,36° | 3,52 | 2,94° | +0,4 |
| v6C | 5,28 | +2,6 | 4,38° | 3,41 | 2,06° | +0,4 |

Hoàng hôn/đồi thông giả lập (có trọng số): ΔE00 so v5 — v6A 1,01, v6B 1,77, v6C 1,80; chroma ấm giữ 102–104%, chroma thông nắng giữ v6A 85,5%, v6B/C ~77%. Tức v6B/C đổi chất thông rõ hơn, cần mắt chủ dự án chốt.

## 30 ARW thực chiến (rawpy half-size, sample stride 6, 5.060.160 pixel/WB)
As-Shot 100%: cool (h105–320,C>18) p95 chroma v5 48,0 → v6A 39,25 → v6B 35,75 → v6C 35,75; mid b* v5 −16,68 → v6B −11,78 (input −11,68); mid a* 5,97 → 4,95 (v6B) / 4,77 (v6C); magenta frac 3,19% → 2,70% / 2,35%.
Daylight 100%: cool p95 v5 44,0 → v6A 41,5 → v6B/C 41,25; cool frac 8,45% → 5,28%/5,34%; mid a* 3,69 → 2,86/2,69.
Tông không đổi: p01/p05/p95 và contrast p95−p05 bằng v5 ở mọi biến thể (As-Shot 100%: 0,9/2,2/96,9, contrast 94,7). Chi tiết `tables/arw30_scores.csv`. Giới hạn: LibRaw/rawpy, không phải ACR/Lightroom; Daylight là multiplier mặc định LibRaw, chưa xác nhận đúng 5500/5800K.

## Khuyến nghị 29/12
Mở mắt kiểm **v6B làm ứng viên chính** cho ánh sáng thường/râm/thương mại, kèm v6C cho ngược sáng/bóng râm da nhạy tím, và v6A làm mốc giữ chất hoàng hôn/đồi thông. Chưa thay v5/S8 khi chưa có phán quyết mắt trên LaptopHuyHoang.
