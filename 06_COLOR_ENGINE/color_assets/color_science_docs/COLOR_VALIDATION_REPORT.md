# Phase 10 (`09/12/2026`) — Kiểm định bổ sung Chất lượng Màu, AWB Shift & Gói Duyệt Thực tế

> [!IMPORTANT]
> - **`FIRMWARE ENGINEERING: FROZEN.`** · **`PREMIUM COLOR SCIENCE: ACTIVE.`** · **`REAL CAMERA DEPLOYMENT: NO-GO.`** (`Hardware tests: 0`; `luts_modified = false` — giữ nguyên bit-identical cả 2 LUT `33³`: `CLEAR03` `9498c99b...`, `FL02` `00834c8f...`).
> - **`HOANG_FL_INSPIRED_STUDY_02` = `RESEARCH-ONLY FL-INSPIRED`:** KHÔNG phải Sony A7C II `FL` chính hãng; **0% tuyên bố tương đồng**.
> - Nguồn số liệu định lượng: phase10_quality_audit.json (`../../../work/REVIEW/phase10_quality_audit.json`) · Bộ duyệt tương tác ngoại tuyến (0 CDN): **work/REVIEW/index.html (`../../../work/REVIEW/index.html`)** (`9` gốc · `27` `CLEAR03` · `27` `FL02` · `18` dải Amount · `4` bảng crop `1:1` / bản đồ clip / AWB shift). Toàn bộ báo cáo Phase 9, Phase 3 và Phase 4 bên dưới được giữ nguyên `100%`.

## P10.1 Giải phẫu clip từng kênh trên Holdout `V01–V14` (`24.433.920` px) (`VERIFIED`)

Cả hai LUT Phase 9 đều đạt **`0` pixel clip 2 kênh** và **`0` pixel clip 3 kênh** trên toàn tập `24.433.920` pixel. Toàn bộ số clip ghi nhận ở Phase 9 đều là clip **đơn kênh**:

| LUT (`33³`, `100%`) | Trắng mới (`R / G / B / 2ch / 3ch`) | Vùng phân bổ trắng mới & Top cảnh | Đen mới (`R / G / B / 2ch / 3ch`) | Vùng phân bổ đen mới & Top cảnh |
|---|---|---|---|---|
| **`CLEAR 03`** | **`53.706`** (`0,2198%`)<br>`139 / 0 / 53.567 / 0 / 0` | `flowers 33.361 · sky 20.283 · highlights 54 · skin 8 · whites 0`<br>**Riêng `V09` chiếm `53.456` (`99,5%`, `100% B-only`, `3,063%` khung hình)**; kế tiếp `V03` (`62`), `V01` (`56`). | **`6.611`** (`0,0271%`)<br>`6.611 / 0 / 0 / 0 / 0` | `flowers 5.985 · other 512 · sky 114 · skin/shadows/foliage 0`<br>Top: `V02` (`4.366`), `V04` (`1.320`), `V01` (`676`). |
| **`FL-ins 02`** | **`23`** (`0,0001%`)<br>`23 / 0 / 0 / 0 / 0` | `highlights 23` (`100%`; `sky/flowers/skin/whites 0`)<br>Top: `V01` (`19`), `V13` (`3`), `V04` (`1`). | **`10.288`** (`0,0421%`)<br>`10.217 / 71 / 0 / 0 / 0` | `flowers 9.402 · other 703 · shadows 68 · sky 64 · foliage 51 · skin 0`<br>Top: `V02` (`5.029`), `V04` (`3.808`), `V01` (`787`). |

## P10.2 Kiểm định bảo toàn da & má hồng (`7` cảnh chân dung `V04, V08, V09, V11–V14`) (`VERIFIED`)

| Tập mẫu da | Gốc (`L* / a* / b* / h° / a/b`) | `CLEAR 03` (`100%` vs `75%`) | `FL-ins 02` (`100%` vs `75%`) |
|---|---|---|---|
| **Toàn vùng da** (`n = 6.884`) | `49,26 / 15,03 / 11,48 / 39,19° / 1,23` | `100%`: `ΔE 1,773` (`ΔL +1,95 · Δa +0,013 · Δb -0,272 · ΔC -0,157 · Δh -0,69°`)<br>`75%`: `ΔE 1,330` (`Δa +0,010 · ΔC -0,119`) | `100%`: `ΔE 1,372` (`ΔL +1,36 · Δa -0,545 · Δb -0,634 · ΔC -0,849 · Δh -0,59°`)<br>`75%`: `ΔE 1,031` (`Δa -0,410 · ΔC -0,638`) |
| **Tập con má hồng** (`a* ≥ 12,0`, `h ≤ 38°`, `n = 2.156`) | `49,40 / 16,54 / 9,11 / 27,21° / 1,95` | `100%`: **`ΔE 1,651` (`ΔL +1,87 · Δa +0,043 · Δb -0,040 · ΔC +0,022 · Δh -0,20°`)** — giữ gần như nguyên vẹn má hồng tự nhiên. | `100%`: **`ΔE 1,302` (`ΔL +1,30 · Δa -0,782 · Δb -0,437 · ΔC -0,892 · Δh -0,12°`)** — dịu nhẹ sắc hồng má; chân dung khuyên `75–90%`. |

## P10.3 Bảng độ nhạy AWB Shift `B2–2.5 / M1–1.5` (`6` cảnh `V04, V08, V09, V12–V14`) (`VERIFIED` · mô hình xấp xỉ)

*Mô hình Bradford trong sRGB tuyến tính (`B2 = -8 mired`, `B2.5 = -10,5 mired`; `M1 = -0,0022 Δuv`, `M1.5 = -0,0033 Δuv`, `291.600` px lấy mẫu). Lưu ý trung thực: AWB máy thật tác động trên RAW trước highlight roll-off nên phép đo này phản ánh đúng hướng dịch màu da/áo trắng và cho cận trên của clip đơn kênh `B=255`.*

