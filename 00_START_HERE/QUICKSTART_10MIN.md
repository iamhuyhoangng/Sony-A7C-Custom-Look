# Hướng Dẫn Bắt Đầu Nhanh 10 Phút (`QUICKSTART_10MIN.md`)

> **KHÓA QUẢN TRỊ BẮT BUỘC (GOVERNANCE LOCKS — BẤT BIẾN)**
> `COLOR DESIGN FREEZE: ACTIVE | FIRMWARE ENGINEERING: FROZEN | REAL CAMERA DEPLOYMENT: NO-GO | isp_sync_gate = 0 | BODY VERIFIED = 0/18 | GATE-02 = NO-GO`

Tài liệu này giúp lập trình viên cộng tác trên GitHub và hệ thống AI (Gemini Ultra) nắm trọn toàn cảnh dự án **Sony A7C Custom Look (`ILCE-7C`)**, xác minh nhanh môi trường offline trong 10 phút và đi đúng thứ tự tài liệu của gói bàn giao.

---

## 1. Dự Án Này Là Gì? (2 Phút)

- **Chủ dự án & mục tiêu cuối cùng:** Nguyễn Huy Hoàng (William) — nhiếp ảnh gia chụp ngoại cảnh chuyên nghiệp (chân dung Tây Bắc, nàng thơ, storytelling, đồi thông, đồi chè, hoàng hôn, áo dài, couple) sử dụng **một thân máy chính duy nhất Sony ILCE-7C** (`RAW + JPEG`, thường dùng `AWB`). Mục tiêu dài hạn là trải nghiệm chọn màu trực tiếp trên máy ảnh Sony A7C (OOC JPEG đẹp ngay trên LCD để khách duyệt ảnh tại chỗ, file `.ARW` RAW giữ nguyên vẹn 100%).
- **Hai Creative Look cốt lõi (đã đóng băng thiết kế):**
  1. **`HOANG CLEAR`** *(bản kỹ thuật đóng băng: `HOANG CLEAR v5 Commercial`, mặc định JPEG engine `75%`)*: trung tính, sạch, hơi mát nhẹ nhưng không lạnh tím/magenta, giữ trung thực lớp makeup nữ, da sáng tự nhiên.
  2. **`HOANG FL`** *(bản kỹ thuật đóng băng: `HOANG FL-inspired v5 Soft Film`, chính sách nghiêm ngặt `JPEG-ONLY`)*: chiều sâu điện ảnh, cảm hứng filmic hiện đại, kiểm soát bão hòa và sắc xanh lá/trời, tránh kiểu teal-orange rập khuôn.
- **Phạm vi thực tế của gói bàn giao hiện tại:** Toàn bộ hệ thống phần mềm trong `03_SOURCE_CODE/` là **Trình mô phỏng LCD Sony A7C 640×480 ngoại tuyến trên PC + Động cơ màu thuần Python + Tầng tích hợp an toàn lưu trữ/kiểm định S8**. Công cụ PC phục vụ R&D, thiết kế UX, kiểm chứng hợp đồng trạng thái và an toàn lưu trữ — **KHÔNG** thay thế kiểm chứng trên phần cứng Sony A7C thật.

---

## 2. Mốc Checkpoint Chính Thức & Phân Loại Trạng Thái (2 Phút)

