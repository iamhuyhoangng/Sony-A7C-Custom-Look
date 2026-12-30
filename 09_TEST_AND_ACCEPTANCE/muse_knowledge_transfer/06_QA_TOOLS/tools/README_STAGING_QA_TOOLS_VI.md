# 06_QA_TOOLS — staging QA (synthetic/own-code only)

Khóa: COLOR/FIRMWARE FREEZE, REAL CAMERA NO-GO, `isp_sync_gate=0`, BODY VERIFIED 0/18, GATE-02 NO-GO.
Chỉ chứa code QA của Muse + tài liệu synthetic; không ảnh khách/cá nhân, RAW, GPS, secret, log đường dẫn cá nhân, ICC Adobe, source candidate/Anti.
Chi tiết nguồn/cách chạy: `../../docs/06_TESTING_AND_QA_GUIDE.md`.

Ghép để chạy (fixture nằm ở `../07_TEST_FIXTURES/`):
- harness_v2: copy `07_TEST_FIXTURES/harness_v2_fixtures/*` vào `harness_v2/fixtures/`, chạy từ thư mục cha của `harness_v2/`: `python3 -m harness_v2.selftest`.
- rc2_regression_17: copy `07_TEST_FIXTURES/rc2_synthetic/` thành `rc2_regression_17/fixtures_synthetic/` trước self-test; `MANIFEST.sha256` gốc của gói chỉ khớp sau khi ghép đủ cấu trúc gốc.
- verified_roi_metadata: chỉ metadata tổng hợp, không tọa độ/crop/ảnh.
