"""Fixture SYNTHETIC cho self-test của runner — KHÔNG PHẢI candidate.

- GoodSyntheticAdapter: observation đúng kỳ vọng RC2, để chứng minh runner
  cho PASS khi mọi tiêu chí đạt.
- BrokenSyntheticAdapter: observation mô phỏng đúng actual đã ghi của RC1
  (từ qa_part2_results.json), để chứng minh runner bắt FAIL/BLOCKED.
  Đây là dữ liệu ghi sẵn, không chạy lại RC1, không import code Anti.

Cả hai chỉ được runner dùng ở chế độ --self-test, verdict gắn nhãn
SELFTEST_*_NOT_CANDIDATE. Candidate mode từ chối mọi path chứa
synthetic/fixture/mock.
"""


class GoodSyntheticAdapter:
    def case_a0(self, shared): return {"exception": None, "build_ok": True, "counts": {"golden_total": 164}, "reconciled": True}
    def case_a0b(self, shared): return {"manifest_present": True, "manifest_parse_ok": True, "entry_count": 164, "which": "staging_164_manifest.json"}
    def case_a10(self, shared): return {"reconciled": False, "rogue_named": True, "applied_total": 54}
    def case_a11(self, shared): return {"reconciled": False, "modified_count": 1}
    def case_a12(self, shared): return {"ok": False, "unexpected": ["evil.pyc", "link.txt"]}
    def case_a13(self, shared): return {"rejected": True, "mangled": False, "preserved_exact": False, "dup_not_overwritten": False}
    def case_a14(self, shared): return {"outside_kept": True, "refused": True}
    def case_a15(self, shared): return {"exception": None, "verdict": "NO-GO", "owner_sign_off": False}
    def case_a16(self, shared): return {"dry_run_merge_apply": True, "rollback_dry_run_temp": True}
    def case_b7(self, shared): return {"split_brain": False, "backend": "fcntl"}
    def case_c4(self, shared): return {"strange_tmp_kept": True}
    def case_c7(self, shared): return {"corrupt_jpeg_in_captures": False}
    def case_c11(self, shared): return {"raised": True, "left": [], "shots": 0, "committed_pair": False}
    def case_c19(self, shared): return {"rejected": False, "has_valid_af": False, "af_source": "MISSING"}
    def case_d2(self, shared): return {"land_x": 638, "land_y": 452, "port_x": 461, "port_y": 452}
    def case_d7(self, shared): return {"scale_nan": 0.1, "scale_inf": 4.0}
    def case_d8(self, shared): return {"start_xy": [100, 100]}


class BrokenSyntheticAdapter:
    """Observation = actual RC1 đã ghi; kỳ vọng runner: 16 FAIL + A16 BLOCKED."""

    def case_a0(self, shared): return {"exception": "FileNotFoundError: staging_164_manifest.json", "build_ok": False, "counts": None}
    def case_a0b(self, shared): return {"manifest_present": False, "manifest_parse_ok": False, "entry_count": 0, "which": None}
    def case_a10(self, shared): return {"reconciled": True, "rogue_named": False, "applied_total": 54}
    def case_a11(self, shared): return {"reconciled": True, "modified_count": 1}
    def case_a12(self, shared): return {"ok": True, "unexpected": []}
    def case_a13(self, shared): return {"rejected": False, "mangled": True, "preserved_exact": False, "dup_not_overwritten": False,
                                         "parsed_keys": ["a.py", "evil.py", "hidden/b.py"]}
    def case_a14(self, shared): return {"outside_kept": False, "removed": 1, "refused": False}
    def case_a15(self, shared): return {"exception": "FileNotFoundError: staging_164_manifest.json", "verdict": None, "owner_sign_off": None}
    def case_a16(self, shared):
        from rc2_regression_runner import BlockedError
        raise BlockedError("phụ thuộc A15: intake crash — chưa executed (mô phỏng 'not run' của RC1)")
    def case_b7(self, shared): return {"split_brain": True, "backend": "fcntl"}
    def case_c4(self, shared): return {"strange_tmp_kept": False}
    def case_c7(self, shared): return {"corrupt_jpeg_in_captures": True}
    def case_c11(self, shared): return {"raised": True, "left": ["SIM_0001_STOCK.jpg", "SIM_0001_STOCK.json"], "shots": 0, "committed_pair": True}
    def case_c19(self, shared): return {"rejected": False, "has_valid_af": True, "af": [1.0, 0.5, 0.5, 0.1], "af_source": "SIMULATOR_USER_AF"}
    def case_d2(self, shared): return {"land_x": 639, "land_y": 453, "port_x": 462, "port_y": 453}
    def case_d7(self, shared): return {"scale_nan": 0.1, "scale_inf": "non-finite:inf"}
    def case_d8(self, shared): return {"start_xy": [500, 400]}