| Thuộc tính | Giá trị chính thức |
| :--- | :--- |
| **Annotated Tag** | `checkpoint-dec29-rc2.1-hotfix` |
| **Doc Commit (`HEAD`)** | `9e04ba939d95e088ecb92b30b2c2e1f4f41affa8` |
| **Source Commit** | `e6f68dce2fab56e1c2a97ead294fe8a4e5070f6e` |
| **Chính sách đóng gói** | **Option B** — Mã nguồn thuần Python + Manifest + Preflight (`0` tài sản màu `.cube`/`.xmp` riêng tư đóng gói sẵn; không có `.git/`, không có ảnh khách/RAW). |
| **Kiểm thử Worktree (đủ 13 file frozen)** | **`76 / 76 PASS`** (`exit code 0`, Windows PC, `Python 3.12.10`, `pytest 9.2.0`) |
| **Kiểm thử Clean Standalone (không có file frozen)** | **`48 / 48 PASS`** trực tiếp trong `03_SOURCE_CODE/` (`45` test S8 safety/B7/patch-auth/sign-off/reconciliation + `3` test AF SIM ground-truth; **`49 / 49 PASS`** khi có file CSV readiness trong gói RC2.1). Kiểm định độc lập trên Linux đạt **`35 / 35` Harness v2** + **`17 / 17` Regression** + **`20 / 20` candidate tests**. |
| **Kiểm chứng trên thân máy thật** | **`BODY VERIFIED = 0 / 18`** (`REAL CAMERA DEPLOYMENT: NO-GO`, `isp_sync_gate = 0`) |
| **Cổng phê duyệt `GATE-02`** | **`NO-GO`** (chờ chữ ký thật của chủ dự án + kiểm chứng phần cứng trên thân máy test riêng) |

### Đã chạy tốt ngoại tuyến (PC Offline)
- Trình mô phỏng LCD `640×480` (`Tkinter` + `Pillow`), đủ màn hình `DISP1/DISP2`, Quick Look Selector, Params & Custom `.cube` Importer (`17³/32³/33³/65³`), Touch Control / Touch Fn, Display Calibration (Monitor-only, `MAE = 0.0` lên JPEG), Playback (`SIM AF` / `NO AF DATA`), Protect/Delete Guard (`PROT ON/OFF`), Settings Governance.
- Pipeline màu song song theo dải (`4 workers × 32 rows`), sai số tuyệt đối `MAE = 0.0` so với `1 worker` trên toàn bộ `24/24` tổ hợp ảnh/look/tone.
- Tầng an toàn S8: khóa đa tiến trình `portable_lock.py` (Win32 `GetFileInformationByHandle` / POSIX inode + CAS SHA-256 trước `os.replace()`), chính sách phê duyệt 5 tệp độc lập (`AUTHORIZED_PATCH_POLICY.json` + `patch_authorization.py`), đối soát 164 mục golden (`applied_inventory.py`), và `intake_gate02_runner.py` fail-closed.

### Đang bị chặn / Chưa hoàn tất (Blocked / Pending Hardware)
- **0/18 tính năng** được kiểm chứng trên phần cứng Sony ILCE-7C thật.
- **Phân nhánh Firmware bị đóng băng (`FIRMWARE ENGINEERING: FROZEN`):** Thiếu ảnh firmware sạch & địa chỉ PA động đa thân máy, thiếu cơ chế đồng bộ ISP chụp tĩnh (`isp_sync_gate = 0`), chưa có quy trình cứu soft-brick thực địa, và không được phép thử nghiệm trên thân máy kiếm sống duy nhất của chủ dự án.
- **`ID09` (Movie PP Off) & `ID10` (Movie PP8):** Giữ nguyên trạng thái `DEFERRED` (ngoài phạm vi ảnh tĩnh).
- **13 tài sản màu đóng băng (`OWNER_PRIVATE`):** Cần sự đồng ý riêng của William mới được cấp ngoài gói Option B.

---

## 3. Khởi Chạy Nhanh Bằng 5 Lệnh (5 Phút)

Thực hiện trên Windows PowerShell từ thư mục `03_SOURCE_CODE/` (yêu cầu `Python 3.10+`, đã kiểm chứng trên `Python 3.12.10`):

