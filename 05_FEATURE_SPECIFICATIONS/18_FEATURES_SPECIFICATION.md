# Đặc Tả Toàn Diện 18 Tính Năng Sản Phẩm (`18_FEATURES_SPECIFICATION.md`)

> **KHÓA QUẢN TRỊ BẮT BUỘC (GOVERNANCE LOCKS — BẤT BIẾN)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO`

Tài liệu này là nguồn chuẩn duy nhất (Single Source of Truth) đặc tả toàn bộ **18 tính năng (`ID01..ID18`)** của dự án **Sony A7C Custom Look** với đầy đủ **14 trường bắt buộc** cho từng tính năng (bản bảng tính đồng bộ máy đọc tại `05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.csv`).

## Tóm Tắt Phân Loại Trạng Thái (`checkpoint-dec29-rc2.1-hotfix`)
- **Ưu tiên 16 tính năng ảnh tĩnh (Stills-First):** `ID01..ID08`, `ID11..ID18`.
- **Hoãn có chủ đích (`DEFERRED`):** `ID09` (Movie PP Off) và `ID10` (Movie PP8 — S-Log3 video), chỉ mở sau khi nhóm ảnh tĩnh đạt nghiệm thu phần cứng.
- **Trạng thái PC Offline (18 ID):** `PASS_OFFLINE`: **7** (`ID01, ID03, ID04, ID07, ID08, ID14, ID15`) · `PARTIAL`: **7** (`ID05, ID06, ID11, ID12, ID13, ID16, ID17`) · `UNVERIFIED_IN_STANDALONE_ZIP`: **1** (`ID02` — 13 file frozen tách ngoài theo Option B) · `DEFERRED`: **2** (`ID09, ID10`) · `BLOCKED`: **1** (`ID18` — chờ `OWNER_SIGN_OFF` + cứu hộ phần cứng).
- **Trạng thái Thân Máy Thật (Real Camera Body):** **`UNVERIFIED` cho 18/18 ID (`BODY VERIFIED = 0/18`)**.

---

## ID01 — Creative Look Selector
1. **Photographer need:** Chuyển nhanh giữa ảnh gốc (`STOCK`), `HOANG CLEAR` và `HOANG FL` ngay khi tác nghiệp ngoại cảnh mà không phải mò sâu trong menu Sony.
2. **Desired product behavior:** Chọn Look trong 1–2 thao tác (Fn/Wheel/Touch), không cộng dồn màu (non-stacking), giữ trạng thái sạch và hỗ trợ quay lại Look trước (`rollback_look`) có thông báo rõ khi lịch sử rỗng.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`; `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`.
4. **What already works:** Chuyển đổi 3 Look chính (`STOCK`, `CLEAR 75%`, `FL 100%`) + Custom LUT trên PC, chuyển lặp idempotent, `STOCK` trả về khớp bit (`MAE=0.0`), chống cộng dồn sau 10.500 lần chuyển, xuất/khôi phục trạng thái SHA-256 (`state_recovery`).
5. **What is simulated only:** Giao diện Screen `02` Quick Look Selector `640×480` trên Windows Tkinter (`ACTIVE`/`SELECT` highlight) và điều hướng phím/chuột mô phỏng.
6. **What has no code yet:** Tích hợp menu/hook Creative Look trên firmware Sony `ILCE-7C` thật (`FIRMWARE ENGINEERING: FROZEN`).
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc1_ux_touch_recovery.py`, `test_rc2_safety_state_ux.py`; `07_LCD_INTERFACE/screenshots/02_quick_look_selector.png`; `07_LCD_INTERFACE/media/rc2_live_lcd_walkthrough.mp4`.
8. **Limitations:** Chỉ kiểm chứng trên PC offline; chưa kiểm chứng trên menu/phím vật lý Sony A7C thật.
9. **Dependencies:** `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`; 13 file frozen ngoài gói (`--frozen-dir`) để chạy đầy đủ 2 Look thương mại.
10. **Remaining work:** Thử nghiệm tích hợp chọn Look trên phần cứng test Sony A7C riêng biệt khi đủ 7 điều kiện `C1–C7`.
11. **Final acceptance criteria:** Chuyển Look mượt trên thân máy test Sony A7C thật, `0` lỗi treo/cộng dồn, có `OWNER_SIGN_OFF`.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID02 — Film Simulation
1. **Photographer need:** Tạo ra chất màu `HOANG CLEAR` (trong trẻo, giữ makeup) và `HOANG FL` (filmic storytelling) đồng nhất, chính xác và có bản sắc riêng.
2. **Desired product behavior:** Áp 3D LUT nội suy tứ diện chính xác (`CLEAR 75%` không double attenuation; `FL 100%` JPEG-only), không bệt đen, không cháy highlight quá mức.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`; `03_SOURCE_CODE/app/core.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/tetra_fast.py`.
4. **What already works:** Động cơ nội suy tứ diện thuần Python/NumPy, kiểm tra SHA-256 `13/13` khi có `--frozen-dir`, chạy smoke test bằng fixture tổng hợp `03_SOURCE_CODE/fixtures/generate_synthetic_fixtures.py`.
5. **What is simulated only:** Mô phỏng màu trên ảnh tĩnh PC và bảng mô phỏng giới hạn BIONZ X `a7c_203` có điều kiện (`isp_sync_gate = 0`).
6. **What has no code yet:** Nạp bảng màu `coef8` / `lut3d_hw` thực tế vào phần cứng ISP BIONZ X trên thân máy A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`; `rc2_preflight.py --frozen-dir`; `09_TEST_AND_ACCEPTANCE/rc2_benchmark_matrix.csv` (`24/24` tổ hợp `MAE=0.0`); `07_LCD_INTERFACE/screenshots/01_disp1_live.png`.
8. **Limitations:** 13 tệp màu đóng băng nằm ngoài gói công khai theo Option B (`OWNER_PRIVATE`); độ chính xác màu trên ISP thật chưa kiểm chứng.
9. **Dependencies:** Cấp riêng 13 tệp frozen từ chủ dự án; khóa `COLOR DESIGN FREEZE: ACTIVE`; cổng `isp_sync_gate`.
10. **Remaining work:** Hiệu chuẩn phần cứng BIONZ X và đo `ΔE00` trên bảng màu thật chụp từ thân máy test A7C.
11. **Final acceptance criteria:** `13/13` SHA-256 khớp + ảnh OOC JPEG chụp thật trên A7C đạt ngưỡng `ΔE00` và chủ dự án duyệt mắt.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `UNVERIFIED_IN_STANDALONE_ZIP` *(PASS trong worktree đủ 13 file frozen)*
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID03 — Custom Look (`.cube` Import)
1. **Photographer need:** Tự nạp thêm tệp `.cube` 3D LUT mới để thử nghiệm hoặc mở rộng gu màu mà không làm hỏng Look đang chạy.
2. **Desired product behavior:** Chấp nhận `.cube` hợp lệ (`17³`, `32³`, `33³`, `65³`, miền `[0, 1]`), từ chối chặt tệp lỗi/NaN/Inf/kích thước quá lớn/TOCTOU và giữ nguyên Look đang hoạt động khi nạp lỗi.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/lut_importer.py`; `03_SOURCE_CODE/app/core.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/shot_store.py`.
4. **What already works:** Kiểm định đầy đủ 4 kích thước lưới, đọc một bản snapshot byte bất biến chống TOCTOU, kiểm giới hạn dung lượng, bảo toàn Look cũ khi file lỗi, tích hợp rollback phiên bản `.cube`.
5. **What is simulated only:** Hộp thoại nạp `.cube` và thanh tham số trên Screen `03` của PC Simulator.
6. **What has no code yet:** Cơ chế hot-import `.cube` từ thẻ SD vào bộ nhớ/menu máy ảnh Sony A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc1_ux_touch_recovery.py` (`test_iii2_single_immutable_snapshot_toctou_and_size_guards`), `test_adapter_and_rollback.py`; `07_LCD_INTERFACE/screenshots/03_params_custom_lut.png`.
8. **Limitations:** Chỉ chạy trên PC Python; chưa có trình nạp lưu trữ trên thân máy thật.
9. **Dependencies:** `03_SOURCE_CODE/app/core.py` (read-only); `03_SOURCE_CODE/s8_integration/portable_lock.py`.
10. **Remaining work:** Thiết kế lớp đọc/kiểm chứng `.cube` an toàn từ thẻ SD trên thân máy test (không ghi Flash/NVRAM).
11. **Final acceptance criteria:** Nạp thành công `.cube` hợp lệ, từ chối an toàn file hỏng trên thân máy thật mà không treo máy hay lỗi thẻ.
12. **Priority:** P1 (Quan trọng ảnh tĩnh).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID04 — Photo Live View
1. **Photographer need:** Ngắm chụp trên LCD/EVF thấy ngay tông màu kỳ vọng kèm thông số phơi sáng, histogram và thước cân bằng điện tử.
2. **Desired product behavior:** Hiển thị Live View mượt tỷ lệ `3:2` trong khung LCD `4:3` (`640×480`), chuyển đổi `DISP1` (sạch) và `DISP2` (histogram RGB/Luma + thước cân bằng) không giật lag khi đang xử lý chụp.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/a7c_lcd_simulator.py`.
4. **What already works:** Render `640×480` với `DISP1`/`DISP2`, histogram 96-bin (`9.01 ms` median), OSD compositing (`20.77 ms` median), tách pool UI riêng (`ui_idle 20.35 ms`, `ui_busy 25.93 ms`), gắn nhãn `SIM` tường minh cho thông số mô phỏng (`SIM 84%`, `SIM SD:`, `SIM AWB`).
5. **What is simulated only:** Toàn bộ luồng hiển thị là ảnh mẫu nạp trên PC, không phải luồng cảm biến sống (live sensor feed) hay EVF/LCD vật lý.
6. **What has no code yet:** Hook luồng Live View ISP BIONZ X và lớp vẽ OSD phần cứng trên Sony A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc1_ux_touch_recovery.py`, `test_rc2_safety_state_ux.py`; `07_LCD_INTERFACE/screenshots/01_disp1_live.png`, `01b_disp2_hist_level.png`.
8. **Limitations:** Chỉ mô phỏng trên màn hình máy tính; chưa đo độ trễ Live View hay độ sáng ngoài nắng trên LCD vật lý A7C.
9. **Dependencies:** `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `Pillow`.
10. **Remaining work:** Tích hợp luồng Live View phần cứng và đối chiếu màu Live View ↔ OOC JPEG trên thân máy test.
11. **Final acceptance criteria:** Live View thật trên LCD/EVF phản ánh đúng Look, không xé hình, không rớt khung hình khi chụp liên thanh.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID05 — Full-Res JPEG (24MP)
1. **Photographer need:** Chụp và lưu ảnh JPEG đủ độ phân giải 24MP (`6000×4000`) sắc nét, màu khớp Live View, sẵn sàng giao khách.
2. **Desired product behavior:** Xuất JPEG 24MP chất lượng cao (`Q95 4:4:4`, nhúng ICC sRGB) nguyên tử (atomic temp + fsync + replace), không rò rỉ bộ nhớ, giữ nguyên độ chính xác pixel ở mọi cấu hình đa luồng.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/capture_candidate.py`.
4. **What already works:** Pipeline song song `4 workers × 32 rows` cho ảnh 24MP (`MAE=0.0`, `max_abs_diff=0` so với `1 worker` trên `24/24` tổ hợp), E2E từ đĩa tới JPEG `7084.3 ms` median, Peak Working Set Windows giảm từ `634.96 MB` xuống `504.75 MB`.
5. **What is simulated only:** Giả lập bấm nút chụp (`full_press_capture`) xử lý trên CPU Windows bằng ảnh mẫu từ đĩa.
6. **What has no code yet:** Đồng bộ hóa cửa sổ ISP chụp tĩnh trên phần cứng BIONZ X (`isp_sync_gate = 0`, thiếu tín hiệu ACK/strobe).
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc2_safety_state_ux.py`; `09_TEST_AND_ACCEPTANCE/rc2_benchmark_14stages.csv`, `rc2_ram_worker_comparison.csv`.
8. **Limitations:** Thời gian `7.08 s` và `Peak WSet ~504 MB` là thông số CPU/RAM Windows — hoàn toàn KHÔNG tương đương tốc độ hay ngân sách RAM của BIONZ X RTOS.
9. **Dependencies:** `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`; điều kiện `C3` (Still-Capture ISP Sync) cho nhánh phần cứng.
10. **Remaining work:** Đo tốc độ ghi 24MP, kiểm tra chất lượng nén JPEG và nhiệt độ/RAM thực tế trên thân máy test A7C.
11. **Final acceptance criteria:** Chụp 24MP OOC JPEG ổn định trên A7C thật, đạt chuẩn chất lượng hình ảnh và không làm nghẽn bộ đệm thẻ SD.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID06 — RAW Preservation
1. **Photographer need:** Đảm bảo file `.ARW` (RAW) luôn sạch 100%, không bị ghi đè hay biến đổi dữ liệu cảm biến khi dùng Look.
2. **Desired product behavior:** Chế độ `RAW + JPEG` chỉ áp Look lên nhánh hiển thị và JPEG; mọi thao tác phần mềm tuyệt đối không sửa đổi byte của tệp `.ARW` gốc.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/tools/hoang_dual_look_engine.py` (`FORBIDDEN_RAW_EXTENSIONS`); `03_SOURCE_CODE/s8_integration/intake_sandbox/verify_real_arw_jpg_pair.py`.
4. **What already works:** Chặn tuyệt đối ghi đè lên các đuôi RAW trên PC, đọc chỉ-đọc bản xem trước nhúng, script đối chiếu SHA-256 trước/sau bảo toàn `.ARW`.
5. **What is simulated only:** Tải mẫu đọc-chỉ trên PC Simulator; không có mạch đọc cảm biến Bayer thật.
6. **What has no code yet:** Giải mã/demosaic RAW nội bộ (nằm ngoài phạm vi) và kiểm chứng ghi cặp `ARW+JPEG` thật trên thẻ SD từ thân máy A7C có kích hoạt Look.
7. **Test evidence:** `test_rc1_ux_touch_recovery.py`, `test_dec29_product_core.py`; `03_SOURCE_CODE/s8_integration/intake_sandbox/test_verify_sandbox.py`.
8. **Limitations:** Bảo toàn file `.ARW` đọc-chỉ trên PC ≠ chứng minh firmware/ISP không làm lệch Bayer/black-white level khi chụp thật.
9. **Dependencies:** Cặp ảnh thật `RAW+JPEG` chụp đối chứng OFF vs ON trên thân máy test A7C.
10. **Remaining work:** Chụp và kiểm định đối chứng cặp `.ARW` gốc trên thẻ SD thật của Sony A7C.
11. **Final acceptance criteria:** Dữ liệu cảm biến Bayer và metadata RAW trong `.ARW` nguyên vẹn 100%, mở hậu kỳ bình thường trên Lightroom/ACR.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID07 — EXIF and Metadata
1. **Photographer need:** Giữ nguyên thông số chụp (tiêu cự, khẩu độ, tốc độ, ISO, hướng xoay ảnh, ICC sRGB) và ghi nhận lịch sử Look đã áp dụng.
2. **Desired product behavior:** Chuẩn hóa `Orientation=1` sau khi xoay pixel đúng chiều, nhúng hồ sơ màu `sRGB IEC61966-2-1`, giữ nguyên thông tin EXIF cơ bản và xuất tệp JSON nguồn gốc (provenance) đi kèm.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/app/core.py`; `03_SOURCE_CODE/tools/hoang_dual_look_engine.py`.
4. **What already works:** Xử lý EXIF orientation, reset `Orientation=1`, nhúng ICC sRGB chuẩn, ghi metadata JSON nguyên tử đi kèm mỗi ảnh xuất.
5. **What is simulated only:** Siêu dữ liệu phơi sáng và tọa độ AF trong Simulator là dữ liệu giả lập phục vụ hiển thị.
6. **What has no code yet:** Bảo toàn và kiểm chứng các thẻ nhị phân `Sony MakerNote` (`WB_RGGBLevels`, `ColorTemperature`, AF tags) trực tiếp trên JPEG xuất từ BIONZ X.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc2_safety_state_ux.py`; `07_LCD_INTERFACE/screenshots/06_playback_af_frame.png`, `06b_playback_no_af_data.png`.
8. **Limitations:** Chưa đối chứng diff `Sony MakerNote` nhị phân trên JPEG OOC chụp từ thân máy thật.
9. **Dependencies:** `Pillow`; bộ mẫu OOC JPEG thật từ thân máy test A7C.
10. **Remaining work:** So sánh toàn bộ thẻ EXIF/MakerNote giữa JPEG gốc và JPEG có Look trên thân máy thật.
11. **Final acceptance criteria:** 100% thẻ EXIF tiêu chuẩn và Sony MakerNote hợp lệ, không gây lỗi đọc trên Lightroom/Windows/điện thoại.
12. **Priority:** P1 (Quan trọng ảnh tĩnh).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID08 — Playback Color
1. **Photographer need:** Khi bấm nút xem lại ảnh cho khách duyệt trên LCD, màu ảnh phải khớp đúng màu JPEG vừa chụp, tải nhanh không bị trễ.
2. **Desired product behavior:** Đọc ảnh JPEG thật từ lưu trữ (disk-backed), hiển thị đúng màu sRGB với bộ đệm xem trước giới hạn dung lượng (LRU cache) để lật ảnh nhanh.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/playback.py`.
4. **What already works:** Playback đọc thật từ đĩa (`playback_cold 496.4 ms`), bộ đệm LRU giới hạn 4 mục (`playback_cache_hit 0.808 ms`), cách ly cặp `.jpg`/`.json` nếu tệp JPEG hỏng (`C7`).
5. **What is simulated only:** Hiển thị trên màn hình PC thay vì tấm nền LCD/EVF vật lý của Sony A7C.
6. **What has no code yet:** Hiệu chuẩn màu đồng bộ giữa Live View, màn hình LCD Playback và EVF trên phần cứng Sony A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc2_safety_state_ux.py`; `09_TEST_AND_ACCEPTANCE/rc2_benchmark_14stages.csv` (Stage 12–13); `07_LCD_INTERFACE/screenshots/06_playback_af_frame.png`.
8. **Limitations:** Chưa đo colorimeter thực tế độ lệch `ΔE00` giữa màn hình LCD vật lý A7C và tệp JPEG xuất ra.
9. **Dependencies:** `ID05` (Full-res JPEG), `ID14` (LCD calibration).
10. **Remaining work:** Đo sai lệch màu bằng thiết bị đo màu (colorimeter) giữa Live View, LCD Playback và OOC JPEG trên thân máy test.
11. **Final acceptance criteria:** Playback trên thân máy thật khớp màu OOC JPEG trong ngưỡng cho phép, chuyển ảnh mượt không rò RAM.
12. **Priority:** P0 (Cốt lõi ảnh tĩnh).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID09 — Movie PP Off *(DEFERRED)*
1. **Photographer need:** Quay video thường không bật Picture Profile nhưng vẫn áp được Creative Look (nhu cầu thứ cấp sau chụp ảnh tĩnh).
2. **Desired product behavior:** Áp Look ổn định trên luồng video không S-Log mà không rớt khung hình hay quá nhiệt.
3. **Current source components:** `N/A (Deferred — chưa có mã nguồn triển khai trong 03_SOURCE_CODE/)`.
4. **What already works:** Không áp dụng (ngoài phạm vi ảnh tĩnh hiện tại).
5. **What is simulated only:** Không áp dụng.
6. **What has no code yet:** Toàn bộ luồng xử lý video, đồng bộ khung hình video ISP và kiểm thử nhiệt độ quay.
7. **Test evidence:** Không áp dụng (`DEFERRED` theo quyết định quản trị).
8. **Limitations:** Bị hoãn chủ động để tập trung 100% nguồn lực cho 16 tính năng chụp ảnh tĩnh cốt lõi.
9. **Dependencies:** Hoàn tất nghiệm thu toàn bộ nhóm ảnh tĩnh (`ID01..ID08`, `ID11..ID18`) trên thân máy test.
10. **Remaining work:** Mở cột mốc video riêng sau khi nhánh ảnh tĩnh đạt `GO` và có `OWNER_SIGN_OFF`.
11. **Final acceptance criteria:** Quay video liên tục đạt chuẩn nhiệt độ/khung hình trên thân máy test ở cột mốc video riêng.
12. **Priority:** P3 (`DEFERRED`).
13. **PC offline status:** `DEFERRED`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID10 — Movie PP8 *(DEFERRED)*
1. **Photographer need:** Quay video S-Log3 (`PP8`) có hỗ trợ giám sát/áp LUT màu (nhu cầu thứ cấp sau chụp ảnh tĩnh).
2. **Desired product behavior:** Chuyển đổi không gian màu S-Log3 / S-Gamut3.Cine chính xác sang màn hình giám sát hoặc tệp ghi mà không xung đột chế độ ảnh tĩnh.
3. **Current source components:** `N/A (Deferred — chưa có mã nguồn triển khai trong 03_SOURCE_CODE/)`.
4. **What already works:** Không áp dụng (ngoài phạm vi ảnh tĩnh hiện tại).
5. **What is simulated only:** Không áp dụng.
6. **What has no code yet:** Toàn bộ chuyển đổi màu S-Log3 (`PP8`), LUT giám sát video và kiểm thử thực địa.
7. **Test evidence:** Không áp dụng (`DEFERRED` theo quyết định quản trị).
8. **Limitations:** Bị hoãn chủ động theo phạm vi stills-only; bảng màu hiện tại chỉ khóa trên không gian `sRGB` cho ảnh tĩnh.
9. **Dependencies:** Hoàn tất cột mốc ảnh tĩnh và tách thiết kế màu S-Log3 riêng ngoài `COLOR DESIGN FREEZE` ảnh tĩnh.
10. **Remaining work:** Lập thiết kế pipeline S-Log3 riêng sau khi nhánh ảnh tĩnh hoàn tất.
11. **Final acceptance criteria:** Nghiệm thu riêng ở cột mốc video S-Log3 trên thân máy test.
12. **Priority:** P3 (`DEFERRED`).
13. **PC offline status:** `DEFERRED`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID11 — MenuTouchFull
1. **Photographer need:** Chạm trực tiếp trên màn hình cảm ứng Sony A7C để thao tác nhanh trong menu chọn Look và thông số thay vì chỉ xoay bánh xe.
2. **Desired product behavior:** Mọi nút/thẻ trong menu phản hồi cảm ứng chính xác theo biên hình ảnh, chống chạm đúp và chống ngón tay thứ hai cướp cử chỉ đang thực hiện.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/input_dispatch.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/input_dispatch.py`.
4. **What already works:** Ánh xạ tọa độ chuẩn hóa khóa biên `norm(1,1)` (`D2`), chặn pointer thứ 2 cướp cử chỉ (`D8`), quy tắc 1-release-1-select chống click kép.
5. **What is simulated only:** Chuột/con trỏ Windows trên màn hình Tkinter mô phỏng thay cho màn hình cảm ứng điện dung Sony A7C.
6. **What has no code yet:** Trình điều khiển/hook sự kiện cảm ứng phần cứng (touch digitizer) trên firmware `ILCE-7C`.
7. **Test evidence:** `test_rc1_ux_touch_recovery.py`, `test_rc2_safety_state_ux.py` (`D2/D7/D8`); `07_LCD_INTERFACE/screenshots/04_touch_control.png`.
8. **Limitations:** Chuột Windows ≠ độ trễ, vùng chạm ngón tay và driver cảm ứng vật lý trên Sony A7C.
9. **Dependencies:** Tầng sự kiện đầu vào phần cứng và thiết kế menu OSD trên thân máy thật.
10. **Remaining work:** Kiểm chứng chạm toàn menu trên màn hình cảm ứng thật của thân máy test Sony A7C.
11. **Final acceptance criteria:** Chạm chọn chính xác 100% vùng nút trên cảm ứng thật, không kẹt trạng thái khi nhấn nhanh.
12. **Priority:** P1 (Quan trọng UX).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID12 — Touch Fn
1. **Photographer need:** Truy cập nhanh các hành động hay dùng ngay trên cạnh màn hình cảm ứng khi đang ngắm chụp.
2. **Desired product behavior:** Thanh Touch Fn cho phép kích hoạt nhanh 4 thao tác cốt lõi (đổi Look, bật/tắt Calibration, bật/tắt Protect, v.v.) và có khóa vô hiệu hóa khi tắt Touch Fn để tránh chạm nhầm mũi/má.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`.
4. **What already works:** Thanh 4 hành động Touch Fn thực tế trên Screen `04` cùng cơ chế khóa (`disable guard`) khi tắt cảm ứng.
5. **What is simulated only:** Giao diện Touch Fn 4 nút trên PC Simulator dùng chuột/phím Windows.
6. **What has no code yet:** Tích hợp lưới Touch Fn phần cứng thực tế của Sony A7C FW 2.03.
7. **Test evidence:** `test_rc2_safety_state_ux.py` (4 Touch Fn actions + disable guard); `07_LCD_INTERFACE/screenshots/04_touch_control.png`; `07_LCD_INTERFACE/media/rc2_live_lcd_walkthrough.mp4`.
8. **Limitations:** Chưa có bằng chứng thực thi trên lưới Fn phần cứng của máy ảnh thật.
9. **Dependencies:** `ID11` (MenuTouchFull).
10. **Remaining work:** Kiểm chứng Touch Fn và chống chạm nhầm (EVF proximity sensor) trên thân máy test A7C.
11. **Final acceptance criteria:** Touch Fn hoạt động ổn định trên thân máy thật, tự khóa đúng lúc khi áp mắt vào EVF hoặc khi tắt.
12. **Priority:** P2 (Hỗ trợ UX).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID13 — Touch Playback
1. **Photographer need:** Khi đưa máy cho khách xem ảnh, có thể vuốt chuyển ảnh, phóng to (pinch) kiểm tra nét mắt và kéo xem chi tiết tự nhiên như điện thoại.
2. **Desired product behavior:** Hỗ trợ vuốt (swipe), phóng to/thu nhỏ (pinch zoom) và kéo (pan) mượt trên ảnh Playback; lọc bỏ giá trị `NaN`/`±Inf` ở hệ số zoom và không bị giật/mất cử chỉ.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/input_dispatch.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`.
4. **What already works:** Xử lý swipe/pan/pinch mô phỏng, lọc `NaN`/`±Inf` ở pinch scale (`D7`), khóa biên tọa độ (`D2`), chống cướp cử chỉ (`D8`).
5. **What is simulated only:** Giả lập cử chỉ cảm ứng bằng chuột/bàn phím Windows trên Screen `06`.
6. **What has no code yet:** Đọc đa điểm (multi-touch) và điều khiển khung hình Playback phần cứng trên Sony A7C thật.
7. **Test evidence:** `test_rc1_ux_touch_recovery.py`, `test_rc2_safety_state_ux.py` (`D2/D7/D8`); `07_LCD_INTERFACE/screenshots/06_playback_af_frame.png`.
8. **Limitations:** Màn hình A7C đời 1 có giới hạn phần cứng cảm ứng so với smartphone; chưa kiểm chứng hành vi thực tế trên máy thật.
9. **Dependencies:** `ID08` (Playback color), `ID11` (MenuTouchFull).
10. **Remaining work:** Xác minh khả năng hỗ trợ cử chỉ cảm ứng trên phần cứng LCD thật của Sony A7C.
11. **Final acceptance criteria:** Vuốt/zoom/pan ảnh mượt trên màn hình thật của A7C mà không đứng máy hay sai tỷ lệ ảnh.
12. **Priority:** P2 (Hỗ trợ UX).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID14 — LCD Calibration
1. **Photographer need:** Khắc phục đặc điểm màn hình LCD sau của Sony A7C hơi phẳng và ám xanh lục ngoài trời để ảnh hiển thị trung thực hơn khi cho khách xem.
2. **Desired product behavior:** Hiệu chỉnh hiển thị **chỉ tác động lên màn hình xem (`Monitor-Only`)**, tuyệt đối **không làm thay đổi dù 1 bit** dữ liệu ảnh JPEG hoặc RAW lưu xuống thẻ nhớ.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py`.
4. **What already works:** Lớp `DisplayCalibration` tách hoàn toàn nhánh hiển thị khỏi nhánh lưu file (`MAE = 0.0` giữa JPEG khi bật và tắt Calibration), giao diện so sánh Before/After trên Screen `05`/`05b`.
5. **What is simulated only:** Mô phỏng hiệu chỉnh hiển thị trên màn hình PC.
6. **What has no code yet:** Điều chỉnh thanh ghi hiển thị phần cứng (VPH/LCD panel LUT) và đo hiệu chuẩn tấm nền vật lý trên Sony A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`; `07_LCD_INTERFACE/screenshots/05_display_cal_after.png`, `05b_display_cal_before.png`.
8. **Limitations:** Chưa đo bằng colorimeter trên tấm nền LCD vật lý của Sony A7C để chốt thông số bù ám xanh lục chính xác.
9. **Dependencies:** Thiết bị đo màu (colorimeter) + thân máy test Sony A7C.
10. **Remaining work:** Đo quang phổ tấm nền LCD thật và kiểm chứng cơ chế bù hiển thị monitor-only trên phần cứng.
11. **Final acceptance criteria:** Giảm sai lệch màu LCD đo bằng colorimeter trong khi tệp JPEG/RAW xuất ra khớp bit 100% (`MAE = 0.0`) khi bật/tắt.
12. **Priority:** P1 (Quan trọng UX).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID15 — Playback AF Frame
1. **Photographer need:** Kiểm tra nhanh điểm lấy nét mắt/mặt ngay khi xem lại ảnh để biết ảnh nét chuẩn trước khi rời bối cảnh.
2. **Desired product behavior:** Vẽ hộp AF chính xác theo tọa độ pixel ảnh trên Playback (sai số `<= 1 px`), hiển thị rõ `NO AF DATA` khi tệp không có hoặc có dữ liệu AF lỗi (`NaN`/`Inf`/ngoài biên).
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/lcd_renderer.py`.
4. **What already works:** Kiểm định tọa độ ground-truth tổng hợp `(0.35, 0.42)` và `(0.65, 0.28)` lệch `<= 1.0 px` trên LCD `640×480`, từ chối dữ liệu AF hỏng và hiện `NO AF DATA` (`C19`), đổi nhãn tường minh thành `SIM AF` / `1:1 SIM AF`.
5. **What is simulated only:** Tọa độ AF hiện tại là siêu dữ liệu mô phỏng do người dùng/test tạo ra (`SIM AF`), không phải hộp lấy nét pha từ cảm biến Sony.
6. **What has no code yet:** Giải mã thẻ nhị phân `Sony MakerNote AF` (Eye-AF / Face / Focus Location) từ ảnh thật của Sony A7C FW 2.03.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc2_safety_state_ux.py`, `test_rc21_minor_fixes.py` (3 test ground-truth `<= 1 px`); `07_LCD_INTERFACE/screenshots/06_playback_af_frame.png`, `06b_playback_no_af_data.png`.
8. **Limitations:** Không giải mã được hộp AF thật từ MakerNote của Sony; screenshot cũ từ RC2 còn minh họa điểm AF đặt trên vùng tóc.
9. **Dependencies:** Bộ mẫu ảnh thật có Eye-AF từ Sony A7C và tài liệu giải mã MakerNote AF tags.
10. **Remaining work:** Viết bộ giải mã MakerNote AF thật và căn chỉnh tọa độ với crop/orientation thực tế trên thân máy A7C.
11. **Final acceptance criteria:** Hộp AF hiển thị khớp chính xác mắt/điểm lấy nét của ảnh chụp thật trên Sony A7C.
12. **Priority:** P2 (Hỗ trợ tác nghiệp).
13. **PC offline status:** `PASS_OFFLINE`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID16 — Trash Protection
1. **Photographer need:** Khóa bảo vệ các ảnh khách đã ưng ý để tránh bấm nhầm xóa mất ảnh quan trọng trong buổi chụp.
2. **Desired product behavior:** Đánh dấu `PROT ON`/`PROT OFF` minh bạch (mặc định `OFF`), chặn xóa khi đang khóa (`PROT ON (LOCKED)`), và đảm bảo cập nhật trạng thái bảo vệ an toàn tuyệt đối trước tranh chấp ghi đồng thời (không mất dữ liệu, không split-brain).
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/s8_integration/portable_lock.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/shot_store.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/capture_candidate.py`; `03_SOURCE_CODE/s8_integration/staging_integrated/integrated.py`.
4. **What already works:** Giao diện `PROT ON/OFF` minh bạch trên Screen `07`; khóa đa tiến trình OS thật trên Windows (`GetFileInformationByHandle`) và Linux (`fcntl`/inode) kết hợp CAS SHA-256 trước mọi lệnh `os.replace()` (phát hiện `LockLostError` / `ConcurrentWriteError`, cách ly tệp tạm không unlink).
5. **What is simulated only:** Nút khóa/xóa trên giao diện PC Simulator thay cho nút vật lý và thuộc tính Read-Only FAT/exFAT trên thẻ SD của máy ảnh.
6. **What has no code yet:** Tích hợp thuộc tính khóa tệp chuẩn DCF/EXIF trên hệ thống tệp thẻ nhớ SD của firmware Sony A7C thật.
7. **Test evidence:** `test_rc2_safety_state_ux.py`, `test_rc21_b7_multiprocess.py`, `test_rc21_hotfix_b7_integrated.py` (`7/7 PASS` trên Windows; kiểm định độc lập trên Linux PASS); `07_LCD_INTERFACE/screenshots/07_protect_delete_guard.png`.
8. **Limitations:** Vẫn còn cửa sổ TOCTOU cực hẹp giữa bước kiểm tra CAS/lock và `os.replace()` (residual mức Low `H-3`, cần tiến trình thù địch chèn đúng mili-giây đó); chưa kiểm chứng trên phần cứng SD của máy ảnh thật.
9. **Dependencies:** `03_SOURCE_CODE/s8_integration/portable_lock.py`.
10. **Remaining work:** Kiểm chứng tương thích thuộc tính Protect chuẩn Sony trên thẻ nhớ SD/exFAT của thân máy test.
11. **Final acceptance criteria:** Ảnh khóa Protect trên thân máy không thể bị xóa nhầm và đồng bộ đúng trạng thái khóa khi đọc lại trên máy ảnh và PC.
12. **Priority:** P1 (An toàn dữ liệu ảnh).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID17 — Stability
1. **Photographer need:** Máy hoạt động bền bỉ suốt cả buổi chụp kéo dài nhiều giờ, hàng trăm/nghìn tấm, không treo máy, không rò rỉ bộ nhớ, không hỏng tệp.
2. **Desired product behavior:** Chạy ổn định dưới tải kéo dài, giải phóng bộ nhớ sau khi xử lý, khôi phục trạng thái an toàn khi tệp cấu hình hỏng (`STATE_CORRUPT`), dọn tệp tạm đúng phạm vi ứng dụng (`.a7csim_*`) và hoàn tác nguyên tử cặp ảnh nếu ghi index lỗi.
3. **Current source components:** `03_SOURCE_CODE/04_LCD_SIMULATOR/simulator_state.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/color_pipeline.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/session_storage.py`; `03_SOURCE_CODE/04_LCD_SIMULATOR/stress_soak_rc1.py`.
4. **What already works:** Stress soak trên PC ổn định (RAM khởi điểm `~37.5 MB`, duy trì `~145–152 MB`, trả về `~50 MB` sau GC); 10.500 lần chuyển Look `0` lỗi; tách biệt pool UI và Capture; hoàn tác nguyên tử cặp `.jpg`/`.json` (`C11`); dọn tệp tạm chỉ đúng phạm vi app (`C4`); phục hồi state an toàn (`STATE_CORRUPT`).
5. **What is simulated only:** Toàn bộ bài stress soak và đo RAM/Working Set chạy trên Windows PC (`Python 3.12`), không phản ánh RTOS hay giới hạn phần cứng BIONZ X.
6. **What has no code yet:** Bài test bền bỉ (endurance), đo nhiệt độ, hao pin và xử lý rút pin đột ngột trên thân máy Sony A7C thật.
7. **Test evidence:** `test_dec29_product_core.py`, `test_rc1_ux_touch_recovery.py`, `test_rc2_safety_state_ux.py`; `09_TEST_AND_ACCEPTANCE/rc1_stress_soak_ram_log.csv`.
8. **Limitations:** Độ ổn định trên PC Windows ≠ độ ổn định trên BIONZ X RTOS.
9. **Dependencies:** Thân máy test dự phòng riêng biệt để chạy endurance/thermal/power-cut test.
10. **Remaining work:** Thực hiện chuỗi bắn liên thanh, đo nhiệt và thử nghiệm cắt nguồn đột ngột trên thân máy test A7C.
11. **Final acceptance criteria:** Đạt chuẩn chụp liên tục dài giờ không treo, không lỗi cơ sở dữ liệu thẻ SD, không quá nhiệt trên thân máy thật.
12. **Priority:** P0 (An toàn vận hành).
13. **PC offline status:** `PARTIAL`
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`

