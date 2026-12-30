# Excluded Private Assets Declaration (`15_MANIFEST/`)

**Delivery Policy:** **Owner-Authorized Full Development Handover** (`OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION`) — Distributable Pure-Python Source + **13 Frozen Assets** (`03_SOURCE_CODE/frozen/`) + **238 Deduplicated Project Color Assets** (`06_COLOR_ENGINE/color_assets/`, including **32 verified CLEAR v6 candidate assets**) + **102-File Merged Muse Knowledge Transfer** (`09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/`).

## 1. Strictly Excluded Private Categories (Remaining in `OWNER_PRIVATE/` or Excluded)
Even under William's full development authorization, the following categories remain **strictly excluded** from `BUILD/` and the official handover ZIP:
1. **Personal & Client Media:** Zero client/personal photos, zero `.arw` / `.dng` RAW files, zero Lightroom `.lrcat` catalogs, zero base64-embedded photos, zero EXIF GPS metadata.
2. **Accounts, Credentials & Secrets:** Zero API keys, tokens, cookies, private keys, personal emails, or personal OS user paths (`C:\Users\...`).
3. **Full Git History (`.git/`):** Excluded from external package; preserved privately in `OWNER_PRIVATE/sony_a7c_full_git_history.bundle`. A sanitized commit log & tag table is provided in `03_SOURCE_CODE/GIT_HISTORY_SELECTIVE.txt`.
4. **Hibernated Tracks:** Zero Yichen project files or data (`YICHEN = HIBERNATED`).
5. **Unclear / Noncommercial / Copyleft Third-Party Code:** Zero copied `PolyForm-Noncommercial-1.0.0`, `GPL-2.0/3.0`, or HTTP-404 third-party code (see `08_RESEARCH_AND_OSS/PERMISSION_STATUS.md`).
6. **Runtime & Environment Artifacts:** Zero `__pycache__/`, `.pyc`, `.tmp`, virtual environments, symlinks/junctions, or nested `.zip` archives.

## 2. Included Owner-Authorized Frozen Assets SHA-256 Reference Table (13 Files + Manifest in `03_SOURCE_CODE/frozen/`)
All 13 frozen files below (plus `FREEZE_SHA256SUMS.txt`) are **INCLUDED** in `03_SOURCE_CODE/frozen/` under strict `OWNER_AUTHORIZED_PROJECT_DEV_ONLY_NO_REDISTRIBUTION` scope so `python -B rc2_preflight.py` runs **`READY` (`exit 0`)** out of the box. Additionally, **238 deduplicated project color assets** (including all **32 verified CLEAR v6 candidate assets**: `7` XMP + `3` `.cube` + `6` tools + `16` docs/logs/tables from `HOANG_A7C_CLEAR_V6_ACR_READY.zip` [`1fdc153b...`] & `HOANG_A7C_CLEAR_V6_LAB.zip` [`9978a179...`]; candidate only — NOT replacing golden `v5 / v5.1`) are inventoried in `06_COLOR_ENGINE/color_assets/COLOR_ASSETS_INVENTORY.csv`, and **102 Muse Knowledge Transfer files** are integrated in `09_TEST_AND_ACCEPTANCE/muse_knowledge_transfer/`.

| # | Relative Path | Expected Raw LF SHA-256 |
|---|---|---|
| 1 | `lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_JPEG_33.cube` | `66272f588af42c2df550720f5743b195f37327822465f7d9242da323bdf0a1bf` |
| 2 | `lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube` | `8b10a2c30d9b85e73bfe94fb0f3479ff9232c7a089ccd67697ed9cc41bf47289` |
| 3 | `lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_JPEG_33.cube` | `e34eb3494c7ea4c95896781fa182f17ad08caec7b4d8d4793bb67f2409deca42` |
| 4 | `lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Balanced_RAWMatch_33.cube` | `701c38b2cc5bae83294db2f74f3ec9ff3ed7e285dfa2eb75d3005da953902f18` |
| 5 | `lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Signature_JPEG_33.cube` | `61f04fa70fc5d510b6669515beb42c6d1f9cc135c11f27f8d26ce2e2e57638a4` |
| 6 | `lut/FL_INSPIRED/jpeg_first_04/HOANG_FL_inspired_v4_Signature_RAWMatch_33.cube` | `9dd07b5f3a15982b893d6c90f47cd907e0a038df18d0053b935d2c3b9a07d583` |
| 7 | `frozen/bionz_x_a7c203_sim/CLEAR_v5_Commercial_tables.json` | `8d0e9e494af23b3652542195a61c1910854815325d61b778b770b91bdc7c246e` |
| 8 | `frozen/bionz_x_a7c203_sim/FL_v4_Balanced_tables.json` | `1a7004f0b683cc5d54b27284466cb8f2fa43337de9b19cd4a2b99d92b2ecb8d4` |
| 9 | `frozen/bionz_x_a7c203_sim/FL_v4_Signature_tables.json` | `73605f35230cffdcac6bea8aed152f7adeb50727a9f99abc580478f203a1b710` |
| 10 | `HOANG_CREATIVE_LOOKS/Phase12_JPEG_First/02_RAW_Match_XMP/HOANG_CLEAR_v5_Commercial_RAWMatch.xmp` | `20e1be443e317543c7787a416e5de357f4cf8ec1b821292395fd0956fef20f15` |
| 11 | `lut/FL_INSPIRED/v5_candidates/HOANG_FL_v5_SoftFilm_JPEG_33.cube` | `9b953a3b154aac1327e933279f1ef4fcfc7aa6027ad4de95b7d476a4fa3f2395` |
| 12 | `frozen/bionz_x_a7c203_sim/FL_v5_SoftFilm_a7c_203_tables.json` | `52db48f9ee386d2f393be5b0a189d68c544532431c454de18d5e23629412b474` |
| 13 | `frozen/FINAL_ACCEPTED_METRICS.json` | `8891819414cc04e018af72d0bb634769df0f4ec01f0265f341a187a3d4631028` |
