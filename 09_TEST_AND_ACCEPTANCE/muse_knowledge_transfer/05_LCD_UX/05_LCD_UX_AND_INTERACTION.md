# 05 — LCD, UX và tương tác: mockup/simulator so với máy thật

> Nguyên tắc: mọi màn hình dưới đây là **mockup/simulator desktop 640×480** trừ khi ghi khác. Simulator PASS không chứng minh LCD/EVF/chạm/AF trên ILCE-7C FW 2.03; thân máy vẫn 0/18, NO-GO.
> Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_STATUS_POST_BUILD.md`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/FEATURES_16_STILLS_MATRIX.md`.

## 1. Khung hình học đã dùng trong simulator

LCD mô phỏng 3.0-type 4:3, 640×480 px; viewport ảnh 3:2 là 639×426 đặt giữa khung, phần còn lại cho HUD. Chín màn: `01, 01b, 02, 03, 04, 05, 06, 07, 08`. Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/__init__.py`; `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_STATUS_POST_BUILD.md`.

Lưu ý trung thực đã ghi trong kiểm toán: ở một mốc trước, Live View chỉ có mockup tĩnh và viewer ảnh tĩnh PC, chưa có luồng EVF/LCD live từ phần cứng; bản simulator sau đó chạy logic/giao diện trên PC. Cả hai đều không phải bằng chứng thân máy. Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_AUDIT.md`.

## 2. Mockup ASCII các màn chính

### DISP 1 — Live View tối giản (màn 01, simulator)

```text
+--------------------------------------------------------------+
| [3:2 viewport 639x426: anh + khung AF]                       |
|                                                              |
|        [ ] AF        CLEAR/FL: <look dang chon>              |
|                                                              |
| 1/250  F2.8  ISO100  EV-0.3        AWB  [pin] [the]          |
+--------------------------------------------------------------+
  Sim: preview sau Look trong sim. That: metering/EVF/LCD parity UNVERIFIED.
```

### DISP 2 — Pro HUD: histogram + level (màn 01b, simulator)

```text
+--------------------------------------------------------------+
| [viewport]                    HISTOGRAM (sau Look, truoc OSD) |
|                               _/‾‾\___                       |
|  ---- level ngang ----        pitch/roll dong trong sim      |
|  [AF]  STOCK|CLEAR|FL         1/250 F2.8 ISO100 EV-0.3       |
+--------------------------------------------------------------+
  Sim: histogram that tu pixel sim + level dong. That: nguon du lieu
  histogram/level tren body, do tre, anh huong AF: UNVERIFIED.
```

Bằng chứng DISP1/2 + histogram/level: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_STATUS_POST_BUILD.md`.

### Selector look (màn 02, simulator)

```text
+--------------------------------------------------------------+
|  CHON LOOK (noi bo du an, khong phai Sony Creative Look)     |
|  [ STOCK ]   [ CLEAR ]   [ FL ]        <- Fn / Wheel / Touch |
|  Preview nho + ten look + muc % dang ap                      |
|  Doi look: ap tu frame ke tiep; frame dang xu ly giu look cu |
+--------------------------------------------------------------+
  Sim: 0 cong don khi doi qua lai. That: menu/ISP parity UNVERIFIED.
```

Hành vi “đổi look giữa xử lý thì frame kế tiếp mới áp, playback ghi đúng look từng tấm” là **đặc tả mong muốn + tiêu chí nghiệm thu**, chưa phải bằng chứng thân máy. Bằng chứng: `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md`.

### Playback + AF frame (màn 06, simulator/mockup)

```text
+--------------------------------------------------------------+
| [JPEG doc tu dia]        [khung AF da luu: x,y,w,h]          |
|                                                              |
|  <  DSC####   12/120   >     [Zoom 100%] [Protect] [Trash]   |
|  Fit <-> Zoom 1:1 dung diem AF; vuot khong kich hoat xoa    |
+--------------------------------------------------------------+
  Sim: doc pixel JPEG tren dia, zoom cat 1:1, ve lai AF fit/zoom.
  That: nguon goc AF tu body, mau LCD/EVF, gesture that: UNVERIFIED.
```

ID15 Playback AF frame được readiness xếp **MOCKUP** (biến đổi tọa độ), dù simulator lưu/vẽ lại tọa độ theo ảnh chụp; khung vẽ chứng minh toán biến đổi, không chứng minh AF provenance. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`; `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_STATUS_POST_BUILD.md`.

