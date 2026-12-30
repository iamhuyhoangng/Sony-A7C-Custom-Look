"""Regenerate derived harness artifacts (stdlib only):

  harness_v2/expected_results.json   oracle per case, from cases.CASES
  harness_v2/fixtures/manifest.json  sha256/byte_len/recipe per fixture
  harness_v2/fixtures/<name>.cube    small invalid fixtures + identity_17
                                  (large valid LUTs stay recipe-generated;
                                  manifest pins their hashes)

Usage: python3 -m harness_v2.make_fixtures   (from the QA root directory)
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import fixtures as fx
from .adapter import CONTRACT_VERSION
from .cases import CASES

HARNESS_DIR = Path(__file__).resolve().parent
MATERIALISED = fx.INVALID_FIXTURES + ["identity_17"]


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def main() -> int:
    expected = {
        "contract_version": CONTRACT_VERSION,
        "candidate_status": "BLOCKED",
        "candidate_result": "NOT_RUN",
        "note": "Expected results are the contract oracle for a future "
                "candidate adapter. They are not candidate results; "
                "no RC1 candidate adapter was supplied to the "
                "harness_v2 task, so candidate acceptance is "
                "BLOCKED/NOT_RUN.",
        "cases": [{
            "case_id": c.case_id, "category": c.category,
            "description": c.description, "expected": c.expected,
            "expected_error_code": c.expected_error_code,
            "state_preserved_on_failure": c.state_preserved_on_failure,
        } for c in CASES],
    }
    _atomic_write(HARNESS_DIR / "expected_results.json",
                  (json.dumps(expected, indent=2, allow_nan=False) + "\n")
                  .encode())

    manifest = {
        "note": "Valid 17/32/33/65 LUTs are generated deterministically by "
                "harness_v2.fixtures.make_cube; sha256/byte_len here pin the "
                "generation. Small invalid fixtures and identity_17 are "
                "also materialised as .cube files beside this manifest.",
        "materialised_files": [f"{n}.cube" for n in MATERIALISED],
        "fixtures": fx.manifest(),
    }
    _atomic_write(HARNESS_DIR / "fixtures" / "manifest.json",
                  (json.dumps(manifest, indent=2, allow_nan=False) + "\n")
                  .encode())
    for name in MATERIALISED:
        _atomic_write(HARNESS_DIR / "fixtures" / f"{name}.cube",
                      fx.fixture_bytes(name))
    print(f"expected_results.json: {len(CASES)} cases")
    print(f"fixtures/manifest.json: {len(manifest['fixtures'])} fixtures, "
          f"{len(MATERIALISED)} materialised .cube files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