## ID18 — Recovery Readiness
1. **Photographer need:** Đảm bảo thân máy kiếm sống duy nhất không bao giờ bị brick; nếu có sự cố, luôn quay về trạng thái nguyên bản sạch sẽ trong 1 bước.
2. **Desired product behavior:** Mọi thay đổi mã/cấu hình đều có kiểm kê đối soát toàn vẹn (golden 164 entries), chính sách phê duyệt patch độc lập (allowlist 5 tệp), rollback khoanh vùng không xóa nhầm tệp người dùng, cổng `GATE-02` fail-closed chờ chữ ký thật, và quy trình cứu máy phần cứng đã kiểm chứng.
3. **Current source components:** `03_SOURCE_CODE/rc2_preflight.py`; `03_SOURCE_CODE/s8_integration/applied_inventory.py`; `03_SOURCE_CODE/s8_integration/patch_authorization.py`; `03_SOURCE_CODE/s8_integration/AUTHORIZED_PATCH_POLICY.json`; `03_SOURCE_CODE/s8_integration/CANDIDATE_APPLIED_MANIFEST.json`; `03_SOURCE_CODE/s8_integration/rollback_s8_staging.py`; `03_SOURCE_CODE/s8_integration/intake_sandbox/intake_gate02_runner.py`.
4. **What already works:** Preflight Option B fail-closed (`exit 2`, không traceback); đối soát A16 `54/54` tệp LF (`0` CRLF, `0` anomaly); chính sách phê duyệt độc lập 5 tệp chặn mọi file thứ 6 tự khai (`7/7 PASS`); rollback khoanh vùng bảo toàn tệp lạ/đã sửa; kiểm tra 5 biến cô lập chữ ký `OWNER_SIGN_OFF` (`6/6 PASS`, giữ cứng `GATE-02 = NO-GO`).
5. **What is simulated only:** Toàn bộ apply/verify/rollback/preflight chỉ kiểm chứng trên hệ thống tệp máy tính (PC/Linux sandbox).
6. **What has no code yet:** Công cụ và quy trình cứu soft-brick/warmboot/mất nguồn thực địa cho phần cứng Sony `ILCE-7C` thật (`C4`).
7. **Test evidence:** `test_rc1_s8_reconciliation.py`, `test_rc2_s8_safety.py`, `test_rc21_b7_multiprocess.py`, `test_rc21_signoff_isolated.py`, `test_rc21_hotfix_patch_auth.py`; `07_LCD_INTERFACE/screenshots/08_settings_governance.png`.
8. **Limitations:** Đang bị **`BLOCKED`** bởi 2 rào chắn cứng: (1) chưa có chữ ký thật của William (`GATE-02 = NO-GO`); (2) chưa có năng lực cứu brick phần cứng trên thân máy thật (`0/18`). Lưu ý residual mức Low `H-4`: cần ghim ngoài (external pin) mã băm SHA-256 của gói ZIP và tệp policy khi bàn giao.
9. **Dependencies:** Điều kiện `C1–C7` mở lại firmware, thân máy test riêng, và chữ ký phê duyệt thật của chủ dự án gắn với checkpoint SHA + manifest SHA-256 + scope `GATE-02-INTAKE`.
10. **Remaining work:** Xây dựng & kiểm chứng quy trình phục hồi 1 bước trên thân máy test riêng; hoàn tất kiểm định độc lập và nhận `OWNER_SIGN_OFF`.
11. **Final acceptance criteria:** Chữ ký `OWNER_SIGN_OFF` hợp lệ gắn đúng checkpoint/manifest + chứng minh thực địa phục hồi máy về stock sạch 100% sau crash/mất nguồn trên thân máy test.
12. **Priority:** P0 (Cổng an toàn sinh tử).
13. **PC offline status:** `BLOCKED` *(Tầng S8 offline PASS; tổng thể giữ BLOCKED vì `GATE-02 = NO-GO` và `0/18` hardware recovery)*
14. **Real camera body status:** `UNVERIFIED (BODY VERIFIED = 0/18)`