### Menu chạm / Fn / cài đặt (màn 04/08, mô phỏng cơ bản)

```text
+--------------------------------------------------------------+
| MENU  [Look] [Touch Fn: ON/OFF] [Touch Playback] [Protect]   |
|       [LCD Calibration*] [Trang thai: ILCE-7C FW2.03 NO-GO]  |
| * monitor-only trong sim, khong phai hieu chuan LCD may      |
+--------------------------------------------------------------+
  Sim: hit-map + policy fail-closed. That: cham phan cung UNVERIFIED.
```

## 3. Tương tác: phím cứng, chạm, AF — điều đã biết trong sim

- Simulator ánh xạ phím logic MENU/DISP/Fn/C1, nửa cò/chụp, Play, Protect, Trash, Back, Wheel, mũi tên; chạm/chuột chọn mục menu/thẻ Look, nút Zoom/Protect/Trash/AF trong playback. Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/a7c_lcd_simulator.py`.
- Policy chạm fail-closed trong sim: Touch Fn tắt thì không mở selector; chạm ngoài vùng không đổi AF/setting; hit-map và adverse test đạt trong sim. Đây là bằng chứng policy hẹp, không phải Eye-AF/tracking hit-rate hay palm rejection thật. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`.
- Xóa luôn Protect + 2 bước trong sim; gesture không được bỏ qua Protect là tiêu chí nghiệm thu thân máy tương lai. Bằng chứng: `HOANG_A7C_DEC29_READINESS/06_SONY_18_FEATURES_READINESS.csv`.
- Arbitration mong muốn: AF priority không bị Fn cướp; mistouch lock chặn đổi setting ngoài vùng; mọi modal thoát được. Trạng thái: đặc tả + fixture sim, xung đột chạm/AF phần cứng `UNVERIFIED`. Bằng chứng: `your_files/a7c-18-chuc-nang-kien-truc-milestone.md`; `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md`.
- MenuTouchFull trên ILCE-7C trong nguồn cộng đồng là **emulator only**; không nâng thành chạm thân máy. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/OSS_MATRIX.md`.

## 4. LCD calibration và màu playback — giới hạn cứng

- ID14 là MOCKUP monitor-only: hiệu chuẩn màn desktop trong sim không đổi hash JPEG trong cùng lần chạy; chưa colorimeter, chưa parity panel/EVF/JPEG, và đường ScreenCal cộng đồng có lưu ý giấy phép phi thương mại + chỉ một báo cáo chủ máy chuyển tiếp, không đo màu file xuất. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/features_16_stills_matrix.csv`; `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/oss/oss_matrix.csv`.
- Playback sim đọc JPEG trên đĩa và hash không đổi chỉ chứng minh playback không sửa file trong sim; chưa đo ΔE Live–Playback–EVF–JPEG, gamut/độ sáng LCD ngoài nắng khác desktop. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/features/FEATURES_16_STILLS_MATRIX.md`.
- LCD máy chưa hiệu chuẩn chỉ để phát hiện ám, không để kết luận màu/AWB. Bằng chứng: `HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/awb/AWB_DECISION_MATRIX_ILCE7C.md`.

## 5. Bài học UX

1. Tên hiển thị phải tránh va chạm Sony Creative Look; ghi “selector nội bộ dự án (simulator)” ở mọi tài liệu hướng người dùng. Bằng chứng: `HOANG_A7C_DEC29_READINESS/07_GAPS_AND_BLOCKERS.md`.
2. Trạng thái an toàn phải hiện ngay trên màn cài đặt (model/FW/NO-GO) thay vì chôn trong tài liệu; simulator đã làm vậy ở màn 08. Bằng chứng: `a7c-master/lcd_touch/sim_repo/04_LCD_SIMULATOR/18_FEATURES_AUDIT.md`.
3. P0 an toàn/chụp tĩnh trước P1 chạm/LCD; không đánh đổi Protect/RAW/recovery lấy touch/custom/movie. Bằng chứng: `your_files/phase22e-18-chuc-nang-roadmap-lcd.md`.
4. Mọi tuyên bố UX phải kèm nhãn sim-vs-real; “chạm như điện thoại”, “AF frame đúng”, “LCD đúng màu” đều `UNVERIFIED` trên thân cho tới protocol phần cứng sau GATE-02.
