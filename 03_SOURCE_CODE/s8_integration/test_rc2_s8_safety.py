"""RC2 P0 S8 Data Safety, Owner Sign-off & Applied Inventory Regression Suite.

Reproduces and verifies EVERY S8 defect (D-02, D-03, D-04, D-05, D-06, D-07)
and Muse acceptance probe (A0, A0b, A10-A16) plus Windows native locking
in isolated temporary directories. Never touches golden 164 manifests or
production files; never fabricates William's OWNER_SIGN_OFF.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

S8_ROOT = Path(__file__).resolve().parent
REPO_ROOT = S8_ROOT.parent
STAGING_ROOT = S8_ROOT / "staging_integrated"

for _p in (S8_ROOT, S8_ROOT / "intake_sandbox", STAGING_ROOT, REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import applied_inventory as ai
import intake_gate02_runner as gate02
import portable_lock as pl


def _make_clean_staging(
    base: Path, included_count: int = 53, excluded_count: int = 111
) -> tuple[Path, dict[str, bytes]]:
    staging = base / "staging"
    staging.mkdir(parents=True, exist_ok=True)
    files: dict[str, bytes] = {"integrated.py": b"# integrated entry\n"}
    for i in range(max(0, included_count - 1)):
        files[f"mod_{i:02d}.py"] = f"# included {i}\n".encode("utf-8")
    excl_dirs = ("perf_s1", "perf_s5", "perf_s7", "s2", "__pycache__", "logs_run")
    for i in range(excluded_count):
        files[f"{excl_dirs[i % len(excl_dirs)]}/excl_{i:03d}.txt"] = (
            f"excluded {i}\n".encode("utf-8")
        )
    lines: list[str] = []
    for rel, content in sorted(files.items()):
        p = staging / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        lines.append(f"{hashlib.sha256(content).hexdigest()}  {rel}")
    (staging / "MANIFEST.sha256").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return staging, files


def _try_make_dir_junction_or_symlink(link_path: Path, target_dir: Path) -> bool:
    """Create a Windows NTFS junction (no admin needed) or POSIX dir symlink."""
    if os.name == "nt":
        proc = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link_path), str(target_dir)],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )
        return proc.returncode == 0 and link_path.exists()
    os.symlink(target_dir, link_path, target_is_directory=True)
    return True


def _try_make_file_symlink(link_path: Path, target_file: Path) -> bool:
    try:
        os.symlink(target_file, link_path)
        return True
    except OSError:
        return False


# ---------------------------------------------------------------------------
# Probes A0 / A0b / D-02 — Golden manifests present & fail-closed on missing
# ---------------------------------------------------------------------------

def test_probe_a0_a0b_golden_manifests_present_and_164_preserved():
    m_sha = STAGING_ROOT / "MANIFEST.sha256"
    m_json = S8_ROOT / "staging_164_manifest.json"
    assert m_sha.is_file(), "A0b: staging_integrated/MANIFEST.sha256 must exist"
    assert m_json.is_file(), "A0b: staging_164_manifest.json must exist"

    e_sha = ai.load_golden_manifest(m_sha)
    e_json = ai.load_golden_manifest(m_json)
    assert len(e_sha) == 164
    assert e_sha == e_json

    inv = ai.build_applied_inventory(STAGING_ROOT)
    assert inv["counts"]["golden_total"] == 164
    assert inv["counts"]["excluded_count"] == 111
    assert inv["counts"]["included_golden_count"] == 53
    assert inv["counts"]["extra_applied_count"] == 1
    assert inv["counts"]["applied_total"] == 54


def test_probe_a0_d02_intake_missing_manifest_fails_closed_no_crash(tmp_path: Path):
    empty_staging = tmp_path / "missing_manifest_staging"
    empty_staging.mkdir()
    snap = gate02.make_synthetic_snapshot(tmp_path / "snap", variant="go")
    report = gate02.intake(
        snap, do_import=True, full_dry_run=False, staging_root=empty_staging
    )
    by = {c["check"]: c for c in report["checks"]}
    assert report["verdict"] == "NO-GO"
    assert by["dry_run_merge_apply"]["ok"] is False
    assert "fail-closed" in by["dry_run_merge_apply"]["detail"].lower()
    assert by["owner_sign_off"]["ok"] is False
    assert report["meta"]["applied_inventory_summary"]["reconciled"] is False


# ---------------------------------------------------------------------------
# Probes A10, A11, A12, A13 & III.2 — All 7 anomaly categories & integrity
# ---------------------------------------------------------------------------

def test_probe_a10_rogue_file_in_staging_source_blocks_reconcile(tmp_path: Path):
    staging, _ = _make_clean_staging(tmp_path)
    (staging / "rogue_source.py").write_text("not in golden\n", encoding="utf-8")
    inv = ai.build_applied_inventory(staging)
    assert inv["reconciled"] is False
    assert "rogue_source.py" in inv["anomalies"]["unexpected"]
    with pytest.raises(ValueError, match="not reconciled"):
        ai.apply_staging_tree(staging, tmp_path / "dest")


def test_probe_a11_modified_from_golden_blocks_reconcile(tmp_path: Path):
    staging, _ = _make_clean_staging(tmp_path)
    (staging / "mod_02.py").write_text("modified vs golden\n", encoding="utf-8")
    inv = ai.build_applied_inventory(staging)
    assert inv["reconciled"] is False
    assert "mod_02.py" in inv["anomalies"]["modified"]
    assert "mod_02.py" in inv["modified_from_golden"]
    with pytest.raises(ValueError, match="not reconciled"):
        ai.apply_staging_tree(staging, tmp_path / "dest")


def test_probe_a12_verify_flags_extra_pyc_pycache_and_links_in_dest(tmp_path: Path):
    staging, _ = _make_clean_staging(tmp_path)
    dest = tmp_path / "target" / "staging_integrated"
    inv = ai.apply_staging_tree(staging, dest)

    # Extra .pyc and __pycache__/*.pyc MUST be flagged in dest
    (dest / "evil.pyc").write_bytes(b"\x00evil")
    (dest / "__pycache__").mkdir()
    (dest / "__pycache__" / "sneaky.pyc").write_bytes(b"\x00sneaky")

    outside_dir = tmp_path / "outside_dir"
    outside_dir.mkdir()
    (outside_dir / "secret.txt").write_text("keep", encoding="utf-8")
    link_dir = dest / "escape_link"
    created_link = _try_make_dir_junction_or_symlink(link_dir, outside_dir)
    assert created_link, "expected NTFS junction or symlink creation to succeed"

    ver = ai.verify_applied_tree(dest, inv)
    assert ver["ok"] is False
    assert "evil.pyc" in ver["unexpected"]
    assert "__pycache__/sneaky.pyc" in ver["unexpected"]
    assert "escape_link" in ver["unexpected_links"]
    assert "escape_link" in ver["anomalies"]["unexpected_link"]


def test_probe_a13_golden_manifest_preserves_dotfiles_rejects_traversal_and_dups(
    tmp_path: Path,
):
    # 1. Valid dotfile preserved & explicit ./ normalized cleanly
    gm_ok = tmp_path / "g_ok.json"
    gm_ok.write_text(
        json.dumps(
            {
                "files": {
                    "./a.py": "a" * 64,
                    ".hidden/b.py": "b" * 64,
                }
            }
        ),
        encoding="utf-8",
    )
    parsed = ai.load_golden_manifest(gm_ok)
    assert parsed == {".hidden/b.py": "b" * 64, "a.py": "a" * 64}

    # 2. Traversal path rejected
    gm_trav = tmp_path / "g_trav.json"
    gm_trav.write_text(
        json.dumps({"files": {"../evil.py": "c" * 64}}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="invalid paths"):
        ai.load_golden_manifest(gm_trav)

    # 3. Duplicate normalized keys (./a.py and a.py) rejected
    gm_dup = tmp_path / "g_dup.json"
    gm_dup.write_text(
        json.dumps({"files": {"./a.py": "a" * 64, "a.py": "d" * 64}}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        ai.load_golden_manifest(gm_dup)

    # 4. Raw duplicate JSON keys rejected
    gm_raw_dup = tmp_path / "g_raw_dup.json"
    gm_raw_dup.write_text(
        '{"files": {"a.py": "' + "a" * 64 + '", "a.py": "' + "b" * 64 + '"}}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate"):
        ai.load_golden_manifest(gm_raw_dup)

    # 5. Drive / UNC / absolute paths rejected
    for bad_path in ("/etc/passwd", "C:/Windows/win.ini", "\\\\server\\share\\x.py"):
        norm, err = ai.validate_rel_path(bad_path)
        assert norm is None and err is not None


def test_all_7_anomaly_categories_detected_and_block_reconciled(tmp_path: Path):
    # 1. missing
    s1, _ = _make_clean_staging(tmp_path / "c1", included_count=3, excluded_count=2)
    (s1 / "mod_00.py").unlink()
    inv1 = ai.build_applied_inventory(s1)
    assert inv1["reconciled"] is False and "mod_00.py" in inv1["anomalies"]["missing"]

    # 2. unexpected
    s2, _ = _make_clean_staging(tmp_path / "c2", included_count=3, excluded_count=2)
    (s2 / "extra_rogue.txt").write_text("rogue", encoding="utf-8")
    inv2 = ai.build_applied_inventory(s2)
    assert inv2["reconciled"] is False and "extra_rogue.txt" in inv2["anomalies"]["unexpected"]

    # 3. modified
    s3, _ = _make_clean_staging(tmp_path / "c3", included_count=3, excluded_count=2)
    (s3 / "mod_00.py").write_text("changed", encoding="utf-8")
    inv3 = ai.build_applied_inventory(s3)
    assert inv3["reconciled"] is False and "mod_00.py" in inv3["anomalies"]["modified"]

    # 4. duplicate & 5. invalid_path (in golden manifest)
    s4, _ = _make_clean_staging(tmp_path / "c4", included_count=2, excluded_count=1)
    m4 = tmp_path / "c4" / "bad_golden.json"
    m4.write_text(
        json.dumps(
            {
                "files": {
                    "./mod_00.py": ai.sha256_file(s4 / "mod_00.py"),
                    "mod_00.py": ai.sha256_file(s4 / "mod_00.py"),
                    "../escape.py": "a" * 64,
                }
            }
        ),
        encoding="utf-8",
    )
    inv4 = ai.build_applied_inventory(s4, golden_manifest_path=m4)
    assert inv4["reconciled"] is False
    assert "mod_00.py" in inv4["anomalies"]["duplicate"]
    assert any("../escape.py" in x for x in inv4["anomalies"]["invalid_path"])

    # 6. unexpected_link
    s6, _ = _make_clean_staging(tmp_path / "c6", included_count=2, excluded_count=1)
    ext = tmp_path / "c6_ext"
    ext.mkdir()
    assert _try_make_dir_junction_or_symlink(s6 / "linked_sub", ext)
    inv6 = ai.build_applied_inventory(s6)
    assert inv6["reconciled"] is False
    assert "linked_sub" in inv6["anomalies"]["unexpected_link"]

    # 7. unknown_provenance (tampered extra_applied MANIFEST.sha256 vs JSON golden)
    s7, _ = _make_clean_staging(tmp_path / "c7", included_count=2, excluded_count=1)
    golden_entries = ai.load_golden_manifest(s7 / "MANIFEST.sha256")
    m7 = tmp_path / "c7" / "golden.json"
    m7.write_text(json.dumps({"files": golden_entries}), encoding="utf-8")
    (s7 / "MANIFEST.sha256").write_text("0" * 64 + "  fake.py\n", encoding="utf-8")
    inv7 = ai.build_applied_inventory(s7, golden_manifest_path=m7)
    assert inv7["reconciled"] is False
    assert len(inv7["anomalies"]["unknown_provenance"]) >= 1
    assert set(inv7["anomalies"].keys()) == set(ai.ANOMALY_CATEGORIES)


# ---------------------------------------------------------------------------
# Probe A14 & II.1 — rollback_applied_tree P0 Data Safety
# ---------------------------------------------------------------------------

def test_probe_a14_rollback_blocks_traversal_drive_unc_and_absolute(tmp_path: Path):
    staging, files = _make_clean_staging(tmp_path, included_count=4, excluded_count=2)
    target = tmp_path / "target"
    dest = target / "staging_integrated"
    inv = ai.apply_staging_tree(staging, dest)

    # Plant hash-matching file outside target_root
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_file = outside / "mod_00.py"
    outside_file.write_bytes(files["mod_00.py"])

    # Traversal via staging_dir_name MUST raise ValueError and preserve outside file
    for bad_dir in (
        "../outside",
        "..\\outside",
        str(outside),
        "C:/Windows/Temp",
        "\\\\server\\share\\staging",
        ".",
        "",
    ):
        with pytest.raises(ValueError):
            ai.rollback_applied_tree(target, inv, staging_dir_name=bad_dir)
    assert outside_file.exists(), "outside file MUST NEVER be deleted"


def test_rollback_refuses_junction_and_symlink_escape(tmp_path: Path):
    staging, _ = _make_clean_staging(tmp_path, included_count=3, excluded_count=1)
    # Add a subdir file to staging so we can replace the subdir with a junction
    sub_file = staging / "sub" / "victim.py"
    sub_file.parent.mkdir(parents=True, exist_ok=True)
    sub_content = b"# victim payload\n"
    sub_file.write_bytes(sub_content)
    # Rebuild manifest with sub/victim.py included
    entries = ai.load_golden_manifest(staging / "MANIFEST.sha256")
    entries["sub/victim.py"] = hashlib.sha256(sub_content).hexdigest()
    (staging / "MANIFEST.sha256").write_text(
        "\n".join(f"{h}  {r}" for r, h in sorted(entries.items())) + "\n",
        encoding="utf-8",
    )

    target = tmp_path / "target"
    dest = target / "staging_integrated"
    inv = ai.apply_staging_tree(staging, dest)

    # Create outside dir with hash-matching victim.py and replace dest/sub with junction
    outside_sub = tmp_path / "outside_sub"
    outside_sub.mkdir()
    outside_victim = outside_sub / "victim.py"
    outside_victim.write_bytes(sub_content)

    (dest / "sub" / "victim.py").unlink()
    (dest / "sub").rmdir()
    assert _try_make_dir_junction_or_symlink(dest / "sub", outside_sub)

    with pytest.raises(ValueError, match="symlink|reparse"):
        ai.rollback_applied_tree(target, inv)
    assert outside_victim.exists(), "junction target outside root MUST NEVER be deleted"

    # Also test file-level symlink if OS allows unprivileged file symlinks
    file_link = tmp_path / "file_sym_test"
    file_link.mkdir()
    t2 = file_link / "target"
    d2 = t2 / "staging_integrated"
    inv2 = ai.apply_staging_tree(staging, d2)
    ext_f = file_link / "ext_mod.py"
    ext_f.write_bytes((d2 / "mod_00.py").read_bytes())
    (d2 / "mod_00.py").unlink()
    if _try_make_file_symlink(d2 / "mod_00.py", ext_f):
        with pytest.raises(ValueError, match="symlink|reparse"):
            ai.rollback_applied_tree(t2, inv2)
        assert ext_f.exists()


def test_rollback_preserves_externally_modified_and_unknown_files(tmp_path: Path):
    staging, _ = _make_clean_staging(tmp_path, included_count=4, excluded_count=2)
    target = tmp_path / "target"
    dest = target / "staging_integrated"
    inv = ai.apply_staging_tree(staging, dest)

    # Externally modify one applied file and plant an unknown user file
    (dest / "mod_00.py").write_text("# user edited outside session\n", encoding="utf-8")
    (dest / "user_unknown.txt").write_text("do not delete me\n", encoding="utf-8")

    res = ai.rollback_applied_tree(target, inv)
    assert res["ok"] is False
    assert res["mismatch"] == ["mod_00.py"]
    assert (dest / "mod_00.py").read_text(encoding="utf-8") == "# user edited outside session\n"
    assert (dest / "user_unknown.txt").read_text(encoding="utf-8") == "do not delete me\n"
    # Clean applied files (3 remaining + MANIFEST.sha256 = 4) were removed
    assert res["removed"] == len(inv["applied_files"]) - 1


# ---------------------------------------------------------------------------
# Probes A15, A16 & III.1 / D-07 — Structured Bound Owner Sign-off
# ---------------------------------------------------------------------------

def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def _base_readiness_rows() -> list[dict[str, str]]:
    rows = []
    for i in range(1, 19):
        fn = {3: "Custom Look cube", 7: "EXIF MakerNote"}.get(i, f"feature {i}")
        st = "intake_ready_synthetic" if i in (3, 7) else "synthetic"
        rows.append({"id": f"ID{i:02d}", "function": fn, "status": st})
    return rows


def test_probe_a15_a16_and_d07_substring_smuggling_rejected(tmp_path: Path):
    clean_staging, _ = _make_clean_staging(tmp_path)
    snap = gate02.make_synthetic_snapshot(tmp_path / "snap_smuggle", variant="go")
    ckpt = "a" * 40
    msha = ai.sha256_file(clean_staging / "MANIFEST.sha256")

    # Smuggle "OWNER_SIGNED_OFF" into notes and function columns without dedicated column
    rows = _base_readiness_rows()
    for r in rows:
        r["notes"] = "OWNER_SIGNED_OFF"
    _write_csv(
        snap / "phase19_18_features_readiness.csv",
        ["id", "function", "status", "notes"],
        rows,
    )
    report = gate02.intake(
        snap,
        do_import=True,
        full_dry_run=False,
        staging_root=clean_staging,
        expected_checkpoint_sha=ckpt,
    )
    by = {c["check"]: c for c in report["checks"]}
    assert report["verdict"] == "NO-GO"
    assert by["owner_sign_off"]["ok"] is False
    assert by["dry_run_merge_apply"]["ok"] is True
    assert by["rollback_dry_run_temp"]["ok"] is True


def test_d07_owner_signoff_strict_binding_matrix(tmp_path: Path):
    ckpt = "1234567890abcdef1234567890abcdef12345678"
    msha = "f" * 64
    scope = "GATE-02-INTAKE"

    def make_rows(
        approval="OWNER_SIGNED_OFF",
        signer="TEST_MOCK_SIGNER",
        c=ckpt,
        m=msha,
        sc=scope,
    ):
        rows = _base_readiness_rows()
        for r in rows:
            r["owner_sign_off"] = approval
            r["sign_off_signer"] = signer
            r["sign_off_checkpoint_sha"] = c
            r["sign_off_manifest_sha256"] = m
            r["sign_off_scope"] = sc
        return rows

    cols = [
        "id",
        "function",
        "status",
        "owner_sign_off",
        "sign_off_signer",
        "sign_off_checkpoint_sha",
        "sign_off_manifest_sha256",
        "sign_off_scope",
    ]

    # Draft/pending rejected
    ok, _ = gate02.verify_owner_sign_off(
        make_rows(approval="DRAFT_PENDING_OWNER_SIGN_OFF"), cols, ckpt, msha, scope
    )
    assert ok is False

    # Partial substring in dedicated column rejected
    ok, _ = gate02.verify_owner_sign_off(
        make_rows(approval="prefix OWNER_SIGNED_OFF suffix"), cols, ckpt, msha, scope
    )
    assert ok is False

    # Disallowed/empty signer rejected
    for bad_signer in ("", "AI", "TBD", "pending", "draft"):
        ok, _ = gate02.verify_owner_sign_off(
            make_rows(signer=bad_signer), cols, ckpt, msha, scope
        )
        assert ok is False

    # Mismatched checkpoint SHA rejected
    ok, _ = gate02.verify_owner_sign_off(
        make_rows(c="0" * 40), cols, ckpt, msha, scope
    )
    assert ok is False

    # Mismatched manifest SHA-256 rejected
    ok, _ = gate02.verify_owner_sign_off(
        make_rows(m="0" * 64), cols, ckpt, msha, scope
    )
    assert ok is False

    # Mismatched scope rejected
    ok, _ = gate02.verify_owner_sign_off(
        make_rows(sc="WRONG-SCOPE"), cols, ckpt, msha, scope
    )
    assert ok is False

    # Missing expected checkpoint SHA -> fail-closed
    ok, _ = gate02.verify_owner_sign_off(make_rows(), cols, None, msha, scope)
    assert ok is False

    # Exact structured match with mock test signer (not William) -> True
    ok, detail = gate02.verify_owner_sign_off(make_rows(), cols, ckpt, msha, scope)
    assert ok is True and "TEST_MOCK_SIGNER" in detail


# ---------------------------------------------------------------------------
# Native Windows portable_lock verification
# ---------------------------------------------------------------------------

def test_portable_lock_cross_process_and_invalid_timeouts_windows(tmp_path: Path):
    lockp = tmp_path / "xproc.lock"
    for bad in (-1, float("nan"), float("inf"), True, "1"):
        with pytest.raises(Exception):
            pl.acquire_lock_fd(tmp_path / "bad.lock", timeout_s=bad)

    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            (
                f"import sys, time; sys.path.insert(0, {str(S8_ROOT)!r}); "
                f"import portable_lock as p; "
                f"fd = p.acquire_lock_fd({str(lockp)!r}, timeout_s=2.0); "
                f"print('HELD', flush=True); time.sleep(0.8); p.release_lock_fd(fd)"
            ),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        text=True,
    )
    try:
        assert holder.stdout is not None
        line = holder.stdout.readline().strip()
        assert line == "HELD"
        t0 = time.monotonic()
        with pytest.raises(TimeoutError):
            with pl.portable_file_lock(lockp, timeout_s=0.2, poll_interval_s=0.01):
                pass
        assert time.monotonic() - t0 >= 0.15
    finally:
        holder.wait(timeout=5)

    # After holder exits, lock is acquirable again
    with pl.portable_file_lock(lockp, timeout_s=1.0) as fd:
        assert fd >= 0


def test_probe_b7_replaced_lock_inode_prevents_split_brain(tmp_path: Path):
    """Probe B7: replacing/unlinking lock file while held must not allow split-brain."""
    lockp = tmp_path / "b7.lock"
    replacement = tmp_path / "b7_replacement.lock"
    replacement.write_bytes(b"new-inode")

    with pl.portable_file_lock(lockp, timeout_s=1.0) as fd1:
        assert pl.verify_lock_held(lockp, fd1) is True

        # Attempt to unlink or replace the lock file while fd1 holds it.
        # On Windows, OS sharing semantics reject unlink/replace with PermissionError.
        # On POSIX, os.replace succeeds; our path-lock registry + verify_lock_held
        # still prevent a second acquirer from obtaining a split-brain lock.
        replaced = False
        try:
            os.replace(replacement, lockp)
            replaced = True
        except PermissionError:
            replaced = False

        if replaced:
            assert pl.verify_lock_held(lockp, fd1) is False
        else:
            assert pl.verify_lock_held(lockp, fd1) is True

        # Regardless of OS, a second acquirer MUST be blocked (no split-brain)
        with pytest.raises(TimeoutError):
            with pl.portable_file_lock(lockp, timeout_s=0.15, poll_interval_s=0.01):
                pass

    # After holder releases, lock is acquirable again cleanly
    with pl.portable_file_lock(lockp, timeout_s=1.0) as fd2:
        assert fd2 >= 0
        assert pl.verify_lock_held(lockp, fd2) is True
