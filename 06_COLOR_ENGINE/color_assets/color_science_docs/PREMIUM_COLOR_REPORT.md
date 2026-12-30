# Báo cáo Khoa học Màu Cao cấp · Phase 9 (`09/12/2026`)

> [!IMPORTANT]
> **TRẠNG THÁI CHIẾN LƯỢC DỰ ÁN (SECTION 15)**
> - **`FIRMWARE ENGINEERING: FROZEN.`** *(Đóng băng hoàn toàn tại mốc Phase 8 `5220a48` sau khi xác nhận máy thật Sony **ILCE-7C · Body Ver. `2.00` · Lens Ver. `02`**; `0` tệp `.mod` được biên dịch lại trong Phase 9.)*
> - **`PREMIUM COLOR SCIENCE: ACTIVE.`** *(Trọng tâm nâng cấp khoa học màu OKLab + ánh sáng tuyến tính, kiểm định độc lập trên tập holdout `V01–V14` và chuẩn hóa quy trình hậu kỳ Lightroom Classic / Photoshop.)*
> - **`REAL CAMERA DEPLOYMENT: NO-GO.`** *(`Hardware tests: 0`, `isp_sync_gate = 0` khóa cứng; mọi mô phỏng `ISP-sim` đều là `HARDWARE UNVERIFIED`.)*
> - **Nhãn pháp lý & trung thực bắt buộc:** `HOANG_FL_INSPIRED_STUDY_02` là hồ sơ **`RESEARCH-ONLY FL-INSPIRED`** — **KHÔNG phải** Creative Look `FL` chính hãng của Sony A7C II và **KHÔNG tuyên bố bất kỳ tỷ lệ `%` tương đồng nào** (`0% similarity claim`).

---

## 1. Bối cảnh chiến lược & Mục tiêu Phase 9

Sau khi Phase 8 (`FW200_FEASIBILITY.md`, commit `5220a48`) xác nhận trực tiếp thân máy chính chạy **Body Ver. `2.00` / Lens Ver. `02`** (`VERIFIED`) và kết luận `BLOCKED` cho cả nhánh port FW `2.00` lẫn đồng bộ ISP Still (`ISP_SYNC_FEASIBILITY.md`), dự án đóng băng nhánh firmware và chuyển trọng tâm sang **Khoa học Màu Cao cấp trên PC** nhằm nâng cấp toàn diện 2 phong cách màu chủ lực cho Sony ILCE-7C:

1. **`HOANG_CLEAR_STUDY_03`** (Chụp khách / dịch vụ / chân dung ngoài trời & trong nhà): thay thế điểm yếu của `CLEAR study 02` (ám hồng phụ trên nền `Portrait`, `8` bậc phẳng trục xám và lệch trung tính `max_neutral_C_star = 0.5636`).
2. **`HOANG_FL_INSPIRED_STUDY_02`** (Nghệ thuật / storytelling / núi rừng Tây Bắc): nâng cấp từ `FL-inspired 01` lên độ sâu filmic rõ nét hơn ở bầu trời, rừng thông/lá xanh và bóng đổ trong khi vẫn bảo toàn da người Việt tự nhiên, không bệt và không ám teal-orange cực đoan.

Toàn bộ quá trình tinh chỉnh tham số chỉ thực hiện trên **14 cảnh Tuning (`T01–T14`)**, đóng băng hoàn toàn trước khi chạy kiểm định một lần duy nhất (**one-shot**) trên **14 cảnh Holdout độc lập (`V01–V14`)** — chi tiết xem tại [COLOR_VALIDATION_REPORT.md](COLOR_VALIDATION_REPORT.md).

---

## 2. Nghiên cứu nguồn tham chiếu Sony `FL` (Section 4 — Hướng A, B, C)

### 2.1 Tổng hợp đánh giá 3 hướng tiếp cận

