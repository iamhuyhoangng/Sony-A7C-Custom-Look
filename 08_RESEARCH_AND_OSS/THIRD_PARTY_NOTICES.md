# Third-Party Notices (`08_RESEARCH_AND_OSS/`)

This handover package distributes **pure-Python project source code** (Option B: zero third-party source files vendored, zero binary wheels bundled, zero GPL/PolyForm-Noncommercial code copied).

The notices below cover:
1. **Installed Python Runtime & Dev Dependencies** (declared in `03_SOURCE_CODE/requirements.lock.txt`, installed separately via `pip`).
2. **Permissive MIT Clean-Room Conceptual References** consulted during offline simulator design.

---

## 1. Python Runtime & Test Dependencies (Not Vendored — Installed via `pip`)

### NumPy (`numpy == 2.5.4`)
- **Upstream:** https://github.com/numpy/numpy
- **License:** BSD-3-Clause (binary wheels also include bundled libraries such as OpenBLAS under BSD/0BSD/MIT/Zlib/CC0-1.0; generate a full wheel SBOM before any standalone binary redistribution).
- **Notice:**
  > Copyright (c) 2005-2026, NumPy Developers. All rights reserved.
  > Redistribution and use in source and binary forms, with or without modification, are permitted provided that the conditions of the BSD 3-Clause License are met.

### Pillow (`Pillow == 13.0.0`)
- **Upstream:** https://github.com/python-pillow/Pillow
- **License:** MIT-CMU (Historical Permission Notice and Disclaimer / CMU License; binary wheels bundle image codecs whose notices must be included if redistributing binary bundles).
- **Notice:**
  > The Python Imaging Library (PIL) is Copyright (c) 1997-2011 by Secret Labs AB, Copyright (c) 1995-2011 by Fredrik Lundh and contributors. Pillow is Copyright (c) 2010-2026 by Jeffrey A. Clark and contributors.

### pytest (`pytest == 9.2.0` — Test / QA Only)
- **Upstream:** https://github.com/pytest-dev/pytest
- **License:** MIT License
- **Notice:**
  > Copyright (c) 2004 Holger Krekel and others. Permission is hereby granted, free of charge, under the MIT License.

### psutil (`psutil == 7.2.2` — Optional Benchmark Telemetry Only)
- **Upstream:** https://github.com/giampaolo/psutil
- **License:** BSD-3-Clause
- **Notice:**
  > Copyright (c) 2009, Jay Loden, Dave Daeschler, Giampaolo Rodola. All rights reserved.

---

## 2. Permissive MIT Clean-Room Design References (Zero External Code Copied)

The following MIT-licensed repositories were consulted strictly for **clean-room architectural concepts, state-policy invariants, and metadata schemas**. Zero source files, C implementations, or firmware hooks were copied into `03_SOURCE_CODE/`:

### AlphaPrism-dev (`prism-research`, `devices`, `look-lab`)
- **Upstream:** https://github.com/AlphaPrism-dev/prism-research (`c9acb6dba70f9a00f52b0cf6ec4bd41a276883f4`), https://github.com/AlphaPrism-dev/devices (`18854585da73b8e3da31b58cc8938049db6fe551`), https://github.com/AlphaPrism-dev/look-lab (`bcf2698ecdce1bf48ee854095ffafd8e548d8da4`)
- **License:** MIT License
- **Attribution:** `Copyright (c) 2026 ivica00` (and contributors as noted in upstream `LICENSE`).
- **Clean-Room Concepts Applied:**
  - `TouchPolicyGuard` 1-press-1-release state invariant (`03_SOURCE_CODE/04_LCD_SIMULATOR/input_dispatch.py`).
  - `LogicalKey` navigation key separation pattern (`03_SOURCE_CODE/04_LCD_SIMULATOR/input_dispatch.py`).
  - `TARGET_DEVICE_PROFILE` content-addressed identity metadata pattern (`03_SOURCE_CODE/04_LCD_SIMULATOR/__init__.py`) — zero hardware addresses, zero USB/deployer code.
  - Evidence-tier taxonomy strictly separating offline PC simulation from physical body verification (`BODY VERIFIED = 0/18`).

### 751K/sony-look-bridge (Research Reference Only)
- **Upstream:** https://github.com/751K/sony-look-bridge (`37ad0a21872373d0e3898c725d984ba1f1430478`, tag `v5.1.0`)
- **License:** MIT License (`Copyright (c) 2026 Sony Look Bridge contributors`).
- **Usage:** Research-only reference for offline `.cube` validation and TIFF/MakerNote tag documentation. Zero code copied.

---

## 3. Strictly Excluded Third-Party Works
No code, binaries, `.mod` payloads, LUT tables, or assets from `GPL-2.0`, `GPL-3.0`, `PolyForm-Noncommercial-1.0.0`, `LGPL/CDDL` (`rawpy/LibRaw`), or unverifiable/404 repositories are included in this handover package. See `PERMISSION_STATUS.md` and `OSS_REFERENCE_MATRIX.csv` for the complete exclusion ledger.