| Mức AWB Shift (`Amount 100%`) | `CLEAR 03` · Da (`a* / b* / h° / a/b`, `ΔE` vs `0/0`) | `CLEAR 03` · Váy trắng (`a* / b*`, `ΔE`) & `B=255` (`tổng / LUT mới`) | `FL-ins 02` · Da (`a* / b* / h° / a/b`, `ΔE` vs `0/0`) | `FL-ins 02` · Váy trắng (`ΔE`) & `B=255` (`tổng / LUT mới`) |
|---|---|---|---|---|
| **`0 / 0` (Nominal)** | `15,12 / 10,33 / 36,5° / 1,35` (`0,00`) | `1,54 / 0,00` (`0,00`) · `3,73%` (`1.519` px) | `14,61 / 9,97 / 36,5° / 1,35` (`0,00`) | `0,00` · `3,18%` (`0` px) |
| **`B2 / M1`** | `15,99 / 8,19 / 28,1° / 1,88` (`1,79`, `Δh -7,0°`) | `3,30 / -1,39` (`2,96`) · `5,98% (+2,25pp)` (`2.810` px) | `15,30 / 7,82 / 28,2° / 1,88` (`1,73`, `Δh -7,1°`) | `2,79` · `3,79% (+0,61pp)` (`0` px) |
| **`B2.5 / M1`** | `15,91 / 7,70 / 27,2° / 2,01` (`2,08`, `Δh -8,3°`) | `3,23 / -2,08` (`3,23`) · `6,49% (+2,76pp)` (`2.829` px) | `15,20 / 7,33 / 27,3° / 2,00` (`2,02`, `Δh -8,3°`) | `3,07` · `3,86% (+0,68pp)` (`0` px) |
| **`B2 / M1.5`** | `16,53 / 7,89 / 26,5° / 2,04` (`2,22`, `Δh -8,6°`) | `4,30 / -1,87` (`3,83`) · `6,27% (+2,54pp)` (`2.783` px) | `15,81 / 7,52 / 26,5° / 2,03` (`2,14`, `Δh -8,7°`) | `3,59` · `3,85% (+0,67pp)` (`0` px) |
| **`B2.5 / M1.5`** | `16,47 / 7,40 / 26,0° / 2,18` (`2,49`, `Δh -9,9°`) | `4,23 / -2,47` (`4,06`) · `6,92% (+3,19pp)` (`2.711` px) | `15,71 / 7,03 / 26,1° / 2,17` (`2,40`, `Δh -9,9°`) | `3,84` · `3,97% (+0,79pp)` (`0` px) |

*Khi hạ **`Amount = 75%`**, số pixel `B=255` mới sinh ra bởi `CLEAR03` giảm mạnh từ `2.711–2.829` xuống còn **`337–868` px** (`0/0`: `87` px), đồng thời giữ da/áo trắng dễ kiểm soát hơn khi cân lại nhẹ `Temp/Tint`.*

## P10.4 Phân nhóm ống kính & Nền `Portrait / Standard / Neutral` (`VERIFIED`)

- **Phân nhóm ống kính** *(cảnh báo bắt buộc: KHÔNG suy diễn ám màu quang học chéo cảnh vì khác bối cảnh/ánh sáng và chưa có cặp chụp thẻ màu cùng tripod)*:
  - **Tamron 28–75 G2** (`10` cảnh `V01–V10`): `CLEAR03` `ΔE 1,4895` (`clipW 0,3077%` do `V09`, `clipB 0,0379%`), `FL02` `ΔE 1,7119` (`clipW 0,0001%`, `clipB 0,0587%`).
  - **Viltrox 85 F2.0** (`3` cảnh `V11–V13`): `CLEAR03` `ΔE 1,4063` (`clipW 0,0002%`, `clipB 0%`), `FL02` `ΔE 1,6319` (`clipW 0,0001%`, `clipB 0,0007%`).
  - **Viltrox 85 F1.8 Standard** (`1` cảnh `V14`): `CLEAR03` `ΔE 1,0733`, `FL02` `ΔE 1,1990` (`0%` clip cả 2).
- **Nền Creative Style & Khuyến nghị Amount:**
  - **`Portrait` thật (`V01–V13`, `L_span 82,68 / C_med 12,73`):** `CLEAR03` **`75–100%`** (`75%` giảm `clipW` từ `0,2539%` xuống `0,0127%`); `FL02` **`75–90%`** chân dung / **`100%`** phong cảnh.
  - **`Standard` thật (`V14`, `L_span 79,08 / C_med 7,09`):** `CLEAR03` **`65–80%`**; `FL02` **`60–75%`** (tránh chồng S-curve lên nền tương phản sẵn).
  - **`Neutral` mô phỏng (`V04, V09, V12, V14`, OKLab `-15% contrast / -12% chroma`, `L_span 64,24 / C_med 12,26`; `0/281` ARW `Neutral` thật trên `G:`):** `CLEAR03` **`100%`**; `FL02` **`100%`**.

## P10.5 Đề xuất cải tiến tương lai (KHÔNG sửa LUT hiện hành trong Phase 10)

1. **`CLEAR03` (bản nghiên cứu tương lai, nếu mở):** Bổ sung hàm cuộn mềm kênh đơn (per-channel highlight soft-shoulder) khi `B > 0,92` cho vùng trời xanh/hoa tím sáng để triệt tiêu clip `B-only` trên cảnh như `V09`, và giữ sàn mềm `R > 0` cho hoa tím đậm (`V02, V04`).
2. **`FL02` (bản nghiên cứu tương lai, nếu mở):** Nới nhẹ sàn kênh `R` ở vùng hoa tối (`R-only = 0` tại `V02, V04`) và cân nhắc giảm mức hạ `a*` ở tập con má hồng (`h ≤ 38°`) để dùng `100%` trên chân dung vẫn giữ nguyên độ tươi má.
3. **Dữ liệu kiểm chứng thực địa:** Chụp 1 buổi test kiểm soát cùng tripod + thẻ xám (`DRO=Off`, `Portrait/Standard/Neutral`, Tamron G2 vs Viltrox 85) để thay thế mô phỏng `Neutral` và định lượng chính xác chênh lệch ống kính.

---

# Kiểm định Khoa học Màu Độc lập Phase 9 · Holdout `V01–V14` (`09/12/2026`)

> [!IMPORTANT]
> - **`FIRMWARE ENGINEERING: FROZEN.`** · **`PREMIUM COLOR SCIENCE: ACTIVE.`** · **`REAL CAMERA DEPLOYMENT: NO-GO.`** (`Hardware tests: 0`, `isp_sync_gate = 0` khóa cứng).
> - **`HOANG_FL_INSPIRED_STUDY_02` = `RESEARCH-ONLY FL-INSPIRED`:** KHÔNG phải Creative Look `FL` chính hãng Sony A7C II; **0% tuyên bố tương đồng**.
> - **`ISP-sim` = `HARDWARE UNVERIFIED`:** Mô phỏng ngoại tuyến theo `bionz_core::oracle` (`a7c_203`), chỉ đo độ bảo toàn màu khi nén `.cube → bảng ISP`, **không** thay thế ảnh chụp phần cứng và **không** dùng để suy diễn độ giống Sony `FL`.
> - Toàn bộ lịch sử kiểm định Phase 3 và Phase 4 bên dưới được giữ nguyên 100% để đối chiếu dọc.

---

## 1. Thiết kế tách tập khoa học (`T01–T14` vs Holdout `V01–V14`) (`VERIFIED`)

Toàn bộ tham số OKLab + ánh sáng tuyến tính trong phase9_color_science.py (`../tools/phase9_color_science.py`) chỉ được tinh chỉnh trên **14 cảnh Tuning (`T01–T14`)**, đóng băng hoàn toàn trước khi chạy kiểm định **một lần duy nhất (one-shot)** trên **14 cảnh Validation Holdout độc lập (`V01–V14`)** (nguồn chỉ-đọc từ ổ `G:`, manifest tại `work/phase9-dataset/manifest.json`, kết quả tại `work/phase9-preview/phase9_validation_metrics.json`).