| Hướng nghiên cứu | Hiện trạng & Bằng chứng thực chứng | Mức xác minh | Phán quyết Phase 9 |
|---|---|---|---|
| **Hướng A — Sony Imaging Edge Desktop (`Edit`)** | Hỗ trợ mở `.ARW` của `ILCE-7CM2` & `ILCE-6700`, cho phép chuyển qua lại Creative Look **`ST ↔ FL`** trên **cùng 1 tệp `.ARW`** và xuất TIFF 16-bit / JPEG ([Sony Imaging Edge Desktop](https://support.d-imaging.sony.co.jp/app/imagingedge/)). Tuy nhiên tồn tại **3 giới hạn kỹ thuật & pháp lý cứng** (xem Mục 2.2). Máy tính hiện tại chưa cài Imaging Edge Desktop. | `VERIFIED` (tính năng hỗ trợ) / `UNVERIFIED` (EULA trích xuất thương mại) | **Giữ làm kênh đối chứng tùy chọn** (ghi rõ điều kiện kỹ thuật & pháp lý trong [COLOR_WORKFLOW_GUIDE.md](COLOR_WORKFLOW_GUIDE.md)); **không dùng** để dựng LUT thương mại khi chưa xác minh EULA. |
| **Hướng B — Nguồn cộng đồng & kho mở** | Kho `751K/sony-look-bridge` phát hành mã nguồn giấy phép **MIT**, nhưng **chủ động loại trừ toàn bộ bảng hằng số độc quyền của Sony** khỏi kho công khai. Kiểm kê `2.020` mục `raw.pixls.us` và kho mở ghi nhận **`0` cặp ColorChecker `ARW + JPEG` (`FL` vs `ST`)** thật của `ILCE-7CM2` / `ILCE-6700` có giấy phép CC0/MIT. | `VERIFIED` (`0` cặp mở đủ điều kiện) | **KHÔNG đủ dữ liệu mở sạch pháp lý** để fit định lượng Sony `FL` chính hãng. |
| **Hướng C — Thiết kế `HOANG_FL_INSPIRED_STUDY_02` sạch pháp lý** | Thiết kế hoàn toàn trong OKLab + ánh sáng tuyến tính bởi dự án (`tools/phase9_color_science.py`), sạch 100% quyền sử dụng cho chụp dịch vụ thương mại, tách bạch hoàn toàn đặc tính Sony `FL` đã xác minh khỏi quyết định thẩm mỹ của dự án. | `VERIFIED` (mã nguồn, unit test & holdout `V01–V14`) | **CHỌN cho Phase 9.** |

### 2.2 Ba giới hạn bắt buộc ghi nhận của Hướng A (`Imaging Edge Desktop Edit`)
1. **Phụ thuộc nhiệt độ màu `Daylight D65` (`VERIFIED`):** Khối tham số Creative Look nhúng trong IFD chỉ mang `LinearMatrix16` cho nguồn sáng Daylight; mọi suy luận ma trận từ đường này chỉ chính xác với ảnh cân bằng trắng D65.
2. **Lệch highlight và DRO so với thân máy thật (`VERIFIED` theo `751K/sony-look-bridge`):** `Edit` luôn chạy chuỗi `SSCS` + `ChromaSuppress` nội bộ, gây sai lệch lên tới **`9.4 ΔE00`** ở vùng highlight **`+2 EV`** và cho hành vi `DRO` khác biệt với JPEG xuất trực tiếp từ thân máy thật.
3. **Rủi ro pháp lý EULA chưa được xác minh (`UNVERIFIED`):** Điều khoản EULA đi kèm bộ cài Sony Imaging Edge Desktop không công khai bản đầy đủ trên web để đối soát quyền trích xuất bảng màu cho mục đích thương mại; đồng thời môi trường hiện tại chưa cài đặt phần mềm này.

### 2.3 Tách bạch đặc tính Sony `FL` đã xác minh vs Quyết định thẩm mỹ của dự án

| Phân nhóm | Nội dung cụ thể | Mức xác minh |
|---|---|---|
| **Đặc tính Sony `FL` đã xác minh** | Theo [Sony ILCE-7CM2 Help Guide · Creative Look `0411B`](https://helpguide.sony.net/ilc/2360/v1/en/contents/0411B_creative_look.html): tạo **tương phản sắc nét**, **màu tổng thể dịu** (calm/muted saturation), nhấn **chiều sâu trời xanh và mảng xanh lá**. Theo phân tích `751K/sony-look-bridge`: pipeline trên máy thật có khả năng **thích ứng WB theo dải `4100K–6550K`** (điều mà một 3D LUT tĩnh không tự thực hiện được). | `VERIFIED` |
| **Quyết định thẩm mỹ của dự án (`HOANG_FL_INSPIRED_STUDY_02`)** | Bảo vệ sắc **da chân dung Việt Nam sáng sạch tự nhiên** (`skin med_dL = +1.578`, không ám cam cháy hoặc xám bệt), áp **highlight roll-off mềm bậc C²** (`0` clip 3 kênh mới), chuyển lá xanh về hướng **xanh thông trầm có chiều sâu** (`dH = +10.5°`, `med_dL = -2.079`, `med_db = -2.676`), tăng chiều sâu bầu trời cobalt-cyan (`med_dL = -1.453`, `med_da = -1.189`), và **tuyệt đối không đẩy teal-orange cực đoan** lên vùng trung tính. | `VERIFIED` (thiết kế dự án; **`0%` tuyên bố giống Sony `FL`**) |

---

## 3. Kiến trúc Khoa học Màu Phase 9 (`tools/phase9_color_science.py`)

Toàn bộ động cơ màu mới trong phase9_color_science.py (`../tools/phase9_color_science.py`) từ bỏ các phép điều chỉnh kênh RGB tuyến tính cục bộ rời rạc của Phase 3–4 để chuyển sang **pipeline vật lý – cảm nhận 4 tầng**:

1. **Giải mã ánh sáng tuyến tính chính xác (`IEC 61966-2-1`):** Áp đúng hàm sRGB EOTF (`srgb_to_linear_np`) trước khi biến đổi màu và mã hóa ngược bằng sRGB OETF (`linear_to_srgb_np`).
2. **Điêu khắc màu trong không gian cảm nhận OKLab (`L, a, b, C, h`):**
   - Biến đổi theo ma trận chuẩn Björn Ottosson (`linear_srgb_to_oklab_np` / `oklab_to_linear_srgb_np`), tách độc lập độ sáng cảm nhận `L`, độ bão hòa `C = hypot(a, b)` và góc sắc độ `h = atan2(b, a)` giúp không làm gãy độ sáng khi xoay hue lá/trời.
   - Toàn bộ cửa sổ chọn vùng màu dùng hàm bậc 5 liên tục C² (`smootherstep`) và cửa sổ góc `raised_cos_hue_window`, loại bỏ hoàn toàn gờ gãy chuyển sắc và giúp bảng nén ISP `5×9×9 RefAdr` khớp mượt.
3. **Bảo toàn tuyệt đối trục trung tính & nén biên gamut bảo toàn hue (`oklab_to_linear_srgb_gamut_safe`):**
   - Chốt cứng điểm đen `(0,0,0) → (0,0,0)` và điểm trắng `(1,1,1) → (1,1,1)`.
   - Ngưỡng `chroma gate` thích ứng theo độ sáng (`c_floor_soft = 0.017 + 0.020*(1 - Lc)`) giữ hệ số dịch màu bằng `0` trên toàn bộ các nút lân cận trục xám của lưới `33³`, đưa sai lệch trung tính thực tế sau nội suy tam tuyến xuống **`max_neutral_C_star = 0.007384`** (`CLEAR03 33³`) và **`0.032992`** (`FL02 33³`) — thấp hơn nhiều ngưỡng mục tiêu `< 0.05` (giá trị giải tích đạt `0.000018`).
   - Mọi điểm vượt biên gamut sRGB tuyến tính được tìm kiếm nhị phân 12 bước (`< 2.5×10⁻⁴`) để nén riêng độ bão hòa `C` trong khi **bảo toàn chính xác `L` và góc sắc độ `h`**, tránh hiện tượng đổi màu giả khi cắt kênh cứng.
4. **Xuất song song 2 độ phân giải chuẩn hóa tái lập bit-for-bit:**
   - Bản **`33×33×33`** (`35.937` nút): tối ưu cho **Photoshop & Lightroom Classic Creative Profile** với độ mượt gradient và trung tính cao nhất.
   - Bản **`17×17×17`** (`4.913` nút): tương thích ngược với pipeline kiểm định ISP (`bionz-cli cube-smod`) và công cụ chỉ nhận lưới 17³.

### 3.1 Danh mục sản phẩm `.cube` Phase 9 & Baseline bất biến Phase 4 (`VERIFIED`)

| Tệp `.cube` | Vai trò & Miền màu | Kích thước lưới / Dung lượng | SHA-256 đầy đủ (`VERIFIED` trên ổ đĩa) |
|---|---|---:|---|
| HOANG_CLEAR_study_03_sRGB_33.cube (`../lut/CLEAR/HOANG_CLEAR_study_03_sRGB_33.cube`) | **Phase 9 Chính (PS/LrC)** · Encoded sRGB | `33³` · `1.078.368 B` | `9498c99b23f02c4fa9b01e435b1c00cc7629afbe91fa83c41e2386138ba2c5ac` |
| HOANG_CLEAR_study_03_sRGB.cube (`../lut/CLEAR/HOANG_CLEAR_study_03_sRGB.cube`) | **Phase 9 ISP-compat** · Encoded sRGB | `17³` · `147.648 B` | `4e67552d39849ae763f85e3dcd1ce129841818b28bd43a2e0f692143f4ef8d52` |
| HOANG_FL_inspired_study_02_sRGB_33.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB_33.cube`) | **Phase 9 Chính (PS/LrC · `RESEARCH-ONLY FL-INSPIRED`)** · Encoded sRGB | `33³` · `1.078.426 B` | `00834c8fdc021634cb7dbdcc6a1e42535dfd9ffc912412e17cc737f6fabd5c1b` |
| HOANG_FL_inspired_study_02_sRGB.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_study_02_sRGB.cube`) | **Phase 9 ISP-compat (`RESEARCH-ONLY FL-INSPIRED`)** · Encoded sRGB | `17³` · `147.706 B` | `ee040ce7a211c8fae5f507ba7c2f3cd0b36ad8332aa5c321f98a969913c5bf50` |
| HOANG_CLEAR_study_01_sRGB.cube (`../lut/CLEAR/HOANG_CLEAR_study_01_sRGB.cube`) | Baseline Phase 3 *(bất biến, không sửa)* | `17³` · `147.543 B` | `9ecbc606adc7ca12352d65f2b0895e1f72366b01ae2186fe0421cae79a7d7540` |
| HOANG_CLEAR_study_02_sRGB.cube (`../lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube`) | Baseline Phase 4 *(bất biến, không sửa)* | `17³` · `147.589 B` | `612d6e89cd582fcb21bb75dd219326460e2d78d2fd8587c6c7af0bb5321106a0` |
| HOANG_FL_inspired_research_01_sRGB.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube`) | Baseline Phase 4 *(bất biến, không sửa)* | `17³` · `147.597 B` | `668a995236425353006f30b530d83072af2b7c69c6c35b0442672cccd7c0d34e` |

Toàn bộ 3 tệp baseline Phase 4 được kiểm tra tự động khớp từng byte trong test_phase9_color_science.py (`../tests/test_phase9_color_science.py`) (`6/6` unit test PASS).

---

## 4. Chứng minh định lượng & thị giác nâng cấp trên Holdout độc lập (`V01–V14`)

Số liệu trích xuất 100% từ `work/phase9-preview/phase9_validation_metrics.json` trên **14 cảnh Holdout chưa từng dùng để tinh chỉnh** (`96.152` pixel mẫu ΔE00 và `24.433.920` pixel toàn ảnh cho clipping; nền tập mẫu: `27× Portrait / 1× Standard / 28× DRO=Auto` trên toàn bộ `28` cảnh; riêng Holdout gồm `10` Tamron 28–75mm G2 + `3` Viltrox 85mm F2.0 FE + `1` Viltrox 85mm F1.8).

### 4.1 Vì sao `HOANG_CLEAR_STUDY_03` vượt `HOANG_CLEAR_STUDY_02`

| Chỉ tiêu kiểm chứng (Holdout `V01–V14`) | `CLEAR study 02` (`17³` Base) | `CLEAR study 03` (`33³` Phase 9) | Cải thiện thực chứng |
|---|---:|---:|---|
| **Độ lệch trục xám (`max_neutral_C_star`)** | `0.563637` | **`0.007384`** *(17³: `0.033769`)* | **Giảm lệch trục trung tính 76 lần**, giữ váy trắng/mây/tường sạch tuyệt đối. |
| **Bậc phẳng 8-bit trục xám (`plateaus / unique`)** | `8` bậc / `248` mức | **`4` bậc / `252` mức** | **Giảm một nửa số bậc bệt neutral ramp**, chuyển sáng mượt hơn. |
| **Vùng Da (`skin`, `n=3.347`: `med ΔL* / Δa* / Δb*`)** | `+2.354 / +0.732 / -0.015` | **`+1.930 / +0.011 / -0.258`** | **Triệt tiêu ám hồng dư** trên nền Sony `Portrait` (`+0.732 → +0.011`) đồng thời **khử vàng da** (`-0.258`) và giữ độ sáng tự nhiên. |
| **Vùng Hoa (`flowers`, `n=15.353`: `med ΔC*`)** | `-0.300` *(hơi bệt)* | **`+0.852`** | **Giữ và làm trong sắc hoa/thổ cẩm** thay vì làm nhạt màu như `study 02`. |
| **Vùng Trời (`sky`, `n=5.047`: `med Δa* / ΔC*`)** | `-0.958 / -0.363` | **`-1.498 / +0.774`** | Tách bầu trời khỏi ám tím xanh sang sắc **cyan-blue trong trẻo, giữ độ tươi**. |
| **Vùng Lá (`foliage`, `n=11.380`: `med Δb*`)** | `+0.387` *(ngả vàng thêm)* | **`-0.933`** | **Khử sắc vàng-chanh gắt** đặc trưng của Sony, trả lại mảng cỏ/lá tự nhiên. |
| **Chuyển đổi ISP-sim (`Mean / P95 / Max / Skin`)** | `0.5984 / 1.8979 / 4.4604 / 0.5443` | **`0.6133 / 1.5045 / 2.3391 / 0.4856`** | Giảm mạnh sai số biên `P95` (`-20,7%`), `Max` (`-47,6%`) và `Skin` (`-10,8%`); **PASS 100% Section 9** *(bản `17³` đạt `0.5666 / 1.2827 / 0.4168`)*. |
| **Clipping (`24.433.920` px: `3-ch W/B` · `1-ch W/B`)** | `0 / 0` · `0 / 0` | **`0 / 0`** · `53.706` (`0,220%`) / `6.611` (`0,027%`) | `0` cháy trắng/bệt đen 3 kênh mới; ghi nhận minh bạch `0,220%` pixel chạm 1 kênh biên sáng (hoa/nắng mạnh) do tăng độ tươi hoa & trời. |

**Quan sát thị giác 1:1 (`holdout_hero_compare.png`, `holdout_1to1_crops.png`):** Trên cảnh chân dung váy ren trắng & hoa sao nhái (`V12`) và chân dung cận mặt nắng chiều (`V11`, Viltrox 85mm), `CLEAR03` loại bỏ rõ vệt hồng-tím dư trên da của `CLEAR02`, làm sạch váy trắng và chuyển bầu trời (`V09`) sang xanh cyan trong trẻo mà không làm nhạt hoa hồng tím.

### 4.2 Vì sao `HOANG_FL_INSPIRED_STUDY_02` vượt `HOANG_FL_INSPIRED_01`

| Chỉ tiêu kiểm chứng (Holdout `V01–V14`) | `FL-inspired 01` (`17³` Base) | `FL-inspired 02` (`33³` Phase 9) | Cải thiện thực chứng |
|---|---:|---:|---|
| **Độ lệch trục xám (`max_neutral_C_star`)** | `0.475706` | **`0.032992`** *(17³: `0.055212`)* | **Giảm lệch trung tính 14,4 lần**, triệt tiêu ám màu lên vùng xám/trắng. |
| **Bậc phẳng 8-bit trục xám (`plateaus / unique`)** | `19` bậc / `237` mức | **`10` bậc / `246` mức** | **Giảm gần một nửa bậc bệt** của đường S-curve, mượt chuyển sắc hơn rõ rệt. |
| **Tương phản vùng tối (`shadows`, `n=14.876`: `med ΔL*`)** | `-1.156` | **`-2.519`** | Tạo **độ chắc và chiều sâu bóng đổ filmic** rõ rệt mà không bệt đen 3 kênh (`0` clip 3-ch). |
| **Vùng Da (`skin`, `n=3.347`: `med ΔL* / Δa* / Δb*`)** | `-0.080 / -0.714 / -0.496` | **`+1.578 / -0.549 / -0.624`** | Khắc phục nhược điểm **da hơi tối/xỉn** của `FL01`, giữ khuôn mặt **sáng tự nhiên có sức sống** ngay trên nền tương phản sâu. |
| **Vùng Trời (`sky`, `n=5.047`: `med ΔL* / Δa*`)** | `+0.184 / -0.250` | **`-1.453 / -1.189`** | Đưa bầu trời từ phẳng/sáng nhẹ sang **xanh cobalt-cyan sâu giàu không khí filmic**. |
| **Vùng Lá (`foliage`, `n=11.380`: `med ΔL* / Δb* / ΔC*`)** | `-2.494 / -1.699 / -1.729` | **`-2.079 / -2.676 / -2.506`** | Tách hẳn sắc vàng-chanh sang **xanh rừng thông đằm sâu**, giảm cảm giác gắt cỏ nắng. |
| **Chuyển đổi ISP-sim (`Mean / P95 / Max / Skin`)** | `0.5312 / 1.2042 / 2.3649 / 0.5335` | **`0.7063 / 1.7558 / 2.8951 / 0.5605`** | Giữ trọn sắc thái filmic sâu hơn mà vẫn **PASS 100% ngưỡng Section 9** *(bản `17³` đạt `0.6280 / 1.4289 / 0.5105`)*. |
| **Clipping (`24.433.920` px: `3-ch W/B` · `1-ch W/B`)** | `0 / 0` · `0 / 0` | **`0 / 0`** · `23` (`0,0001%`) / `10.288` (`0,042%`) | `0` clip 3 kênh mới; ghi nhận minh bạch `0,042%` pixel chạm biên 1 kênh đen do S-curve kéo sâu bóng đổ. |

**Quan sát thị giác 1:1 (`holdout_hero_compare.png`, `holdout_1to1_crops.png`):** Trên cảnh núi hoàng hôn (`V06`), picnic ngược sáng (`V01`), thổ cẩm ISO 1250 (`V04`) và bầu trời/váy trắng (`V09`, `V11`, `V12`), `FL02` tách lớp rõ giữa nền xanh sâu/tóc chắc và khuôn mặt sáng sạch tự nhiên; crop 1:1 dải chuyển mây núi `V06` hoàn toàn mượt không phát sinh banding.

---

## 5. Giới hạn kỹ thuật trung thực (Section 7)

1. **Giới hạn của 3D LUT tĩnh dưới dịch chuyển Exposure `±1 EV` & WB `±800K` (`VERIFIED`):**
   - Khác với bộ xử lý BIONZ XR trên A7C II (có thích ứng WB `4100K–6550K`), một 3D LUT tĩnh không tự dịch chuyển theo đèn hoặc phơi sáng sai.
   - Thực nghiệm Stress Test trên `26.244` pixel holdout (`phase9_validation_metrics.json`):
     - **`CLEAR03`:** Giữ `0` clip trắng 3 kênh ở mọi chế độ và giữ `skin med_dL` ổn định (`+1.899` đến `+1.970`), nhưng khi **thừa sáng `+1 EV`** đỉnh lệch màu `max ΔE00` tăng từ `5.614` lên **`6.456`** và `skin med_dC` giảm thêm về `-0.373`; khi **lệch WB mát `+800K`**, tổng `mean ΔE00` tăng từ `1.7204` lên **`1.8518`**.
     - **`FL02`:** Giữ `0` clip trắng 3 kênh, nhưng khi **thiếu sáng `-1 EV`**, vùng da trượt xuống nửa dưới của đường S-curve làm độ sáng da giảm hơn một nửa (`skin med_dL`: `+1.635 → +0.729`), và khi **thừa sáng `+1 EV`**, `max ΔE00` tăng từ `7.6994` lên **`8.3595`** (`skin med_dC`: `-0.905 → -1.021`).
   - **Hệ quả thực hành:** Bắt buộc cân bằng **Exposure và White Balance trong Lightroom/ACR TRƯỚC khi áp LUT** (xem [COLOR_WORKFLOW_GUIDE.md](COLOR_WORKFLOW_GUIDE.md)).
2. **3D LUT không thay thế được xử lý không gian của BIONZ XR (`VERIFIED`):** 3D LUT là ánh xạ điểm-tới-điểm `f(R, G, B)`. LUT **KHÔNG** thể tái tạo `Sharpness`, `Sharpness Range`, `Clarity`, local contrast, vi tương phản hay thuật toán khử nhiễu đa tần theo không gian của thân máy Sony thế hệ mới.
3. **Ranh giới miền màu sRGB vs RAW tuyến tính (`VERIFIED`):** Cả 4 tệp `.cube` Phase 9 đều được thiết kế cho **encoded sRGB (`IEC 61966-2-1`, dải `[0, 1]`)**. Áp trực tiếp lên dữ liệu RAW tuyến tính chưa develop sẽ làm sai lệch hoàn toàn đường tone và sắc da.
4. **Giới hạn tập dữ liệu ổ `G:` & không suy diễn ống kính chéo cảnh (`VERIFIED`):**
   - Trên `281` ARW ILCE-7C quét trên ổ `G:`, `279/281` (`99,3%`) dùng `CreativeStyle=Portrait` và `281/281` (`100%`) dùng `DRO=Auto`; tập kiểm định phản ánh đúng thực tế đó (`27× Portrait / 1× Standard / 28× DRO=Auto`).
   - `KHÁCH/07-12-2026` là thư mục duy nhất trên ổ `G:` có ống `Viltrox 85mm F2.0 FE` (đã tách 2 phiên độc lập cách nhau `>90` phút giữa tuning & validation). Do ổ `G:` **không có cặp ảnh thẻ màu cùng tripod/nguồn sáng** giữa Tamron 28–75mm G2 và Viltrox 85mm, dự án **KHÔNG đưa ra bất kỳ kết luận chênh lệch ám màu ống kính chéo cảnh nào**.
5. **Giới hạn `ISP-sim`:** Mọi chỉ số `ISP-sim` trong Phase 9 là mô phỏng ngoại tuyến dựa trên `bionz_core::oracle` (`a7c_203`, `HARDWARE UNVERIFIED`), không thay thế ảnh chụp từ phần cứng BIONZ X thật.

---

## 6. Điều kiện mở lại Firmware Engineering (Section 14)

Nhánh **Firmware Engineering giữ trạng thái `FROZEN`** cho tới khi xuất hiện đầy đủ căn cứ mới đối với **6 điều kiện kỹ thuật – pháp lý** sau (căn cứ từ `ISP_SYNC_FEASIBILITY.md` và `FW200_FEASIBILITY.md`):

1. **Dữ liệu firmware sạch cho target thực tế:** Có đủ 7 nhóm dữ liệu `ILCE-7C FW 2.00` (`39119_05.2021111501`: `av-cam.bin`, dump RAM LIRO `pmemsave`, `libObj.so` sạch `ac07a5df...`, cặp `ORIL`, 8 PA LIRO, `stock_a7c_200.rs`, `reference_layout`) **hoặc** có thân máy test tách biệt chạy FW `2.03` khớp map `a7c_203`.
2. **Xác minh biến thể phần cứng & chống dịch PA:** Xác nhận rõ `model_code` (`0032852226` vs `0032852231`), loại trừ dịch chuyển PA (`PA shift`) theo bản xuất xưởng và tính đến sai lệch bảng hiệu chuẩn `COLOR_A0` từng thân máy (Issue `#1310`).
3. **Cơ chế đồng bộ ISP Still tin cậy:** Xác minh được tín hiệu đồng bộ cho nhánh chụp ảnh tĩnh (`SetDevelopParam`) tránh xé hình/lỗi bus `WARMBOOT`/`ERR 22` để có căn cứ xem xét mở `isp_sync_gate`.
4. **Xác minh khôi phục trước tắt nguồn `H01`:** Chứng minh thực tế mã phím `KEY_POWER_OFF`, đầy đủ `event_push_orig_bytes`/`resume_va`, và đường flush `Backup.bin`/`.bak` unit `0x30001` trên đúng firmware mục tiêu.
5. **Thân máy thử nghiệm tách biệt & kiểm thử phần cứng Still:** Có thân máy `ILCE-7C` test riêng biệt *(tuyệt đối không dùng máy chụp khách chính)* kèm bằng chứng phần cứng thật cho Live View ↔ JPEG, toàn vẹn `ARW`, chụp liên tiếp (burst) và bật/tắt/chuyển look lặp lại.
6. **Sạch bản quyền thương mại 100%:** Mọi mã nguồn/bảng dữ liệu sử dụng phải thuộc chuẩn **MIT / Clean-Room** (tuyệt đối không dính mã/nhị phân `PolyForm NC 1.0.0` hoặc GPL thiếu mã nguồn).

> [!WARNING]
> **Nguyên tắc mở lại bắt buộc:** Sự xuất hiện của **1 bằng chứng mới** (ví dụ upstream công bố cập nhật cho một thân máy) **chỉ cho phép mở phiên đánh giá lại (Re-evaluation)**, tuyệt đối **KHÔNG tự động chuyển trạng thái thành `GO`** cho máy ảnh thật.

---

## 7. Tài liệu liên kết & Bước thực hiện ngay

- **Kiểm định chi tiết Holdout `V01–V14`:** [COLOR_VALIDATION_REPORT.md](COLOR_VALIDATION_REPORT.md)
- **Hướng dẫn thực chiến Lightroom Classic + Photoshop + Stock Sony:** [COLOR_WORKFLOW_GUIDE.md](COLOR_WORKFLOW_GUIDE.md)
- **Công thức Picture Profile / Creative Style nguyên bản trên máy:** [STOCK_COLOR_RECIPES.md](STOCK_COLOR_RECIPES.md)
- **Thư viện nghiệm thu tương tác cục bộ (0 CDN):** mở trực tiếp `work/phase9-preview/index.html` trên trình duyệt (A/B slider, Blind Comparison, 1:1 crop, Strength `50/75/100%`).