```powershell
# 1. Tạo môi trường ảo và cài đặt đúng phiên bản thư viện khóa cứng
python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.lock.txt

# 2. Chạy kiểm tra Preflight (Option B: kỳ vọng trả JSON status="BLOCKED", exit code 2 vì không kèm 13 file frozen riêng tư)
python rc2_preflight.py

# 3. Sinh bộ dữ liệu tổng hợp hợp pháp (CHỈ dùng để smoke test pipeline, KHÔNG dùng thẩm định màu thương mại)
python fixtures/generate_synthetic_fixtures.py

# 4. Chạy bộ kiểm thử tự động độc lập (48 tests standalone không cần tài sản riêng tư)
pytest -q s8_integration/test_rc21_hotfix_b7_integrated.py s8_integration/test_rc21_hotfix_patch_auth.py s8_integration/test_rc21_b7_multiprocess.py s8_integration/test_rc21_signoff_isolated.py s8_integration/test_rc2_s8_safety.py s8_integration/test_rc1_s8_reconciliation.py 04_LCD_SIMULATOR/test_rc21_minor_fixes.py

# 5. Mở trình mô phỏng giao diện LCD Sony A7C 640x480
python 04_LCD_SIMULATOR/a7c_lcd_simulator.py
```

> **Ghi chú:**
> - Nếu chủ dự án cấp riêng thư mục chứa 13 file đóng băng, chạy `python rc2_preflight.py --frozen-dir <duong_dan_frozen>` để xác minh `13/13` SHA-256 (`exit code 0`), sau đó có thể chạy thêm 3 bộ test simulator đầy đủ trong `03_SOURCE_CODE/BUILD_AND_RUN.md`.
> - Trong GUI Simulator, có thể nạp ảnh tổng hợp tại `03_SOURCE_CODE/fixtures/generated/` để kiểm tra luồng hoạt động; mọi thông số `SIM 84%`, `SIM SD:`, `SIM AWB`, `SIM AF` đều được gắn nhãn mô phỏng tường minh.

---

## 4. Thứ Tự Đọc Tài Liệu Chuẩn (1 Phút)

Đọc đúng thứ tự sau để không hiểu nhầm ranh giới giữa **Offline PC Simulator** và **Real Camera Hardware**:

1. **Khởi động & Tầm nhìn sản phẩm:**
   - `00_START_HERE/QUICKSTART_10MIN.md` *(tài liệu này)*
   - `01_PRODUCT_VISION/PRODUCT_VISION_BY_HOANG.md` — Triết lý nhiếp ảnh, thiết bị, thói quen hiện trường và 2 Look cốt lõi.
2. **Tổng quan kiến trúc & Bản đồ mã nguồn:**
   - `02_MASTER_DOCUMENTATION/` — Tài liệu tổng hợp cấp quản trị.
   - `03_SOURCE_CODE/BUILD_AND_RUN.md` & `03_SOURCE_CODE/SOURCE_MAP.md` — Hướng dẫn build và ma trận module.
   - `04_ARCHITECTURE/` — Kiến trúc hệ thống & ranh giới các tầng.
3. **Đặc tả 18 tính năng & Động cơ màu:**
   - `05_FEATURE_SPECIFICATIONS/18_FEATURES_SPECIFICATION.md` & `.csv` — Đặc tả 14 trường cho toàn bộ `ID01..ID18`.
   - `06_COLOR_ENGINE/COLOR_ENGINE_HANDOVER.md` — Khoa học màu, lịch sử phiên bản, tách biệt Phần A (chia sẻ) và Phần B (sở hữu riêng).
4. **Giao diện LCD, Kiểm thử, An toàn & Lịch sử:**
   - `07_LCD_INTERFACE/LCD_INTERFACE_SPEC.md` & ảnh/video minh chứng `screenshots/`, `media/`.
   - `09_TEST_AND_ACCEPTANCE/TEST_AND_ACCEPTANCE_SUMMARY.md` — Bằng chứng kiểm thử & benchmark 14 tầng.
   - `10_SAFETY_AND_RECOVERY/` — Rào chắn an toàn, chống brick và rollback.
   - `11_DEVELOPMENT_HISTORY/DEVELOPMENT_HISTORY.md` — Lịch sử phát triển và 9 bài học kỹ thuật cốt lõi.
5. **Lộ trình tiếp theo & Bàn giao AI/Cộng tác viên:**
   - `12_ROADMAP_TO_FINAL/`, `13_GEMINI_ULTRA_HANDOVER/`, `14_FINAL_DELIVERABLE_REQUIREMENTS/`, `15_MANIFEST/EXCLUDED_PRIVATE_ASSETS.md`.