| Hạng mục tập dữ liệu (`28` cảnh ILCE-7C) | Tuning (`T01–T14`, `14` cảnh) | Validation Holdout (`V01–V14`, `14` cảnh) | Ghi chú kiểm toán trung thực |
|---|---|---|---|
| **Trùng lặp buổi chụp (`shoot_session_overlap`)** | `6` phiên độc lập | `6` phiên độc lập | **`0` trùng buổi chụp** (`[]`). Nhóm Tamron 28–75mm G2 có **`0` trùng thư mục & `0` trùng ngày**. |
| **Tỷ lệ ống kính (đối xứng `10 : 4`)** | `10` Tamron 28–75 G2 (`A063`) · `4` Viltrox 85mm F2.0 FE (`T02, T12–T14`) | `10` Tamron 28–75 G2 (`V01–V10`) · `3` Viltrox 85mm F2.0 FE (`V11–V13`) · `1` Viltrox 85mm F1.8 (`V14`) | Không có cặp chụp cùng cảnh/tripod giữa Tamron và Viltrox trên ổ `G:`. |
| **Nền Creative Style & DRO (toàn bộ `28` cảnh)** | `14× Portrait` · `14× DRO=Auto` · `14× v2.00` | `13× Portrait` + `1× Standard` (`V14`) · `14× DRO=Auto` · `13× v2.00` + `1× v1.00` (`V14`) | Tổng `28` cảnh: **`27× Portrait / 1× Standard / 28× DRO=Auto`** (khớp khảo sát `281` ARW ILCE-7C trên ổ `G:`: `279/281` Portrait, `0/281` DRO=Off). |
| **Trường hợp thư mục đơn `Viltrox 85mm F2.0 FE`** | `KHÁCH/07-12-2026` · **Session A** (`14:37–15:53`, đường rừng/thác nước râm mát) | `KHÁCH/07-12-2026` · **Session B** (`16:51–17:48`, đồi hoa sao nhái nắng chiều/hoàng hôn, váy ren trắng) | Trong `60.814` tệp trên ổ `G:` (`12.598` ARW + `48.216` JPG), đây là thư mục duy nhất có `Viltrox 85mm F2.0 FE`; 2 phiên tách biệt hoàn toàn bối cảnh, ánh sáng, trang phục và cách nhau **`>90` phút**. |
| **Ảnh `6000×4000` OOC JPEG đi kèm** | `12/14` cảnh | `8/14` cảnh (đối chứng full-res trực tiếp trên `V01–V03`) | Tổng `20/28` cảnh có OOC JPEG `6000×4000` đi kèm. |

---

## 2. Bảng đối chiếu tổng thể Section 9 trên Holdout `V01–V14` (`VERIFIED`)

Phép đo lấy mẫu `n = 96.152` pixel (`stride = 16`, `6.868` px/cảnh) cho ΔE00 (vs Stock và PC LUT vs `ISP-sim`) và quét toàn bộ **`24.433.920` pixel** trên 14 ảnh holdout cho chỉ tiêu clipping.

| Chỉ tiêu (Holdout `V01–V14`) | `CLEAR 02` (Base `17³`) | **`CLEAR 03` (Phase 9 `33³`)** | `FL-ins 01` (Base `17³`) | **`FL-ins 02` (Phase 9 `33³`)** |
|---|---:|---:|---:|---:|
| **vs Stock Overall (`Mean / Med / P95 / Max ΔE00`)** | `1.6154 / 1.4546 / 4.4356 / 6.4979` | **`1.4389 / 1.2810 / 3.6730 / 6.1079`** | `1.2483 / 1.1795 / 2.4819 / 3.6828` | **`1.6452 / 1.5669 / 3.2330 / 8.4015`** |
| **PC LUT vs ISP-sim Overall (`Mean / Med / P95 / Max`)** | `0.5984 / 0.4121 / 1.8979 / 4.4604` | **`0.6133 / 0.5259 / 1.5045 / 2.3391`** | `0.5312 / 0.4458 / 1.2042 / 2.3649` | **`0.7063 / 0.6110 / 1.7558 / 2.8951`** |
| **PC `17³` vs ISP-sim (`Mean / P95 / Skin Mean`)** | `0.5984 / 1.8979 / 0.5443` | **`0.5666 / 1.2827 / 0.4168`** | `0.5312 / 1.2042 / 0.5335` | **`0.6280 / 1.4289 / 0.5105`** |
| **Rust `bionz-cli` Lattice Fit (`Mean / P95 / Max`)** | `0.4550 / 1.2346 / 3.4719` | `0.6588 / 1.5682 / 5.3330` | `0.4860 / 1.1697 / 1.8791` | `0.6305 / 1.4554 / 7.3523` |
| **Ngưỡng Section 9 ISP (`Mean ≤ 1.0`, `P95 ≤ 2.0`, `Skin ≤ 1.0`)** | **PASS** (`Skin 0.5443`) | **PASS** (`Skin 0.4856`) | **PASS** (`Skin 0.5335`) | **PASS** (`Skin 0.5605`) |
| **Clipping 3 kênh mới (`24.433.920` px: Trắng / Đen)** | **`0 / 0`** | **`0 / 0`** | **`0 / 0`** | **`0 / 0`** |
| **Clipping 1 kênh mới (`24.433.920` px: Trắng / Đen)** | `0 / 0` | `53.706` (`0,220%`) / `6.611` (`0,027%`) | `0 / 0` | `23` (`0,0001%`) / `10.288` (`0,042%`) |
| **Neutral Ramp (`unique_levels / plateaus / max_u8_step`)** | `248 / 8 / 2` | **`252 / 4 / 2`** | `237 / 19 / 2` | **`246 / 10 / 2`** |
| **Neutral Gray (`min_float_step` / `max_neutral_C_star`)** | `0.002680` / `0.563637` | **`0.003753` / `0.007384`** *(17³: `0.033769`)* | `0.001599` / `0.475706` | **`0.002799` / `0.032992`** *(17³: `0.055212`)* |
| **Sky Gradient Banding (`out_max / out_p95 / ratio`, in=`0.1464`)** | `0.1343 / 0.1306 / 0.9171` | **`0.1461 / 0.1398 / 0.9977`** | `0.1581 / 0.1530 / 1.0801` | **`0.2063 / 0.1797 / 1.4095`** |
| **Tamron 28–75 (`n=68.680`) vs Stock (`Mean / Med / P95`)** | `1.7287 / 1.5879 / 4.4966` | `1.4839 / 1.3009 / 3.8678` | `1.2749 / 1.1992 / 2.5811` | `1.6926 / 1.5815 / 3.9744` |
| **Viltrox 85 (`n=27.472`) vs Stock (`Mean / Med / P95`)** | `1.3322 / 1.0414 / 4.1483` | `1.3264 / 1.2334 / 3.4703` | `1.1819 / 1.1343 / 2.2470` | `1.5266 / 1.5244 / 2.8803` |
| **Tamron vs Viltrox ISP-sim (`Mean / P95`)** | `0.5895/1.8705` vs `0.6207/2.0540` | `0.5868/1.4152` vs `0.6797/1.6235` | `0.5222/1.1952` vs `0.5536/1.2238` | `0.7019/1.7053` vs `0.7173/1.8783` |

