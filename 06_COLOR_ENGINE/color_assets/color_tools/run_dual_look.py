"""Thin launcher for HOANG PC Dual Look Engine (Phase 16 Delivery Bundle)."""
from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.hoang_dual_look_engine import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
