# 09 — Khoảng trống sẵn sàng phần cứng

> Trạng thái: máy thật **NO-GO**, 0/18 thân máy ILCE-7C FW 2.03, GATE-02 NO-GO chờ chủ dự án ký duyệt + chạy thật trên PC. Tài liệu này liệt kê khoảng trống, không hướng dẫn can thiệp firmware/bootloader/USB deployer.
> Bằng chứng: `HOANG_A7C_ADOBE_CONTINUE_DEC29/01_BAO_CAO_TONG_HOP_ASTRA_DEC29_VI.md`; `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md`; `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`.

## 1. Cổng chặn trước mọi bước thân máy

| Cổng | Trạng thái | Thiếu gì |
|---|---|---|
| GATE-02 | Chuẩn bị offline đạt, cổng NO-GO | Chữ ký duyệt của chủ dự án (không ký thay) + chạy thật trên PC |
| Ứng viên RC | QA độc lập nhiều vòng; ứng viên mới chưa nghiệm thu trọn trong các báo cáo đã rà | Bàn giao ứng viên + nghiệm thu độc lập trên đúng bản đó; self-test không phải PASS ứng viên |
| Danh tính bản nạp | Từng có rủi ro bản cũ/bản khác nhau giữa các gói | Marker/phiên bản kiểm chứng được trước khi tuyên dùng được |
| Thân máy kiểm chứng riêng | `UNVERIFIED` — chưa quyết có thân không phải máy chính hay không | Quyết định của chủ dự án; máy chính/chụp dịch vụ không phải nơi thử |

Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`; `your_files/a7c-18-chuc-nang-kien-truc-milestone.md`.

## 2. Khoảng trống theo hệ con

### Capture / JPEG / hàng đợi
- Chưa đo burst/buffer/card-busy/power/nhiệt trên thân; thời gian/RAM pipeline synthetic trên máy ảo không suy ra BIONZ/thẻ. Hàng đợi: độ sâu, cancel latency, throughput xuất chưa đo thành số. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`.
- Đổi look giữa burst, single-flight, stale generation, cancel/timeout không để file dở thành visible: mới là tiêu chí đặc tả/fixture. Bằng chứng: `your_files/a7c-18-chuc-nang-kien-truc-milestone.md`.
- FAT/exFAT: ghi nhận UNSUPPORTED cho G1 trong khóa dự án; hành vi thẻ thật từng định dạng `UNVERIFIED`. Bằng chứng: `memory/topics/sony-a7c-hoang-creative-look.md`.

### RAW / EXIF / MakerNote
- Chưa diff Stock-vs-Mod trên cặp thân máy: Bayer, black/white level, As-Shot WB/WB Shift, MakerNote, embedded JPEG. Guard offline không thay diff này. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/FEATURES_16_STILLS_MATRIX.md`.
- EXIF mới partial/sim + verifier sandbox một cặp; multi-SubIFD chỉ synthetic; thành phần lõi vắng trong S8 (ID03/ID07 liên quan). Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.

### Live View / LCD / EVF / playback
- Chưa parity ΔE Live–Playback–EVF–JPEG; chưa metering thật; LCD ngoài nắng/gamut/độ sáng khác desktop; calibration là mockup monitor-only, chưa colorimeter. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`.
- Nguồn dữ liệu histogram/level trên thân, độ trễ HUD, ảnh hưởng tới AF: `UNVERIFIED`.

### AF / chạm / phím
- Chưa Eye-AF/tracking/touch-AF hit-rate/latency so stock; chưa palm rejection, độ trễ chạm, thoát modal trên thân; xung đột hook cộng đồng là thật nhưng hỏng AF chưa chứng minh và chưa loại trừ. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- AF frame playback: nguồn gốc bản ghi AF trên thân `UNVERIFIED`; mới có biến đổi tọa độ sim/mockup.

### Protect / database / thẻ
- Protect fail-safe offline mạnh, nhưng database Protect/delete trên thân, format, lỗi thẻ, sửa database ảnh: chưa chứng minh. Tiền nhiệm cộng đồng từng ghi yêu cầu sửa image database + mất ảnh vừa chụp ở bản beta cũ FW 2.00. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.
- Journal/commit/index/visible và orphan handling mới ở mức đặc tả + fixture offline. Bằng chứng: `your_files/a7c-18-chuc-nang-kien-truc-milestone.md`.

### Ổn định / nhiệt / pin / soak
- Soak synthetic + fault injection không mất frame offline; chưa soak nhiều buổi/hàng nghìn shot, chu kỳ pin, nhiệt, burst dài trên thân. Scaling theo số ảnh chưa tối ưu trong S8. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.
- Tuổi đời công khai các giải pháp cộng đồng tính bằng ngày/tuần — không đủ kết luận ổn định dài hạn. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.

### Recovery / rollback / brick
- Rollback staging hash-sạch offline không phải recovery thân máy. Chưa drill thân máy, bootloop, gián đoạn nguồn/USB. Không tìm thấy công cụ chính hãng cứu brick/hạ cấp cho ILCE-7C; trạng thái không liên lạc được thì trung tâm dịch vụ, không hứa khôi phục 100%. Bằng chứng: `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`.
- Cộng đồng: rollback không tự động, gói rollback cũ không khôi phục được bản mới hơn, uninstall xóa cả file không rõ, không emergency brick-recovery flasher ở dự án bị HOLD. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- Phân biệt hai “GATE-02”/hai “GATE-01” trong các gói khác nhau để tránh đóng nhầm cổng. Bằng chứng: `HOANG_A7C_DEC29_READINESS/08_RECOVERY_FEASIBILITY_REVIEW.md`.

### Custom Look import (ID03)
- BLOCKED: cơ chế staging + adapter sandbox đạt, nhưng lõi vắng trong S8, chưa merge/cấp, giấy phép/version/hash từng cube chưa có. Cube hỏng/NaN/binary phải bị từ chối typed, không ghi đè bản hiện tại, rollback một thao tác — mới là tiêu chí. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.

### Movie (ID09/10)
- DEFERRED toàn bộ: scope, readiness, thân máy đều chưa có; chỉ mở sau stills PASS thân máy + chủ mở scope. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.

## 3. Rủi ro dữ liệu nếu khoảng trống bị bỏ qua

RAW hỏng/mất là không cứu được; JPEG sai màu khó cứu hơn RAW; Protect fail là mất ảnh khách; recovery fail là brick/mất dữ liệu; preview đẹp hơn JPEG gây chụp sai EV; touch đổi AF/setting ngoài ý muốn giữa buổi chụp. Mức rủi ro từng ID ghi trong ma trận readiness. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.

## 4. Thứ tự đóng khoảng trống hợp lệ

G1 an toàn dữ liệu → G2 capture core → G4 LCD/touch; movie sau stills; nhánh màu theo chấm mù chủ dự án. Mọi bước thân máy sau GATE-02 và quyết định riêng; trong lúc chờ chỉ làm offline/sandbox/bản sao được phép. Bằng chứng: `your_files/phase22e-18-chuc-nang-roadmap-lcd.md`.