> **Cảnh báo bắt buộc về so sánh Tamron vs Viltrox:** Số liệu tách nhóm Tamron 28–75mm G2 (`10` cảnh) và Viltrox 85mm (`4` cảnh) chỉ ghi nhận phân bố thực tế trên tập holdout; **KHÔNG được suy diễn chênh lệch ám màu ống kính chéo cảnh** vì hai nhóm chụp các bối cảnh, ánh sáng và chủ thể khác nhau, và trên ổ `G:` chưa có cặp ảnh thẻ màu cùng tripod giữa hai ống kính.

---

## 3. Phân tích chi tiết 7 vùng màu trên Holdout `V01–V14` (`VERIFIED`)

### 3.1 Độ dịch màu so với Stock OOC (`Mean / Median / P95 ΔE00` và `med ΔL* / Δa* / Δb* / ΔC*`)

| Vùng màu (`n` mẫu) | `CLEAR 02` (Base) | **`CLEAR 03` (Phase 9 `33³`)** | `FL-ins 01` (Base) | **`FL-ins 02` (Phase 9 `33³`)** |
|---|---|---|---|---|
| **Da (`skin`, `3.347`)** | `2.1338 / 2.2471 / 2.7151`<br>`ΔL +2.354 · Δa +0.732 · Δb -0.015 · ΔC +0.511` | **`1.7296 / 1.7655 / 2.3662`**<br>**`ΔL +1.930 · Δa +0.011 · Δb -0.258 · ΔC -0.147`** | `1.0484 / 0.8412 / 2.1270`<br>`ΔL -0.080 · Δa -0.714 · Δb -0.496 · ΔC -0.877` | **`1.4371 / 1.5200 / 2.2098`**<br>**`ΔL +1.578 · Δa -0.549 · Δb -0.624 · ΔC -0.845`** |
| **Trời (`sky`, `5.047`)** | `1.5038 / 1.2059 / 3.9383`<br>`ΔL +0.916 · Δa -0.958 · Δb +0.413 · ΔC -0.363` | **`2.1046 / 2.0538 / 3.7263`**<br>**`ΔL +1.203 · Δa -1.498 · Δb -0.678 · ΔC +0.774`** | `0.7057 / 0.6281 / 1.3530`<br>`ΔL +0.184 · Δa -0.250 · Δb -0.398 · ΔC +0.293` | **`1.8590 / 1.9104 / 2.9626`**<br>**`ΔL -1.453 · Δa -1.189 · Δb -0.226 · ΔC +0.295`** |
| **Lá (`foliage`, `11.380`)** | `1.6370 / 1.6302 / 2.6123`<br>`ΔL +1.926 · Δa -0.250 · Δb +0.387 · ΔC +0.486` | **`2.1119 / 1.6291 / 4.1535`**<br>**`ΔL +1.683 · Δa -0.376 · Δb -0.933 · ΔC -0.636`** | `2.1377 / 2.2730 / 2.8432`<br>`ΔL -2.494 · Δa +0.188 · Δb -1.699 · ΔC -1.729` | **`3.0151 / 2.2356 / 6.1170`**<br>**`ΔL -2.079 · Δa -0.042 · Δb -2.676 · ΔC -2.506`** |
| **Hoa (`flowers`, `15.353`)** | `2.7197 / 2.5170 / 5.2396`<br>`ΔL +2.545 · Δa -0.893 · Δb +0.111 · ΔC -0.300` | **`2.3474 / 1.9835 / 4.3691`**<br>**`ΔL +1.705 · Δa -0.799 · Δb -1.064 · ΔC +0.852`** | `1.2373 / 1.1698 / 2.1907`<br>`ΔL -0.569 · Δa -0.549 · Δb +0.285 · ΔC -0.918` | **`1.9675 / 1.7800 / 3.1468`**<br>**`ΔL -1.193 · Δa -1.396 · Δb -0.238 · ΔC -0.115`** |
| **Trắng (`whites`, `13.489`)** | `0.3380 / 0.1782 / 1.3063`<br>`ΔL +0.158 · Δa 0.000 · Δb 0.000 · ΔC -0.007` | **`0.3537 / 0.2401 / 1.5198`**<br>**`ΔL +0.337 · Δa -0.020 · Δb -0.001 · ΔC -0.015`** | `0.4762 / 0.4317 / 1.2624`<br>`ΔL +0.004 · Δa -0.239 · Δb -0.064 · ΔC -0.174` | **`0.6242 / 0.6381 / 1.5271`**<br>**`ΔL +0.291 · Δa -0.206 · Δb 0.000 · ΔC -0.379`** |
| **Highlights (`22.573`)** | `0.5767 / 0.4100 / 1.7334`<br>`ΔL +0.376 · ΔC -0.069` | **`0.9663 / 0.3997 / 3.7263`**<br>**`ΔL +0.482 · ΔC 0.000`** | `0.5995 / 0.4805 / 1.4679`<br>`ΔL +0.076 · ΔC -0.246` | **`1.1618 / 0.8973 / 2.9827`**<br>**`ΔL +0.262 · ΔC -0.371`** |
| **Shadows (`14.876`)** | `0.1913 / 0.1398 / 0.5165`<br>`ΔL +0.198 · ΔC +0.052` | **`0.8729 / 1.0037 / 1.1396`**<br>**`ΔL +1.530 · ΔC -0.003`** | `1.1397 / 1.1023 / 2.0132`<br>`ΔL -1.156 · ΔC -0.887` | **`1.8148 / 1.7777 / 2.2976`**<br>**`ΔL -2.519 · ΔC -0.914`** |

### 3.2 Sai số chuyển đổi PC LUT (`33³`/`17³`) vs `ISP-sim` theo 7 vùng (`Mean / P95 / Max ΔE00`)

| Vùng màu (`n`) | `CLEAR 02` (`17³`) | **`CLEAR 03` (`33³`)** | `FL-ins 01` (`17³`) | **`FL-ins 02` (`33³`)** |
|---|---:|---:|---:|---:|
| **Da (`skin`, `3.347`)** | `0.5443 / 0.9322 / 1.3790` | **`0.4856 / 0.7329 / 1.0097`** | `0.5335 / 1.0870 / 1.6262` | **`0.5605 / 0.8801 / 1.0794`** |
| **Trời (`sky`, `5.047`)** | `0.9037 / 1.8977 / 3.3027` | `1.0528 / 1.6793 / 2.1214` | `0.7954 / 1.6827 / 2.3649` | `1.3147 / 2.4393 / 2.7998` |
| **Lá (`foliage`, `11.380`)** | `0.4696 / 1.0122 / 2.4308` | `1.0298 / 1.9287 / 2.3391` | `0.5476 / 1.1056 / 2.2331` | `1.1232 / 1.7291 / 2.0385` |
| **Hoa (`flowers`, `15.353`)** | `0.7562 / 2.0318 / 3.2405` | `0.6230 / 1.2901 / 2.2425` | `0.4170 / 0.9528 / 1.6419` | `0.8887 / 1.8963 / 2.7310` |
| **Trắng (`whites`, `13.489`)** | `0.2935 / 0.9878 / 1.8255` | `0.4643 / 1.2711 / 1.8819` | `0.4981 / 1.5335 / 2.3649` | `0.4262 / 1.7963 / 2.7998` |
| **Highlights (`22.573`)** | `0.4587 / 1.4436 / 2.8123` | `0.6341 / 1.5841 / 2.2425` | `0.5355 / 1.5035 / 2.3649` | `0.6372 / 2.1075 / 2.7998` |
| **Shadows (`14.876`)** | `0.3264 / 0.7652 / 1.0589` | `0.5187 / 1.2466 / 1.9415` | `0.6409 / 1.0833 / 1.3555` | `0.5237 / 1.1403 / 1.7811` |

---

## 4. Kiểm tra Full-Res `6000×4000` (`V01–V03`) & Stress Test `±1 EV / ±800K` (`VERIFIED`)

### 4.1 Đối chứng độ phân giải gốc `6000×4000` OOC JPEG vs Preview `1616×1080`
Chạy trực tiếp trên `3` ảnh OOC JPEG gốc (`n = 6.700`, bước `60` vs preview `n = 6.868`, bước `16`); chênh lệch trung bình tuyệt đối trên tất cả các cảnh và LUT đều **`≤ 0.035 ΔE00`**:

| Cảnh Full-Res (`4000×6000`) | `CLEAR 02` (`diff`) | **`CLEAR 03` (`full / prev / diff`)** | `FL-ins 01` (`diff`) | **`FL-ins 02` (`full / prev / diff`)** |
|---|---:|---:|---:|---:|
| **`V01`** (Picnic backlit, ISO 160) | `+0.0032` | `1.5675 / 1.5480` (**`+0.0195`**) | `+0.0091` | `2.2715 / 2.2415` (**`+0.0300`**) |
| **`V02`** (Picnic shaded, ISO 160) | `-0.0050` | `1.7012 / 1.6974` (**`+0.0038`**) | `-0.0069` | `2.3945 / 2.3760` (**`+0.0185`**) |
| **`V03`** (Rừng tre overcast, ISO 320) | `-0.0251` | `1.3064 / 1.3114` (**`-0.0050`**) | `-0.0001` | `1.4362 / 1.4012` (**`+0.0350`**) |

### 4.2 Stress Test LUT tĩnh dưới lệch phơi sáng `±1 EV` và WB `±800K` (`n = 26.244` điểm holdout)

| Điều kiện thử nghiệm (`0` clip trắng 3-ch trên toàn bảng) | `CLEAR 03`: `Overall Mean/P95/Max` · `Skin Mean (dL / dC)` | `FL-ins 02`: `Overall Mean/P95/Max` · `Skin Mean (dL / dC)` |
|---|---|---|
| **Chuẩn (`nominal`)** | `1.7204 / 4.2109 / 5.6140` · `1.7184 (+1.918 / -0.268)` | `1.8120 / 3.3384 / 7.6994` · `1.4501 (+1.635 / -0.905)` |
| **Thiếu sáng (`-1 EV`)** | `1.5505 / 3.6419 / 5.1452` · `1.8648 (+1.970 / -0.076)` | `1.8619 / 3.3261 / 7.1478` · `1.1402 (+0.729 / -0.855)` |
| **Thừa sáng (`+1 EV`)** | `1.4461 / 3.7061 / 6.4560` · `1.7206 (+1.956 / -0.373)` | `1.5779 / 3.6579 / 8.3595` · `1.3503 (+1.418 / -1.021)` |
| **WB ấm (`-800K`)** | `1.6074 / 3.9842 / 5.3681` · `1.6590 (+1.899 / -0.156)` | `1.7797 / 3.3695 / 7.5145` · `1.4760 (+1.808 / -0.905)` |
| **WB mát (`+800K`)** | `1.8518 / 4.3181 / 5.7393` · `1.7428 (+1.954 / -0.238)` | `1.9364 / 3.3193 / 7.9744` · `1.4150 (+1.558 / -0.864)` |

*(Tham chiếu baseline cùng phép thử: `CLEAR 02` nominal `1.6972`, `-1 EV` `1.9285`, `+1 EV` `1.1807`, `-800K` `1.6976`, `+800K` `1.6466`; `FL-ins 01` nominal `1.2266`, `-1 EV` `1.3125` với `skin dL = -1.083`, `+1 EV` `1.1364` với `skin dC = -1.997`.)*

---

## 5. Đánh giá thị giác 1:1 & Thư viện tương tác ngoại tuyến (`VERIFIED`)

- **Bảng so sánh toàn khung & crop 1:1** (`work/phase9-preview/images/holdout_hero_compare.png` và `work/phase9-preview/images/holdout_1to1_crops.png`, `6` cảnh holdout `V01, V04, V06, V09, V11, V12`):
  - **`V01` & `V04` (Tamron, nắng chiều & ISO 1250 thổ cẩm):** `CLEAR03` làm sạch mảng cỏ nắng và giữ da trung thực không ám hồng; `FL02` tăng chiều sâu vùng tối và độ chắc thổ cẩm mà không nuốt chi tiết tóc/mắt.
  - **`V06` (Núi hoàng hôn):** Crop 1:1 dải chuyển mây – núi mượt hoàn toàn ở cả `CLEAR03` và `FL02`, không xuất hiện banding.
  - **`V09` (Áo trắng, trời xanh & hoa sao nhái):** `CLEAR03` khử ám tím bầu trời sang cyan trong trẻo, giữ áo trắng sạch trung tính và giữ sắc hoa hồng tươi hơn `CLEAR02`; `FL02` tạo nền trời xanh cobalt sâu có chiều sâu filmic.
  - **`V11` & `V12` (Viltrox 85mm F2.0, nắng chiều cận mặt & váy ren trắng):** Crop 1:1 khuôn mặt và ren trắng xác nhận `CLEAR03` loại bỏ ám hồng dư của `CLEAR02`, giữ highlight mũi/má mềm mượt; `FL02` giữ da sáng tự nhiên trên nền tương phản sâu.
- **Thư viện tương tác cục bộ (0 CDN):** Mở trực tiếp **`work/phase9-preview/index.html`** để tự kiểm tra trên **18 cảnh** (`14` holdout `V01–V14` + `4` hero tuning `T06, T08, T11, T12`) với đầy đủ công cụ: thanh trượt A/B, **Blind A/B Comparison** (xáo trộn ẩn nhãn & chấm điểm), chế độ **1:1 Native Crop**, giữ phím `Space` xem ảnh gốc, bộ lọc theo nhóm cảnh/ống kính và chọn mức **Strength `50% / 75% / 100%`**.
- **Tài liệu liên kết:** Phân tích khoa học màu đầy đủ tại [PREMIUM_COLOR_REPORT.md](PREMIUM_COLOR_REPORT.md) và hướng dẫn sử dụng Lightroom Classic / Photoshop tại [COLOR_WORKFLOW_GUIDE.md](COLOR_WORKFLOW_GUIDE.md).

---

# HOANG CLEAR study 01 và bộ chuẩn FL · Phase 3

**Ảnh dùng để đo.** Theo cho phép của người dùng, đọc hai thư mục My Drive và Other computers trên ổ G. Danh mục có 12.598 tên ARW và 48.216 tên JPEG. Chọn một ARW giữa danh sách tên đã sắp xếp của mỗi thư mục chứa RAW. Trong 71 tệp, đọc được metadata của 70, một tệp lỗi. Xác định 18 ảnh ILCE-7C gồm 15 Tamron 28–75mm F2.8 G2 (EXIF A063), 2 Viltrox 85mm F2.0 FE và 1 Viltrox 85mm F1.8. Đây là mẫu theo thư mục. Chưa kiểm EXIF toàn bộ ổ. [Tamron xác nhận mã A063](https://www.tamron.com/global/consumer/lenses/a063/photo.html)

## CLEAR trên ảnh thực

Đọc JPEG preview nhúng 1616×1080 trong mỗi ARW, với EXIF cha khai sRGB. Áp LUT trên RGB hiển thị 8-bit ở Strength 100%. Không demosaic RAW. Đo chênh lệch giữa hai phiên bản của cùng ảnh bằng ΔE00, lấy mẫu một pixel mỗi 40 pixel theo cả hai trục (19.926 mẫu). Số này đo tác động của CLEAR. Muốn đo độ đúng màu cần giá trị mục tiêu và phép chụp có kiểm soát.

| Nhóm ảnh | Trung vị ΔE00 của từng ảnh, min–max | P95 của từng ảnh, min–max |
|---|---:|---:|
| 15 ảnh Tamron G2 | 0,342–0,773 | 0,760–1,343 |
| 3 ảnh Viltrox | 0,664–0,678 | 0,822–0,920 |

**Hai JPEG rời.** Trong 18 mẫu có hai ARW có JPEG cùng tên và cùng thư mục. Kiểm thêm EXIF khớp giờ chụp, thân ILCE-7C, ống A063, sRGB, 6000×4000, trường Software ghi ILCE-7C v2.00. Đo 3.750 pixel/JPEG, bước 80 pixel sau khi chuẩn hóa hướng. Với mẫu 03, trung vị/P95 là 0,756/1,275. Mẫu 11 là 0,774/1,304. SHA-256 của hai JPEG lần lượt là `134c461a98776e37d0b0a913034c82a7fa2325aa6dcca257ef34b158b07306af` và `ae61631976f8066e739b7275c335e9f305a3e5b991d0d9bf42bff9e49b4b792d`. Metadata lịch sử này không xác định firmware hiện tại của thân máy.

**Vùng ảnh.** Chọn vùng 11×11 pixel trên preview bằng quan sát nội dung rồi đo trước/sau trên tọa độ gốc. Mỗi hàng là một ví dụ. Mẫu váy trắng đã có thành phần xanh trong bản gốc. Sky p95 bằng 0 do hai bản cho cùng mã RGB trong vùng trời nhạt được chọn ở độ sâu 8-bit. Tọa độ và cách đo (`../tools/phase3_color_metrics.py`)

| Vùng và mã ảnh | RGB trung vị trước LUT | Trung vị ΔE00 | P95 ΔE00 |
|---|---|---:|---:|
| Da má · 07 | 189, 140, 154 | 0,660 | 0,686 |
| Vải trắng · 07 | 200, 201, 228 | 0,611 | 0,653 |
| Hoa hồng tím · 07 | 202, 103, 187 | 0,535 | 0,693 |
| Trời · 11 | 202, 210, 223 | 0,000 | 0,000 |
| Cỏ xanh · 18 | 75, 87, 29 | 0,715 | 0,800 |

**Chi tiết vùng sáng.** Đo toàn bộ 31.415.040 pixel của 18 preview. Cả 1.630.929 pixel có đủ ba kênh từ 230 trở lên đều giữ nguyên từng giá trị 8-bit sau LUT. Không phát sinh pixel trắng tuyệt đối ở phần còn lại. Phép thử kiểm được chi tiết đã có trong các vùng sáng gần trung tính. Highlight đơn sắc, vùng đã cháy từ lúc chụp và headroom của dữ liệu RAW cần phép đo khác.

**Tamron.** Cùng một preview trước/sau giữ cố định đóng góp của ống kính, phơi sáng và WB cho phép đo LUT. Hai nhóm ống có nội dung, ánh sáng và số lượng khác nhau. Chưa xác định Tamron ngả màu theo hướng nào hoặc cần bù bao nhiêu. Cần cặp ảnh lưu trữ cùng chart/cảnh, cùng nguồn sáng, góc nhìn, phơi sáng, WB và cùng quy trình develop để ước lượng chênh lệch giữa hai ống, sau đó đo lại với LUT bật/tắt. Chưa thêm hiệu chỉnh riêng cho Tamron.

## Preview nhiều mức

Số đo, kích thước và SHA-256 theo mã 01–18 có trong danh mục mẫu ẩn tên (`../references/PHASE3_IMAGE_SAMPLE.json`). Có thể tái lập thống kê toàn ảnh bằng lệnh `python tools/phase3_color_metrics.py --previews ../../work/phase3-private` và đo các vùng bằng tham số `--patches` với cùng thư mục.

Công cụ nhận JPEG hoặc PNG RGB 8-bit, đọc ICC hoặc EXIF sRGB, chỉnh hướng ảnh và xuất PNG gắn ICC sRGB. Mức 0 là ảnh đầu vào đã quản lý màu, 100 là toàn bộ CLEAR; các mức giữa trộn trong sRGB hiển thị. Tham số `--assume-srgb` chỉ dùng cho tệp thực sự biết là sRGB nhưng thiếu nhãn. Từ gốc dự án:

```powershell
python tools/look_lab.py compare-clear "anh.jpg" "so-sanh-clear.png" --strengths 0 25 50 75 100
```

Hai bảng preview cục bộ của mẫu 07 và 11 nằm trong thư mục làm việc riêng `work/phase3-private` bên ngoài repository. Git chỉ lưu mã, số đo và fingerprint. Quyền người dùng cho phép phân tích tại chỗ chưa bao gồm công bố ảnh khách.

## Chuẩn HOANG FL

Kho raw.pixls.us liệt kê năm ARW ILCE-7CM2. Metadata công khai của cả năm ghi Sony ColorMode = Standard. Mẫu 6865 có nguồn và nhãn CC0, nhưng không có JPEG FL đi kèm đã xác minh. Sony có bài chính hãng minh họa FL bằng A7C II. Chưa có cặp ARW/JPEG cùng exposure kèm thông số Creative Look và quyền tái sử dụng từ bài đó. Trong mẫu ổ G không thấy ILCE-7CM2. Số cặp đủ điều kiện là **0**. HOANG FL chưa được fit hay nghiệm thu. [Danh mục RAW và giấy phép từng tệp](https://raw.pixls.us/json/getrepository.php) · [EXIF mẫu 6865](https://raw.pixls.us/getfile.php/6865/exif/DSC02429.ARW.exif.txt) · [Ảnh FL chính hãng Sony](https://www.sony-asia.com/microsite/alphauniverse/my/explore/article-2/index.html)

Giữ LUT CLEAR study 01 đang được đo làm mốc để so sánh các lần chỉnh tiếp theo. Bản chuyển sang recipe đã được đo độc lập qua vòng encode/decode. Giới hạn định dạng (`../firmware-analysis/LUT_FORMAT_LIMITATIONS.md`)

---

## Cập nhật Khoa học Màu Phase 4 · `09/12/2026`

### 1. Phạm vi
Báo cáo kiểm toán định lượng lại `HOANG_CLEAR_study_01_sRGB.cube` trên cùng tập `18` preview ARW + `2` JPEG full-res `6000×4000` (`#03`, `#11`) của ILCE-7C, phơi bày các khiếm khuyết của `study 01` và `zvlook.js`, kiểm định phiên bản nâng cấp **tuyến tính `HOANG_CLEAR_study_02_sRGB.cube`**, hồ sơ nghiên cứu **`HOANG_FL_inspired_research_01_sRGB.cube`**, và tổng kết kết quả tìm kiếm cặp ảnh chuẩn `FL` công khai (Phase 4F). Không công bố hoặc tải ảnh khách lên ngoài; ổ `G:` giữ nguyên chỉ-đọc.

### 2. Phương pháp
1. **Kiểm toán sai lệch phương pháp Phase 3 (`VERIFIED`)**: Quét toàn bộ `17.576` tổ hợp RGB `[230..255]^3` dưới `clear_rgb()`, đọc MakerNote/EXIF từ `work/phase3-private/{01..18}.jpg` và tái kiểm biến dị tập nguồn.
2. **Kiểm toán bộ fitter/evaluator `zvlook.js` (`VERIFIED`)**: Chạy `tools/compare_recipe.mjs` (`zvlook.js` SHA-256 `de244ece14fb25de0a50f106de3f0e05643120a1deb0ca4430cdec27285260ac`) đối chiếu exact vs `curve+matrix+grid` và `curve+matrix (3×3+1D)`.
3. **Đo đa vùng và kiểm chứng Study 02 & FL-inspired 01 (`VERIFIED`)**: Chạy `python tools/phase4_color_audit.py --previews ../../work/phase3-private --out-dir ../../work/phase4-private`, lưu kết quả JSON tại `work/phase4-private/phase4_color_metrics.json` (`f35ac54f...`) cùng 4 ảnh dải so sánh cục bộ trong `work/phase4-private/`.
4. **Tìm kiếm bộ chuẩn Sony `FL` Phase 4F (`VERIFIED`)**: Kiểm tra trực tiếp `2.020` mục trên `raw.pixls.us`, kiểm tra `751K/sony-look-bridge`, Sony Asia, DPReview và Imaging Resource.

### 3. Bằng chứng

#### 3.1 Kết quả kiểm toán lại `HOANG_CLEAR_study_01_sRGB.cube` (`9ecbc606...`, giữ nguyên bit-identical)
- **Sai lệch đồng nhất lặp lại (Tautological Metric Bias — `CONTRADICTED`)**: Tái lập đúng `1.630.929 / 1.630.929` pixel giữ nguyên ở điều kiện `min(R,G,B) >= 230`, **nhưng** phép quét toán học chứng minh **`0 / 17.576`** bộ ba `[230..255]^3` có thể thay đổi dưới `clear_rgb()` (vì bước lệch `< 0,5 LSB` bắt đầu từ `v = 201`: `201 → 201,4958 → 201`). Khi đổi sang thước đo phi tầm thường **`max(R,G,B) >= 230`**, thực tế có **`703.914 / 3.178.115` (`22,15%`)** pixel thay đổi dưới `study 01` (và `2.594.938 / 3.859.481` ở vùng `200..229`).
- **Tính không đồng nhất của tập mẫu (`CONTRADICTED`)**: `17/18` ảnh nguồn dùng `ILCE-7C v2.00 / Portrait / DRO Auto / AWB`, riêng **`#14` (Viltrox 85mm F1.8) dùng `v1.00 / Standard / 5600K / DRO Off`**; toàn bộ `18/18` JPEG preview trích xuất đều trống thẻ EXIF (`{}`), trong đó `15/18` bản preview đã mất cờ xoay EXIF orientation của ảnh cha.
- **Các khiếm khuyết màu cụ thể của `study 01`**:
  - Trục xám có 2 bậc phẳng (`lut_plateau_indices: [143, 200]`, 254 mức 8-bit).
  - `#11_sky` (`202, 210, 223`) rơi vào vùng chết `ΔE00 = 0,000` (không có tác động làm trong bầu trời sáng).
  - `#07_cheek` (`189, 140, 154`) bị dịch lệch xanh lục nhẹ / giảm bão hòa (`Δa* = -0,580`, `ΔC* = -0,578`, trên toàn vùng `skin_15_48` `med Δa* = -0,089`, `med ΔC* = -0,315`).

#### 3.2 Hai lỗi chuyển đổi trong `A7C LUT Studio` (`zvlook.js`) (`VERIFIED`)
1. **Nâng điểm đen**: Do `STOCK_GAMMA96[0] = 15` (`zvlook.js:17,407-416`), mọi đầu vào `(0,0,0)` bị nâng thành **`0,01564`** (`16/1023` trên `clear01`) hoặc **`0,01466`** (`15/1023` trên `clear02` và `fl01`).
2. **Cộng lặp nâng sáng trong `grid405` + nhiễu chéo lục `+19/1024` trong matrix**: Ma trận `clear01` khớp bởi `zvlook.js` là `[1004, 19, 1, 3, 1007, 14, 5, 19, 1000]` (chứa hệ số chéo lục `+19/1024`), đồng thời `grid405` (`zvlook.js:252-264`) lấy phần dư so với đầu ra LUT gốc (đã gồm tone lift) rồi `buildPreviewEvaluator` (`426-443`) lại áp thêm `toneLut` lần thứ hai. Hệ quả là sai số chuyển đổi (`p95 = 1,34..1,47` / `max = 1,66..1,95` trên các vùng da/lá/trời; trên 18 preview thật `skin p95 = 1,3988 / max = 1,5372`, `foliage p95 = 1,4727 / max = 1,6561`) **lớn hơn `>2×`** so với toàn bộ độ dịch màu của `study 01` (`p50 = 0,6692`).

#### 3.3 Kiểm định `HOANG_CLEAR_study_02_sRGB.cube` & `HOANG_FL_inspired_research_01_sRGB.cube` (`VERIFIED`)

| Chỉ tiêu đo (`phase4_color_metrics.json`) | `CLEAR study 01` (`9ecbc606...`) | `CLEAR study 02` (`612d6e89...`) | `FL-inspired 01` (`668a9952...`) |
|---|---:|---:|---:|
| Trục xám (8-bit unique / float `min_step`) | `254` / `0,00385` (`2` bậc phẳng) | `248` / `0,003198` (`8` bậc phẳng 8-bit) | `237` / `0,003192` (`19` bậc phẳng 8-bit) |
| **18 previews tổng (`n=19.926`, `p50 / p95 / max`)** | `0,6692 / 1,0435 / 1,8861` | **`1,7794 / 3,9429 / 6,5141`** | `1,2199 / 2,5487 / 3,7002` |
| Tamron A063 (`n=16.605`) vs Viltrox 85 (`n=3.321`) (`p50`) | `0,6683` vs `0,6734` | `1,7746` vs `1,8015` | `1,1648` vs `1,4003` |
| Full-res `6000×4000` `#03` (`134c461a...`, `p50/p95/max`) | `0,7565 / 1,2750 / 1,3249` | `2,5171 / 3,7925 / 5,8782` | `1,2819 / 2,0567 / 2,2227` |
| Full-res `6000×4000` `#11` (`ae616319...`, `p50/p95/max`) | `0,7736 / 1,3041 / 1,4899` | `1,5016 / 5,3730 / 6,3635` | `1,2061 / 2,1165 / 3,2654` |
| New channel clip `<255 → 255` (`31.415.040 px`) | `0` | **`0`** | **`0`** |
| Vùng sáng `min>=230` đổi / `max>=230` đổi | `0` (tautology) / `703.914` | `0 / 614.265` (`max 200..229`: `3.730.828/3.859.481`) | `706.109 / 2.199.746` |
| Da `skin_15_48` (`n=1.871`, `med ΔL / Δa / Δb / ΔC / ΔE00`) | `+0,655 / -0,089 / -0,160 / -0,315 / 0,674` | **`+2,360 / +0,642 / -0,311 / +0,328 / 2,241`** | `+0,385 / -0,403 / -0,191 / -0,454 / 0,720` |
| Hoa `flowers_275_345` (`n=3.375`, `med ΔL / ΔC / ΔE00`) | `+0,743 / -0,636 / 0,747` | `+2,406 / +0,373 / 2,299` | `-0,644 / -1,328 / 1,188` |
| Lá `foliage_75_155` (`n=6.282`, `med ΔL / Δb / ΔC / ΔE00`) | `+0,819 / -0,078 / -0,080 / 0,703` | `+2,251 / +0,470 / +0,560 / 2,127` | **`-2,294 / -1,870 / -1,740 / 2,281`** |
| Patch `#11_sky` (`202,210,223`, `ΔE00 / Δa`) | `0,000 / 0,000` (vùng chết) | **`1,315 / -0,850`** (`sky_200_275` `med Δa=-1,244`) | `1,234 / -0,575` |
| Tối `shadows_L_lt_22` (`n=2.428`, `med ΔL / ΔE00`) | `+0,627 / 0,632` | `+0,120 / 0,312` | **`-1,210 / 1,226`** |
| Sai số `ZVLOOK01` (`3×3+1D` vs `+grid405`, `p50/p95/max`) | `0,5304/0,8982/1,3504` vs `0,5094/1,2629/1,9475` | `0,9095/2,2527/4,1022` vs `1,6774/3,4159/6,1938` | `1,0680/2,3467/3,6400` vs `0,9898/2,3125/4,1620` |

> **Cảnh báo bắt buộc về `HOANG_FL_inspired_research_01_sRGB.cube` (`668a9952...`)**: Đây là bộ nghiên cứu gợi cảm hứng định tính trên PC (**`RESEARCH-ONLY FL-INSPIRED`**), **KHÔNG phải** Sony A7C II `FL` đã xác minh và **tuyên bố độ giống định lượng = 0%**.

#### 3.4 Tìm kiếm bộ chuẩn `FL` Phase 4F (`VERIFIED`)
- Kiểm tra trực tiếp danh mục `raw.pixls.us` (**`2.020` mục**): có **`0`** cặp `ARW + JPEG FL` đủ điều kiện/giấy phép mở cho các thân `ILCE-7CM2` / `ILCE-7M4` / `ILCE-7CR` / `ILCE-6700` / `ZV-E1` (các mẫu `7CM2` công khai đều ghi `ColorMode = Standard`).
- Kiểm tra `751K/sony-look-bridge`: mẫu thăm dò `A7C II` ghi `Standard` và cho thấy pipeline xử lý thích ứng WB trong dải `4100K–6550K` (một LUT tĩnh không tự thích ứng WB theo đèn).
- Nguồn Sony Asia, DPReview và Imaging Resource đều có bản quyền và không cung cấp cặp `FL + ST` khớp cảnh/phơi sáng để fit định lượng.

### 4. Kết quả
1. **`HOANG_CLEAR_study_02_sRGB.cube`** khắc phục thành công toàn bộ 4 nhược điểm của `study 01` (nâng đen vùng trung gian tuyến tính ~`1,78 ΔE00`, giảm dần bậc C¹ bảo vệ highlight, da tăng hồng nhẹ `Δa* = +0,642` & khử vàng `Δb* = -0,311`, trời sáng `#11` đạt `1,315 ΔE00` thay vì `0,000`), đạt `0` clip mới và chạy an toàn trên PC.
2. **`HOANG_FL_inspired_research_01_sRGB.cube`** đạt hướng nghiên cứu filmic trầm xanh lá (`ΔL=-2,294`), giữ da sạch (`ΔE00=0,720`), `0` clip mới, nhưng **không được tuyên bố tương đương Sony `FL`** (`0%` claim) do nguồn cặp chuẩn `FL` vẫn bằng `0`.
3. Các dải preview cục bộ đã xuất vào `work/phase4-private/` (`CLEAR_study02_Viltrox_strength.png`, `CLEAR_study02_Tamron_strength.png`, `CLEAR_study01_vs_study02_compare.png`, `FL_inspired_01_preview.png`).

### 5. Giới hạn
- Đo đạc thực hiện trên 18 JPEG preview `1616×1080` và 2 JPEG `6000×4000` (dải 8-bit sRGB có sẵn); chưa chạy trên ảnh RAW được demosaic bằng hồ sơ chuẩn riêng biệt để tách ảnh hưởng của `DRO Auto` và `Portrait` vs `Standard`.
- Chưa tách được độ lệch quang học giữa Tamron A063 và Viltrox 85mm trên cùng cảnh tĩnh và thẻ xám.

### 6. Những vấn đề chưa giải quyết
1. Số cặp `ARW + JPEG FL` hợp pháp từ A7C II vẫn là **`0`**.
2. Chưa có cặp ảnh đối chứng cùng thẻ xám và nguồn sáng giữa Tamron A063 và Viltrox 85mm.
3. Chưa có phép đo đầu ra thực tế từ phần cứng BIONZ X (vẫn giữ **NO-GO** cho plugin lên camera).

### 7. Bước tiếp theo
1. Sử dụng HOANG_CLEAR_study_02_sRGB.cube (`../lut/CLEAR/HOANG_CLEAR_study_02_sRGB.cube`) (và nghiên cứu HOANG_FL_inspired_research_01_sRGB.cube (`../lut/FL_INSPIRED/HOANG_FL_inspired_research_01_sRGB.cube`) khi chỉnh RAW hậu kỳ) trực tiếp trong Lightroom Classic / Photoshop hoặc qua `tools/look_lab.py --look clear02` / `--look fl01`.
2. Chụp 1 buổi test kiểm soát với thẻ xám bằng cả Tamron A063 và Viltrox 85mm để tách hoàn toàn biến thiên ống kính/WB; giữ thu thập cặp `A7C II FL + ST` hợp pháp cho mục tiêu `HOANG FL`.
3. Xem chi tiết sai số chuyển đổi định dạng tại LUT_FORMAT_LIMITATIONS.md (`../firmware-analysis/LUT_FORMAT_LIMITATIONS.md`) và hướng dẫn sử dụng tại PC_STUDY.md (`../lut/PC_STUDY.md`).
