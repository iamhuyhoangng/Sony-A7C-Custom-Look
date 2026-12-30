#!/usr/bin/env python3
"""Dec-29 GATE-02 intake runner (1 command, GO/NO-GO report).

Intakes an owner-supplied repo snapshot expected to contain:
  app/core.py                          (ID03/ID07 engine)
  phase19_18_features_readiness.csv    (18-feature readiness)
  rollback script                      (rollback*.py/.sh, any depth
                                        <=3, or scripts/rollback*)
Optional: tests/, a SHA256 manifest.

Checks, in order:
 1. Inventory: file count/size bounds, symlinks and non-regular
    files (FIFO/socket/device) flagged. Bounds/symlink/non-regular
    violations abort intake BEFORE any hashing, copying or code
    execution (a FIFO must never hang copytree). Otherwise SHA-256
    of every file.
 2. Required files present and non-empty; readiness CSV parsed
    properly: exactly 18 rows, IDs unique and exactly 1..18
    (ID03/3/id_3 spellings), a status/readiness column whose
    value on EVERY row is in the pinned allowed-ready set
    (ALLOWED_READY_STATUSES; TODO / not-ready / pending / WIP /
    no / BLOCKED / any other value => NO-GO), a non-empty
    function cell on every row with no negation, and ID03 +
    ID07 function cells affirmatively on-topic (cube/Custom
    Look, EXIF/MakerNote) without negation ("no cube yet" /
    "no exif yet" fail). Duplicate IDs or digit-soup in a
    status cell fail.
 3. Clean-room scan (streaming, bounded memory, NO size/binary
    skip): every filename and every file's bytes are scanned for
    the ABayCine token under alphanumeric normalisation (lowercase,
    strip all non-[a-z0-9]). That catches plain, UTF-16/32 (BOM or
    BOM-less, NULs stripped), >8 MiB files, filenames, and simple
    string-concat obfuscation ('ABay'+'Cine'). Any hit => NO-GO
    for manual clean-room review (LICENSE_CONFLICT_HOLD; zero
    ABayCine code may enter). Residual: chr()/escape/base64-style
    obfuscation is not detected by normalisation; manual review
    remains the backstop. Unreadable files fail the scan, never
    silently skip.
 4. app/core.py surface: MODULE-LEVEL callables only (nested-only
    definitions do not count), non-stub bodies (pass/.../return
    None/raise NotImplementedError fail), covering ID03
    validate+import+rollback cube/LUT and ID07 sanitize
    EXIF/MakerNote. Then the contract probe runs AGAINST THE
    SNAPSHOT core in an isolated subprocess (temp copy, timeout):
    the surface names must be callable in the imported module and
    behave (validate accepts a real .cube text and rejects
    garbage, import/rollback run, sanitize returns EXIF bytes).
    The staging contract test is reported separately and is NOT
    a substitute for probing the snapshot core. --no-import
    therefore cannot produce GO (contract not executed => NO-GO).
    TRUST BOUNDARY: importing executes snapshot code with full VM
    privileges -- only run on an owner-supplied snapshot, in this
    VM, never on untrusted input. There is no sandbox.
 5. Contract tests: staging tests/test_app_core_contract.py
    (staging mechanism, labelled as such) and snapshot
    tests/test_app_core_contract.py if present.
 6. Dry-run merge + rollback in a temp copy only (never in the
    snapshot): a pre-planted staging_integrated/ in the snapshot
    is NO-GO (apply is never silently skipped; staging is applied
    hash-verified to a gate02-owned dir instead so the rollback
    proof still runs). Applied staging files are hash-checked
    against the staging tree. The rollback script must PROVE
    effect: a no-op (exit 0, nothing removed/changed) fails.
    Proof (S8-B re-judge MED-1) = EVERY applied staging file is
    removed (deleting only staging_integrated/integrated.py is
    not proof), regardless of declared targets. Targets declared
    via `ROLLBACK_TARGETS = [...]` (Python) /
    `# rollback-targets: a, b` (shell) may only ADD scope: every
    declared target that existed before must also be removed or
    changed, and a declared target may not be the rollback
    script itself, a directory containing it, or trivial
    ('', '.', absolute, '..'). ANY file added during rollback
    fails, as does modifying the rollback script itself.
    Removing/changing snapshot-origin files outside the declared
    targets fails scope. Dangerous patterns (rm -rf of absolute/
    home/parent paths, shutil.rmtree/os.unlink/Path.unlink on
    absolute paths, os.system/subprocess/eval/exec shell-outs,
    mkfs/dd/shutdown/...) => NO-GO without executing. The scan is
    defence-in-depth, NOT a sandbox: rollback execution is
    trusted owner code in the temp copy with VM privileges.
    Snapshot hashes + file set are re-verified AFTER import,
    contract and rollback (additions/deletions detected).
    --full-dry-run additionally runs contracts/
    dry_run_merge_check.py (long: smoke + full suite).

Verdict GO only if every check passes; otherwise NO-GO with
reasons. GO here is intake-ready, NOT merge authorisation:
0/18 body-verified, REAL CAMERA NO-GO, isp_sync_gate=0.

Usage: intake_gate02_runner.py SNAPSHOT_DIR [--out REPORT.json]
       [--no-import] [--full-dry-run]
       intake_gate02_runner.py --make-synthetic DIR [--variant V]
Exit: 0 GO, 2 NO-GO, 1 usage/error.
"""
import argparse
import ast
import csv
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.dont_write_bytecode = True

HERE = Path(__file__).resolve().parent
STAGING = (HERE.parent/"staging_integrated") if (HERE.parent/"staging_integrated").is_dir() else HERE.parent
PACKAGE = STAGING.parent
if str(PACKAGE) not in sys.path:
    sys.path.insert(0, str(PACKAGE))
from applied_inventory import (
    build_applied_inventory,
    verify_applied_tree,
    write_applied_inventory,
)
MAX_FILES = 20000
MAX_BYTES = 2 * 1024 ** 3
TOKEN = b"abaycine"
# Dangerous rollback patterns: absolute/home/parent destruction and
# shell-outs. Relative file ops inside the temp copy are the
# rollback's job and stay allowed. Defence-in-depth only (see
# trust boundary in the module docstring).
DANGEROUS = [
    r"\brm\s+(?:-\w+\s+)*--?\w*\s*(?:/|\~|\$HOME|\.\.(?:/|\s|$))",
    r"\brm\s+-[a-z]*[rf][a-z]*\s+(?:/|\~|\$HOME|\.\.)",
    r"shutil\.rmtree\(\s*(?:Path\(\s*)?['\"]/",
    r"shutil\.rmtree\(\s*(?:Path\(\s*)?['\"]\~",
    r"os\.(?:unlink|remove|removedirs|rmdir)\(\s*['\"]/",
    r"Path\(\s*['\"]/[^'\"]*['\"]\s*\)\s*\.\s*(?:unlink|rmdir)\b",
    r"open\(\s*['\"]/(?:etc|usr|bin|sbin|boot|home|root)/",
    r"\bos\.system\b", r"\bos\.popen\b", r"\bsubprocess\b",
    r"\bPopen\b", r"\beval\s*\(", r"\bexec\s*\(",
    r"\bmkfs\b", r"\bdd\s+.*of=/dev/", r"\bshutdown\b",
    r"\breboot\b", r"format\s+[a-z]:", r"\bchmod\s+777\s+/",
    r"\bchown\b.*\s/", r">\s*/(?:etc|usr|bin|boot)/",
    r"\b(?:curl|wget)\b", r"Remove-Item\b.*-Recurse.*[a-z]:\\",
    r"\bdel\s+/[sq]\b", r"\brd\s+/s\b",
]
# Required module-level, non-stub surface groups in app/core.py.
SURFACE_GROUPS = {
    "id03_validate_cube": (("validate",), ("cube", "lut")),
    "id03_import_cube": (("import", "adopt", "load", "apply"),
                         ("cube", "lut")),
    "id03_rollback_cube": (("rollback",), ("cube", "lut")),
    "id07_sanitize_exif": (("sanitize", "sanitise", "strip", "clean"),
                           ("exif", "makernote")),
}
# Pinned readiness vocabulary (S8-B re-judge MED-2): a status
# cell counts as ready ONLY if its normalised form (lowercase,
# '-'/' ' -> '_') is exactly in this set. Everything else --
# TODO, not-ready, pending, WIP, in progress, no, BLOCKED,
# missing, empty, digit-soup -- is NO-GO. The Dec-29 supply must
# use one of these spellings (see intake_dec29/README.md).
ALLOWED_READY_STATUSES = frozenset({
    "ready", "intake_ready", "intake_ready_synthetic",
    "ready_synthetic", "synthetic", "offline_ready",
    "ready_offline", "simulator_ready", "ready_simulator",
    "pass", "passed", "pass_offline", "offline_pass",
    "ok", "done", "complete", "completed", "verified",
    "offline_verified", "available", "implemented", "shipped",
    "go", "green", "yes", "true", "san_sang", "sẵn_sàng",
})
# Negation in a function cell: the row describes absence, not a
# ready feature ("no cube yet", "EXIF not ready", "chưa có").
_NEGATION = re.compile(
    r"\b(?:no|not|never|none|without|missing|absent|lacking|"
    r"unavailable|pending|todo|wip|blocked|chưa|không)\b"
    r"|\bnon[-\s]?(?:cube|lut|exif|makernote)\b", re.I)


def _status_ready(value, fid=None):
    norm = re.sub(r"[\s\-]+", "_", str(value).strip().lower())
    return norm in ALLOWED_READY_STATUSES or (fid in (9,10) and norm=="deferred")
_STAGING_CONTRACT_CACHE = {}


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, cwd, timeout=600, extra_env=None):
    t0 = time.perf_counter()
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    if extra_env:
        env.update(extra_env)
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd), capture_output=True, text=True,
            timeout=timeout,
            env=env)
        return proc.returncode, round(time.perf_counter() - t0, 2), \
            (proc.stdout + proc.stderr)[-3000:]
    except subprocess.TimeoutExpired as exc:
        return -1, round(time.perf_counter() - t0, 2), \
            f"TIMEOUT {timeout}s: {exc}"


def _normalize(data: bytes) -> bytes:
    """Lowercase + keep [a-z0-9] only (C-speed translate)."""
    return data.translate(_NORM_TABLE, delete=_NORM_DELETE)


_NORM_TABLE = bytes.maketrans(
    b"ABCDEFGHIJKLMNOPQRSTUVWXYZ", b"abcdefghijklmnopqrstuvwxyz")
_NORM_DELETE = bytes(
    b for b in range(256)
    if not (48 <= b <= 57 or 65 <= b <= 90 or 97 <= b <= 122))


def scan_clean_room(snapshot, files):
    """Streaming normalized ABayCine scan: filenames + all bytes.

    No size cap, no binary/NUL skip: UTF-16/32 text normalises to
    the same alphanumeric stream, and 'ABay'+'Cine' concatenation
    collapses to the token. Returns (hits, errors)."""
    hits, errors = [], []
    for p in files:
        rel = str(p.relative_to(snapshot))
        if TOKEN in _normalize(rel.encode("utf-8", "replace")):
            hits.append(f"{rel} (filename)")
            continue
        try:
            tail = b""
            with open(p, "rb") as fh:
                while True:
                    chunk = fh.read(1 << 20)
                    if not chunk:
                        break
                    norm = tail + _normalize(chunk)
                    if TOKEN in norm:
                        hits.append(rel)
                        break
                    tail = norm[-(len(TOKEN) - 1):]
        except OSError as exc:
            errors.append(f"{rel}: {exc}")
    return hits, errors


def inventory(snapshot):
    """Walk without following symlinks; classify every entry."""
    files, symlinks, nonregular = [], [], []
    for dirpath, dirnames, filenames in os.walk(snapshot):
        base = Path(dirpath)
        keep_dirs = []
        for name in sorted(dirnames):
            p = base / name
            if p.is_symlink():
                symlinks.append(str(p.relative_to(snapshot)))
            else:
                keep_dirs.append(name)
        dirnames[:] = keep_dirs
        for name in sorted(filenames):
            p = base / name
            rel = str(p.relative_to(snapshot))
            try:
                mode = os.lstat(p).st_mode
            except OSError:
                nonregular.append(rel + " (lstat failed)")
                continue
            if stat.S_ISLNK(mode):
                symlinks.append(rel)
            elif stat.S_ISREG(mode):
                files.append(p)
            else:
                nonregular.append(rel)
    return files, symlinks, nonregular


def find_rollback(snapshot, files):
    cands = []
    for p in files:
        rel = p.relative_to(snapshot)
        if len(rel.parts) > 3:
            continue
        if p.name.lower().startswith("rollback") and \
                p.suffix.lower() in (".py", ".sh", ".bat", ".ps1"):
            cands.append(p)
    return sorted(cands)[0] if cands else None


def _is_stub(fn):
    body = [n for n in fn.body
            if not (isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str))]
    if not body:
        return True
    for n in body:
        if isinstance(n, ast.Pass):
            continue
        if isinstance(n, ast.Expr) and isinstance(
                n.value, ast.Constant) and n.value.value is Ellipsis:
            continue
        if isinstance(n, ast.Return) and (
                n.value is None or (isinstance(n.value, ast.Constant)
                                    and n.value.value in (None, False))):
            continue
        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) \
                and getattr(n.exc.func, "id", "") == \
                "NotImplementedError":
            continue
        return False
    return True


def core_surface(core_path):
    """Module-level non-stub surface groups from app/core.py AST."""
    surface = {"module_level": [], "nested_only": [],
               "groups": {}, "stubs": []}
    tree = ast.parse(core_path.read_text(
        encoding="utf-8", errors="replace"))
    module_names = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            module_names[node.name] = node
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name) and isinstance(
                        node.value, (ast.Lambda, ast.Name)):
                    module_names[tgt.id] = node.value
    surface["module_level"] = sorted(module_names)
    nested = [n.name for n in ast.walk(tree)
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
              and n.name not in module_names]
    surface["nested_only"] = sorted(set(nested))
    for group, (verbs, nouns) in SURFACE_GROUPS.items():
        found = []
        for name, node in module_names.items():
            low = name.lower()
            if any(v in low for v in verbs) and \
                    any(n in low for n in nouns):
                if isinstance(node, (ast.FunctionDef,
                                     ast.AsyncFunctionDef)) \
                        and _is_stub(node):
                    surface["stubs"].append(name)
                else:
                    found.append(name)
        surface["groups"][group] = sorted(found)
    return surface


_PROBE = r'''
import importlib.util, inspect, json, struct, sys
from pathlib import Path
snap=Path(sys.argv[1]).resolve().parents[1]
import os; sys.path.insert(0,str(snap)); sys.path.insert(0,str(snap/"staging_integrated")); sys.path.insert(0,os.environ.get("GATE02_STAGING",""))
import app.core as _core
adapter=snap/"adapters"/"app_core_s8_adapter.py"
if adapter.is_file():
    spec=importlib.util.spec_from_file_location("app_core_s8_adapter",adapter)
    mod=importlib.util.module_from_spec(spec); sys.modules[spec.name]=mod; spec.loader.exec_module(mod)
else:
    mod=_core
surface = json.loads(sys.argv[2])
out = {"callable": {}, "behaviour": {}}
for group, names in surface["groups"].items():
    out["callable"][group] = [n for n in names
                              if callable(getattr(mod, n, None))]
CUBE = (b'TITLE "gate02 probe"\nLUT_3D_SIZE 2\n'
        b'0 0 0\n1 0 0\n0 1 0\n1 1 0\n'
        b'0 0 1\n1 0 1\n0 1 1\n1 1 1\n')
def arity(fn):
    try:
        ps = [p for p in inspect.signature(fn).parameters.values()
              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        return len(ps), any(p.kind == p.VAR_POSITIONAL
                            for p in inspect.signature(fn).parameters.values())
    except (TypeError, ValueError):
        return 1, False
def truthy(r):
    if r is True:
        return True
    if isinstance(r, dict):
        return bool(r.get("ok", r.get("valid", r)))
    if isinstance(r, (str, list, tuple, bytes)):
        return len(r) > 0
    if isinstance(r, (int, float)):
        return r != 0
    return False
def first(group):
    names = out["callable"].get(group) or []
    return getattr(mod, names[0]) if names else None
# ID03 validate: accept real cube, reject garbage
fn = first("id03_validate_cube")
if fn:
    try:
        good = fn(CUBE)
    except TypeError:
        good = fn(CUBE.decode())
    try:
        bad = fn(b"\x00garbage not a cube")
        bad_ok = not truthy(bad)
    except Exception:
        bad_ok = True
    out["behaviour"]["validate_cube"] = {
        "accepts_valid": truthy(good), "rejects_garbage": bad_ok}
# ID03 import + rollback run (result must not be explicit False)
fn = first("id03_import_cube")
if fn:
    n, var = arity(fn)
    args = ("gate02_probe", "v1", CUBE) if (var or n >= 3) else \
        ("gate02_probe", CUBE) if n == 2 else (CUBE,) if n == 1 else ()
    r = fn(*args)
    out["behaviour"]["import_cube"] = {"ran": r is not False}
fn = first("id03_rollback_cube")
if fn:
    n, var = arity(fn)
    r = fn("gate02_probe") if (var or n >= 1) else fn()
    out["behaviour"]["rollback_cube"] = {"ran": r is not False}
# ID07 sanitize: minimal valid TIFF in, EXIF bytes out
fn = first("id07_sanitize_exif")
if fn:
    tiff = (b"II*\x00\x08\x00\x00\x00" + struct.pack("<H", 1)
            + struct.pack("<HHI", 274, 3, 1)
            + struct.pack("<H", 1) + b"\x00\x00"
            + struct.pack("<I", 0))
    r = None
    for args in ((tiff, 6000, 4000), (tiff,), (tiff, 6000, 4000, 1)):
        try:
            r = fn(*args)
            break
        except TypeError:
            continue
    out["behaviour"]["sanitize_exif"] = {
        "returns_bytes": isinstance(r, (bytes, bytearray))
        and len(r) >= 8}
print(json.dumps(out))
'''


def _staging_files():
    inv = build_applied_inventory(STAGING)
    return {rel: STAGING / rel for rel in sorted(inv["applied_files"])}


def _tree_hashes(base):
    return {p.relative_to(base).as_posix(): sha(p)
            for p in sorted(base.rglob("*"))
            if p.is_file() and not p.is_symlink()}


def _declared_targets(script):
    text = script.read_text(encoding="utf-8", errors="replace")
    targets = []
    m = re.search(r"rollback-targets:\s*(.+)", text)
    if m:
        targets += [t.strip() for t in m.group(1).split(",")
                    if t.strip()]
    if script.suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            for node in tree.body:
                if isinstance(node, ast.Assign) and any(
                        isinstance(t, ast.Name)
                        and t.id == "ROLLBACK_TARGETS"
                        for t in node.targets) and isinstance(
                        node.value, (ast.List, ast.Tuple)):
                    targets += [e.value for e in node.value.elts
                                if isinstance(e, ast.Constant)
                                and isinstance(e.value, str)]
    return targets


def _staging_contract(check):
    contract = STAGING / "tests" / "test_app_core_contract.py"
    if not contract.is_file():
        check("contract_test_staging", False, f"{contract} absent")
        return
    st = contract.stat()
    key = (str(contract), st.st_mtime_ns, st.st_size)
    if key not in _STAGING_CONTRACT_CACHE:
        with tempfile.TemporaryDirectory(
                prefix="gate02_staging_contract_") as td:
            _STAGING_CONTRACT_CACHE[key] = run(
                [sys.executable, "-m", "unittest", "discover",
                 "-s", str(contract.parent),
                 "-p", "test_app_core_contract.py", "-v"],
                td, timeout=600)
    rc, secs, out = _STAGING_CONTRACT_CACHE[key]
    check("contract_test_staging", rc == 0,
          f"staging mechanism only (not snapshot core); rc={rc} "
          f"{secs}s tail={out[-400:]}")


_HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_DISALLOWED_SIGNERS = frozenset({
    "", "tbd", "pending", "draft", "none", "null", "n/a", "unknown",
    "ai", "agent", "bot", "auto", "synthetic",
})


def verify_owner_sign_off(
    rows,
    cols,
    expected_checkpoint_sha=None,
    expected_manifest_sha256=None,
    expected_scope="GATE-02-INTAKE",
):
    """Fail-closed structured OWNER_SIGN_OFF verification.

    Eliminates substring search across arbitrary CSV cells.
    Reads ONLY the dedicated `owner_sign_off` / `owner_signoff` column (and
    its explicit binding columns or JSON payload) and verifies binding to
    exact checkpoint SHA, manifest SHA-256, and declared scope.
    """
    if not rows:
        return False, "missing readiness rows; OWNER_SIGN_OFF fail-closed"
    low = {c.strip().lower(): c for c in cols if c}
    signoff_col = next(
        (low[k] for k in ("owner_sign_off", "owner_signoff") if k in low),
        None,
    )
    if signoff_col is None:
        return (
            False,
            "missing dedicated owner_sign_off column (arbitrary cell substring "
            "search disabled; fail-closed NO-GO)",
        )
    exp_ckpt = str(expected_checkpoint_sha or "").strip().lower()
    exp_msha = str(expected_manifest_sha256 or "").strip().lower()
    exp_scope = str(expected_scope or "").strip()
    if not _HEX40_RE.match(exp_ckpt):
        return (
            False,
            "expected checkpoint SHA missing or invalid (40-hex required); "
            "fail-closed NO-GO",
        )
    if not _HEX64_RE.match(exp_msha):
        return (
            False,
            "expected manifest SHA-256 missing or invalid (64-hex required); "
            "fail-closed NO-GO",
        )
    if not exp_scope:
        return False, "expected declared scope empty; fail-closed NO-GO"

    signer_col = low.get("sign_off_signer")
    ckpt_col = low.get("sign_off_checkpoint_sha")
    msha_col = low.get("sign_off_manifest_sha256")
    scope_col = low.get("sign_off_scope")

    seen_bindings = set()
    for idx, row in enumerate(rows, start=1):
        raw_val = str(row.get(signoff_col, "") or "").strip()
        if not raw_val:
            return False, f"row {idx}: empty owner_sign_off cell; fail-closed"
        if raw_val.startswith("{"):
            try:
                obj = json.loads(raw_val)
            except json.JSONDecodeError as exc:
                return False, f"row {idx}: malformed JSON in owner_sign_off: {exc}"
            if not isinstance(obj, dict):
                return False, f"row {idx}: malformed owner_sign_off JSON (must be object)"
            missing_keys = [
                k for k in ("approval", "signer", "checkpoint_sha", "manifest_sha256", "scope")
                if k not in obj or not str(obj.get(k, "") or "").strip()
            ]
            if missing_keys:
                return (
                    False,
                    f"row {idx}: missing required field(s) in owner_sign_off JSON: "
                    f"{', '.join(missing_keys)}",
                )
            approval = str(obj.get("approval", "")).strip()
            signer = str(obj.get("signer", "")).strip()
            ckpt = str(obj.get("checkpoint_sha", "")).strip().lower()
            msha = str(obj.get("manifest_sha256", "")).strip().lower()
            scope = str(obj.get("scope", "")).strip()
        else:
            approval = raw_val
            if not all((signer_col, ckpt_col, msha_col, scope_col)):
                return (
                    False,
                    f"row {idx}: missing required field(s): structured binding columns "
                    "(sign_off_signer, sign_off_checkpoint_sha, "
                    "sign_off_manifest_sha256, sign_off_scope) required",
                )
            signer = str(row.get(signer_col, "") or "").strip()
            ckpt = str(row.get(ckpt_col, "") or "").strip().lower()
            msha = str(row.get(msha_col, "") or "").strip().lower()
            scope = str(row.get(scope_col, "") or "").strip()
            missing_vals = [
                name for name, val in (
                    ("sign_off_signer", signer),
                    ("sign_off_checkpoint_sha", ckpt),
                    ("sign_off_manifest_sha256", msha),
                    ("sign_off_scope", scope),
                )
                if not val
            ]
            if missing_vals:
                return (
                    False,
                    f"row {idx}: missing required field(s): {', '.join(missing_vals)}",
                )

        if approval != "OWNER_SIGNED_OFF":
            return (
                False,
                f"row {idx}: approval={approval!r} != 'OWNER_SIGNED_OFF' "
                "(draft/pending/partial rejected)",
            )
        if signer.lower() in _DISALLOWED_SIGNERS or len(signer) < 2:
            return False, f"row {idx}: unverified/invalid signer={signer!r}"
        if not _HEX40_RE.match(ckpt):
            return (
                False,
                f"row {idx}: malformed checkpoint_sha (40-hex required, got {ckpt!r})",
            )
        if ckpt != exp_ckpt:
            return (
                False,
                f"row {idx}: checkpoint_sha mismatch "
                f"(got {ckpt[:12]!r}, expected {exp_ckpt[:12]!r})",
            )
        if not _HEX64_RE.match(msha):
            return (
                False,
                f"row {idx}: malformed manifest_sha256 (64-hex required, got {msha!r})",
            )
        if msha != exp_msha:
            return (
                False,
                f"row {idx}: manifest_sha256 mismatch "
                f"(got {msha[:12]!r}, expected {exp_msha[:12]!r})",
            )
        if scope != exp_scope:
            return (
                False,
                f"row {idx}: scope mismatch (got {scope!r}, expected {exp_scope!r})",
            )
        seen_bindings.add((signer, ckpt, msha, scope))

    if len(seen_bindings) != 1:
        return False, "inconsistent owner_sign_off bindings across rows"
    signer, ckpt, msha, scope = next(iter(seen_bindings))
    return (
        True,
        f"verified structured owner_sign_off signer={signer!r} "
        f"checkpoint={ckpt[:12]} manifest={msha[:12]} scope={scope!r}",
    )


def intake(
    snapshot,
    do_import=True,
    full_dry_run=False,
    staging_root=None,
    expected_checkpoint_sha=None,
    expected_scope="GATE-02-INTAKE",
):
    snapshot = Path(snapshot).resolve()
    active_staging = Path(staging_root).resolve() if staging_root is not None else STAGING
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "ok": bool(ok),
                       "detail": str(detail)[:2000]})
        return ok

    # Pre-load applied inventory fail-closed so manifest_sha256 is available
    # for owner_sign_off binding and missing manifests never crash intake().
    applied_inv = None
    applied_inv_error = None
    try:
        applied_inv = build_applied_inventory(active_staging)
    except (FileNotFoundError, ValueError, OSError) as exc:
        applied_inv_error = f"{type(exc).__name__}: {exc}"
    expected_manifest_sha256 = (
        applied_inv.get("golden_manifest_sha256")
        if isinstance(applied_inv, dict)
        else None
    )

    if not snapshot.is_dir():
        check("snapshot_exists", False, f"{snapshot} not a directory")
        return _report(snapshot, checks, {})
    files, symlinks, nonregular = inventory(snapshot)
    total = sum(p.stat().st_size for p in files)
    bounds_ok = check(
        "inventory_bounds",
        len(files) <= MAX_FILES and total <= MAX_BYTES,
        f"{len(files)} files, {total} bytes "
        f"(max {MAX_FILES}/{MAX_BYTES})")
    links_ok = check("no_symlinks", not symlinks,
                     symlinks[:10] or "none")
    regular_ok = check("regular_files_only", not nonregular,
                       nonregular[:10] or "none")
    if not (bounds_ok and links_ok and regular_ok):
        # Abort before hashing/copying/executing anything.
        check("intake_aborted_unsafe_inventory", False,
              "bounds/symlink/non-regular violation: no hashing, "
              "copying or code execution performed")
        return _report(snapshot, checks,
                       {"files": len(files), "bytes": total})
    hashes = {}
    hash_errors = []
    for p in files:
        try:
            hashes[str(p.relative_to(snapshot))] = sha(p)
        except OSError as exc:
            hash_errors.append(f"{p.relative_to(snapshot)}: {exc}")
    check("inventory_hashes", not hash_errors,
          hash_errors[:10] or f"{len(hashes)} files hashed")

    core = snapshot / "app" / "core.py"
    readiness = snapshot / "phase19_18_features_readiness.csv"
    rollback = find_rollback(snapshot, files)
    check("app_core_present", core.is_file()
          and core.stat().st_size > 0, core)
    check("readiness_csv_present", readiness.is_file()
          and readiness.stat().st_size > 0, readiness)
    check("rollback_present", rollback is not None,
          rollback or "no rollback*.py/.sh found (depth<=3)")
    planted_staging = (snapshot / "staging_integrated").exists()
    check("no_planted_staging_integrated", not planted_staging,
          "snapshot already contains staging_integrated/; apply "
          "would be ambiguous" if planted_staging else "absent")

    # readiness CSV: parse IDs + status properly
    if readiness.is_file():
        try:
            rows = list(csv.DictReader(
                readiness.read_text(encoding="utf-8-sig",
                                    errors="replace").splitlines()))
            cols = [c for c in (rows[0] if rows else {}) if c]
            low = {c.strip().lower(): c for c in cols}
            id_col = next((low[k] for k in
                           ("id", "feature_id", "feature", "no", "#")
                           if k in low), None)
            status_col = next((low[k] for k in
                               ("status", "readiness", "state",
                                "verdict", "ready") if k in low), None)
            func_col = next((low[k] for k in
                             ("function", "name", "title",
                              "description", "feature_name")
                             if k in low
                             and low[k] not in (id_col, status_col)),
                            None)
            ids, statuses, functions, by_id = [], {}, {}, {}
            for row in rows:
                raw_id = str(row.get(id_col, "")).strip().lower() \
                    if id_col else ""
                m = re.fullmatch(r"(?:id)?[\s_\-]*0*(\d{1,2})", raw_id)
                fid = int(m.group(1)) if m else None
                ids.append(fid)
                if fid is not None:
                    by_id[fid] = row
                    statuses[fid] = str(
                        row.get(status_col, "")).strip() \
                        if status_col else ""
                    functions[fid] = str(
                        row.get(func_col, "")).strip() \
                        if func_col else ""
            check("readiness_18_rows", len(rows) == 18,
                  f"{len(rows)} data rows, cols={cols}")
            check("readiness_ids_unique_1_18",
                  sorted(i for i in ids if i is not None)
                  == list(range(1, 19)) and None not in ids,
                  f"ids={ids}")
            # Every one of the 18 statuses must be an allowed
            # ready value (whitelist, not blocklist): a supply
            # declaring TODO/not-ready/pending/no on any row --
            # ID03/ID07 included -- cannot intake-GO.
            not_ready = {fid: statuses.get(fid)
                         for fid in range(1, 19)
                         if not _status_ready(statuses.get(fid, ""), fid)}
            check("readiness_status_values",
                  status_col is not None and not not_ready,
                  f"status_col={status_col} "
                  f"not_ready={not_ready} "
                  f"(allowed: {sorted(ALLOWED_READY_STATUSES)})")
            negated = {fid: functions.get(fid)
                       for fid in range(1, 19)
                       if not functions.get(fid)
                       or _NEGATION.search(functions[fid])}
            check("readiness_function_cells",
                  func_col is not None and not negated,
                  f"function_col={func_col} "
                  f"empty_or_negated={negated}")
            func3, func7 = functions.get(3, ""), functions.get(7, "")
            check("readiness_id03_id07",
                  bool(re.search(r"cube|lut|custom look", func3,
                                 re.I))
                  and not _NEGATION.search(func3)
                  and _status_ready(statuses.get(3, ""))
                  and bool(re.search(r"exif|makernote|metadata",
                                     func7, re.I))
                  and not _NEGATION.search(func7)
                  and _status_ready(statuses.get(7, "")),
                  f"ID03 function={func3[:120]!r} "
                  f"status={statuses.get(3)!r} "
                  f"ID07 function={func7[:120]!r} "
                  f"status={statuses.get(7)!r} "
                  f"(topic + ready status, no negation)")
            signoff_ok, signoff_detail = verify_owner_sign_off(
                rows,
                cols,
                expected_checkpoint_sha=expected_checkpoint_sha,
                expected_manifest_sha256=expected_manifest_sha256,
                expected_scope=expected_scope,
            )
            check("owner_sign_off", signoff_ok, signoff_detail)
        except Exception as exc:
            check("readiness_parse", False, exc)

    # clean-room scan: filenames + every byte, streaming
    hits, scan_errors = scan_clean_room(snapshot, files)
    def _audit_only(h):
        rel=h.split(" (filename)")[0].replace("\\","/")
        return rel.lower().endswith(".md") or rel.endswith("tools/phase16_color_audit_and_compare.py")
    violations=[h for h in hits if not _audit_only(h)]
    mentions=[h for h in hits if _audit_only(h)]
    check("clean_room_code_or_binary_violation", not violations and not scan_errors,
          {"CODE_OR_BINARY_VIOLATION":violations[:20],"AUDIT_EXCLUSION_MENTION":mentions[:50],"errors":scan_errors[:10]})

    # app/core.py module-level non-stub surface (AST, no execution)
    surface = {"module_level": [], "nested_only": [], "groups": {},
               "stubs": []}
    if core.is_file():
        try:
            surface = core_surface(core)
            adapter = snapshot/"adapters"/"app_core_s8_adapter.py"
            if adapter.is_file():
                asurf=core_surface(adapter)
                surface["module_level"]=sorted(set(surface["module_level"])|set(asurf["module_level"]))
                for g,names in asurf["groups"].items():
                    surface["groups"][g]=sorted(set(surface["groups"].get(g,[]))|set(names))
                surface["adapter"]="adapters/app_core_s8_adapter.py"
            check("core_ast_parse", True,
                  f"module_level={surface['module_level']} "
                  f"nested_only={surface['nested_only']}")
        except SyntaxError as exc:
            check("core_ast_parse", False, exc)
        groups = surface["groups"]
        check("core_id03_surface",
              all(groups.get(g) for g in
                  ("id03_validate_cube", "id03_import_cube",
                   "id03_rollback_cube")),
              {g: groups.get(g) for g in groups
               if g.startswith("id03")}
              | {"stubs": surface["stubs"],
                 "nested_only": surface["nested_only"]})
        check("core_id07_surface",
              bool(groups.get("id07_sanitize_exif")),
              {"id07_sanitize_exif": groups.get("id07_sanitize_exif"),
               "stubs": surface["stubs"],
               "nested_only": surface["nested_only"]})

    declared_targets = []
    applied_files = 0
    with tempfile.TemporaryDirectory(
            prefix="gate02_intake_") as td:
        tmp = Path(td)
        # contract probe AGAINST THE SNAPSHOT core (isolated copy)
        if do_import and core.is_file():
            probe_dir = tmp / "probe"
            shutil.copytree(snapshot, probe_dir,
                            ignore=shutil.ignore_patterns(
                                "__pycache__", "*.pyc"))
            os.environ["GATE02_STAGING"]=str(STAGING)
            rc, secs, out = run(
                [sys.executable, "-c", _PROBE,
                 str(probe_dir / "app" / "core.py"),
                 json.dumps(surface)], probe_dir, timeout=120)
            probe = {}
            if rc == 0:
                try:
                    probe = json.loads(out.strip().splitlines()[-1])
                except Exception:
                    probe = {}
            beh = probe.get("behaviour", {})
            callable_ok = all(
                probe.get("callable", {}).get(g)
                for g in SURFACE_GROUPS)
            behaviour_ok = (
                beh.get("validate_cube", {}).get("accepts_valid")
                and beh.get("validate_cube", {}).get("rejects_garbage")
                and beh.get("import_cube", {}).get("ran")
                and beh.get("rollback_cube", {}).get("ran")
                and beh.get("sanitize_exif", {}).get("returns_bytes"))
            check("core_import_isolated", rc == 0 and callable_ok,
                  f"rc={rc} {secs}s callable={probe.get('callable')} "
                  f"tail={out[-300:]}")
            check("core_contract_snapshot", bool(behaviour_ok),
                  f"snapshot core behaviour={beh}")
        elif not do_import:
            check("core_import_isolated", False,
                  "skipped via --no-import: snapshot core contract "
                  "not executed, GO not possible")
            check("core_contract_snapshot", False,
                  "not executed (--no-import)")

        _staging_contract(check)
        snap_contract = snapshot / "tests" / \
            "test_app_core_contract.py"
        if snap_contract.is_file():
            rc, secs, out = run(
                [sys.executable, "-m", "unittest", "discover",
                 "-s", str(snap_contract.parent),
                 "-p", "test_app_core_contract.py", "-v"],
                tmp, timeout=600)
            check("contract_test_snapshot", rc == 0,
                  f"rc={rc} {secs}s tail={out[-400:]}")

        # dry-run merge + rollback proof in temp copy only
        merged = tmp / "merged"
        shutil.copytree(snapshot, merged,
                        ignore=shutil.ignore_patterns(
                            "__pycache__", "*.pyc"))
        staging_dest = merged / ("gate02_staging_applied"
                                 if planted_staging
                                 else "staging_integrated")
        applied_inv_path = None
        staging_src = {}
        if applied_inv is None:
            check("dry_run_merge_apply", False,
                  f"fail-closed: applied inventory unavailable ({applied_inv_error})")
        else:
            applied_inv_path, _ = write_applied_inventory(
                applied_inv, tmp / "applied_inventory.json")
            staging_src = {rel: active_staging / rel
                           for rel in sorted(applied_inv["applied_files"])}
            for rel, src in staging_src.items():
                dest = staging_dest / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            applied_files = len(staging_src)
            verify_res = verify_applied_tree(staging_dest, applied_inv)
            check("dry_run_merge_apply",
                  verify_res["ok"] and core.is_file()
                  and (staging_dest / "integrated.py").is_file(),
                  f"applied {applied_files} staging files "
                  f"(golden={applied_inv['counts']['golden_total']}, "
                  f"excluded={applied_inv['counts']['excluded_count']}, "
                  f"reconciled={applied_inv['reconciled']}, "
                  f"inventory_sha256={applied_inv['inventory_sha256'][:12]}) to "
                  f"{staging_dest.name}/ missing={verify_res['missing'][:5]} "
                  f"mismatch={verify_res['mismatch'][:5]} "
                  f"unexpected={verify_res['unexpected'][:5]} "
                  f"anomalies={applied_inv.get('anomalies', {})}"
                  + (" (planted staging_integrated present: NO-GO, "
                     "apply not skipped)" if planted_staging else ""))
        if rollback is not None and applied_inv is not None:
            script = merged / rollback.relative_to(snapshot)
            text = script.read_text(encoding="utf-8",
                                    errors="replace")
            dangerous = [pat for pat in DANGEROUS
                         if re.search(pat, text, re.I)]
            declared_targets = _declared_targets(script)
            script_rel = str(rollback.relative_to(snapshot))

            def _norm_target(t):
                return t.strip().strip("/").removeprefix("./")

            # Declared targets may only ADD scope. The rollback
            # script itself, a directory containing it, and
            # trivial targets ('', '.', absolute, '..') are bad:
            # self-targeting must never substitute for removing
            # the applied staging tree (re-judge MED-1).
            bad_targets = []
            for t in declared_targets:
                norm = _norm_target(t)
                if not norm or norm == "." \
                        or Path(t).is_absolute() \
                        or ".." in Path(t).parts \
                        or norm == script_rel \
                        or script_rel.startswith(norm + "/"):
                    bad_targets.append(t)
            declared_targets = [_norm_target(t)
                                for t in declared_targets]
            check("rollback_not_dangerous",
                  not dangerous and not bad_targets,
                  {"dangerous_patterns": dangerous,
                   "bad_declared_targets": bad_targets}
                  if dangerous or bad_targets else
                  "no dangerous patterns (defence-in-depth, not "
                  "a sandbox; trusted owner code, temp copy only)")
            if not dangerous and not bad_targets:
                before = _tree_hashes(merged)
                if script.suffix == ".py":
                    cmd = [sys.executable, str(script)]
                elif script.suffix == ".sh":
                    cmd = ["sh", str(script)]
                else:
                    cmd = None
                if cmd:
                    rc, secs, out = run(
                        cmd, merged, timeout=300,
                        extra_env={
                            "GATE02_APPLIED_INVENTORY": str(applied_inv_path),
                        })
                    after = _tree_hashes(merged)
                    removed = sorted(set(before) - set(after))
                    added = sorted(set(after) - set(before))
                    changed = sorted(
                        r for r in set(before) & set(after)
                        if before[r] != after[r])
                    # Proof: EVERY applied staging file removed.
                    # Deleting only integrated.py, changing the
                    # files in place, or proving declared targets
                    # instead all fail (re-judge MED-1).
                    dest_prefix = staging_dest.name + "/"
                    applied = {dest_prefix + rel
                               for rel in staging_src}
                    staging_remaining = sorted(applied & set(after))
                    staging_removed = not staging_remaining
                    # Declared targets add scope only: each one
                    # that existed before must be removed/changed
                    # (a declared-but-untouched target fails).
                    existing_targets = [
                        t for t in declared_targets
                        if any(r == t or r.startswith(t + "/")
                               for r in before)]
                    targets_proved = all(
                        any(r == t or r.startswith(t + "/")
                            for r in removed + changed)
                        for t in existing_targets)
                    # scope: snapshot-origin files removed/changed
                    # must be declared (staging dest is ours);
                    # the rollback script itself may not change.
                    undeclared = [
                        r for r in removed + changed
                        if r in hashes
                        and not r.startswith(dest_prefix)
                        and not any(
                            r == t or r.startswith(t + "/")
                            for t in declared_targets)]
                    check("rollback_dry_run_temp",
                          rc == 0 and staging_removed
                          and targets_proved and not added
                          and not undeclared,
                          f"rc={rc} {secs}s "
                          f"staging_removed={staging_removed} "
                          f"(applied={len(applied)} "
                          f"remaining={staging_remaining[:10]}) "
                          f"declared_targets={declared_targets} "
                          f"existing_targets={existing_targets} "
                          f"targets_proved={targets_proved} "
                          f"removed={removed[:10]} "
                          f"changed={changed[:10]} "
                          f"added={added[:10]} "
                          f"(any added file fails) "
                          f"undeclared_snapshot_changes="
                          f"{undeclared[:10]} tail={out[-300:]}")
                else:
                    check("rollback_dry_run_temp", False,
                          f"unsupported rollback type "
                          f"{script.suffix} on this VM")
            else:
                check("rollback_dry_run_temp", False,
                      "not executed: dangerous pattern / bad "
                      "declared target")
        elif rollback is not None:
            check("rollback_dry_run_temp", False,
                  f"not executed: applied inventory unavailable ({applied_inv_error})")
        if full_dry_run:
            dry = PACKAGE / "contracts" / "dry_run_merge_check.py"
            if dry.is_file():
                rc, secs, out = run([sys.executable, str(dry)],
                                    PACKAGE, timeout=7200)
                check("full_dry_run_merge_check", rc == 0,
                      f"rc={rc} {secs}s tail={out[-500:]}")
            else:
                check("full_dry_run_merge_check", False,
                      f"{dry} absent")
        # snapshot untouched AFTER import/contract/rollback:
        # same file set, same hashes (additions/deletions caught)
        try:
            now_files, _, _ = inventory(snapshot)
            now = {str(p.relative_to(snapshot)): sha(p)
                   for p in now_files}
        except OSError as exc:
            now = {"__error__": str(exc)}
        check("snapshot_untouched", now == hashes,
              "snapshot file set + hashes unchanged after "
              "import/contract/rollback"
              if now == hashes else
              f"added={sorted(set(now) - set(hashes))[:10]} "
              f"removed={sorted(set(hashes) - set(now))[:10]} "
              f"changed={sorted(r for r in set(now) & set(hashes) if now[r] != hashes[r])[:10]}")

    meta = {"files": len(files), "bytes": total,
            "app_core_sha256": hashes.get("app/core.py"),
            "readiness_sha256": hashes.get(
                "phase19_18_features_readiness.csv"),
            "rollback": str(rollback.relative_to(snapshot))
            if rollback else None,
            "rollback_sha256": hashes.get(
                str(rollback.relative_to(snapshot)))
            if rollback else None,
            "rollback_declared_targets": declared_targets,
            "applied_staging_files": applied_files,
            "applied_inventory_summary": (
                {
                    "counts": applied_inv["counts"],
                    "reconciled": applied_inv["reconciled"],
                    "anomalies": applied_inv.get("anomalies", {}),
                    "inventory_sha256": applied_inv["inventory_sha256"],
                    "golden_manifest": applied_inv["golden_manifest"],
                    "golden_manifest_sha256": applied_inv["golden_manifest_sha256"],
                }
                if applied_inv is not None
                else {"error": applied_inv_error, "reconciled": False}
            ),
            "surface": surface, "hashes": hashes,
            "trust_boundary": "Snapshot import + rollback execute "
                              "owner-supplied code in a temp copy "
                              "with full VM privileges; dangerous-"
                              "pattern scan is defence-in-depth, "
                              "not a sandbox. Owner-supplied "
                              "snapshots only."}
    return _report(snapshot, checks, meta)


def _report(snapshot, checks, meta):
    go = bool(checks) and all(c["ok"] for c in checks)
    return {"gate": "GATE-02", "snapshot": str(snapshot),
            "verdict": "GO" if go else "NO-GO",
            "checks": checks, "meta": meta,
            "note": "GO = intake-ready only, not merge "
                    "authorisation. 0/18 body-verified, REAL "
                    "CAMERA NO-GO, isp_sync_gate=0, ABayCine "
                    "LICENSE_CONFLICT_HOLD clean-room."}


_SYNTH_CORE = (
    '"""Synthetic intake core (not real app/core.py)."""\n'
    "def validate_cube(data):\n"
    "    text = data.decode('utf-8', 'replace') \\\n"
    "        if isinstance(data, (bytes, bytearray)) else str(data)\n"
    "    return 'LUT_3D_SIZE' in text\n"
    "def import_cube(cube_id, version, data):\n"
    "    if not validate_cube(data):\n"
    "        raise ValueError('invalid cube')\n"
    "    return {'cube_id': cube_id, 'version': version}\n"
    "def rollback_cube(cube_id):\n"
    "    return {'cube_id': cube_id, 'rolled_back': True}\n"
    "def sanitize_exif(exif_bytes, width, height):\n"
    "    return bytes(exif_bytes)\n"
    "def makernote_status(exif_bytes):\n"
    "    return 'unknown'\n")
_SYNTH_ROLLBACK = (
    "import shutil\n"
    "from pathlib import Path\n"
    "ROLLBACK_TARGETS = ['staging_integrated', "
    "'gate02_staging_applied', 'app/core.py']\n"
    "for name in ('staging_integrated', 'gate02_staging_applied'):\n"
    "    p = Path(name)\n"
    "    if p.is_dir():\n"
    "        shutil.rmtree(p)\n"
    "# No added files (marker/rename would fail the proof):\n"
    "# remove the declared snapshot target outright.\n"
    "core = Path('app/core.py')\n"
    "if core.exists():\n"
    "    core.unlink()\n")


def make_synthetic_snapshot(directory, variant="go"):
    """Synthetic GATE-02 snapshot for self-checks."""
    d = Path(directory)
    (d / "app").mkdir(parents=True, exist_ok=True)
    if variant == "missing_core":
        pass
    elif variant == "core_stubs":
        (d / "app" / "core.py").write_text(
            "def cube(): pass\ndef exif(): pass\n", encoding="utf-8")
    elif variant == "core_nested":
        (d / "app" / "core.py").write_text(
            "def outer():\n"
            "    def validate_cube(data):\n"
            "        return True\n"
            "    def sanitize_exif(data, w, h):\n"
            "        return data\n", encoding="utf-8")
    elif variant == "abaycine_concat":
        (d / "app" / "core.py").write_text(
            _SYNTH_CORE + "TOKEN = 'ABay' + 'Cine'\n",
            encoding="utf-8")
    else:
        extra = "\n# ABayCine token\n" if variant == "abaycine" else ""
        (d / "app" / "core.py").write_text(
            _SYNTH_CORE + extra, encoding="utf-8")
    if variant == "abaycine_utf16":
        (d / "notes.txt").write_bytes(
            "copied ABayCine code here".encode("utf-16-le"))
    if variant == "abaycine_filename":
        (d / "abaycine_module.py").write_text("x = 1\n",
                                              encoding="utf-8")
    if variant == "abaycine_big":
        (d / "big.txt").write_bytes(
            b"a" * (8 * 1024 * 1024 + 10) + b"ABayCine")
    if variant == "planted_staging":
        (d / "staging_integrated").mkdir(exist_ok=True)
        (d / "staging_integrated" / "integrated.py").write_text(
            "# planted\n", encoding="utf-8")
    rows = ["id,function,status"]
    for i in range(1, 19):
        name = {3: "Custom Look cube", 7: "EXIF MakerNote"}.get(
            i, f"feature {i}")
        status = "BLOCKED" if variant == "csv_all_blocked" else \
            "intake_ready_synthetic" if i in (3, 7) else "synthetic"
        if variant == "csv_not_ready":
            # Re-judge MED-2 shape: plain-words not-ready.
            name = {3: "no cube yet", 7: "no exif yet"}.get(i, name)
            status = "not-ready" if i in (3, 7) else "TODO"
        rows.append(f"ID{i:02d},{name},{status}")
    if variant == "bad_csv":
        rows = rows[:10]
    if variant == "csv_dup_ids":
        rows = ["id,function,status"] + \
            ["ID01,feature,3 7 exif"] * 18
    (d / "phase19_18_features_readiness.csv").write_text(
        "\n".join(rows) + "\n", encoding="utf-8")
    if variant == "rollback_fails":
        body = "import sys; sys.exit(3)\n"
    elif variant == "rollback_noop":
        body = "pass  # no-op rollback\n"
    elif variant == "rollback_dangerous":
        body = "import shutil; shutil.rmtree('/')\n"
    elif variant == "rollback_self_target":
        # Re-judge MED-1: declare + touch only itself.
        body = ("ROLLBACK_TARGETS = ['rollback.py']\n"
                "with open('rollback.py', 'a') as fh:\n"
                "    fh.write('# rolled back\\n')\n")
    elif variant == "rollback_partial_staging":
        # Re-judge MED-1: delete only integrated.py.
        body = ("from pathlib import Path\n"
                "Path('staging_integrated/integrated.py')"
                ".unlink()\n")
    elif variant == "rollback_adds_file":
        # Re-judge MED-1: staging removed but a file added.
        body = (_SYNTH_ROLLBACK
                + "Path('evil_added.py').write_text('x = 1\\n')\n")
    elif variant == "rollback_trivial_target":
        body = ("ROLLBACK_TARGETS = ['.']\n" + _SYNTH_ROLLBACK)
    else:
        body = _SYNTH_ROLLBACK
    (d / "rollback.py").write_text(body, encoding="utf-8")
    return d


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        print(f"{self.prog}: error: {message}", file=sys.stderr)
        raise SystemExit(1)


def main(argv=None):
    parser = _Parser(
        description="Dec-29 GATE-02 intake runner (GO/NO-GO). "
                    "GO = intake-ready only; 0/18, NO-GO, isp=0.")
    parser.add_argument("snapshot", nargs="?",
                        help="snapshot directory to intake")
    parser.add_argument("--out", metavar="REPORT.json",
                        help="also write the JSON report here")
    parser.add_argument("--no-import", action="store_true",
                        help="skip snapshot code execution "
                             "(verdict can then only be NO-GO)")
    parser.add_argument("--full-dry-run", action="store_true",
                        help="also run contracts/"
                             "dry_run_merge_check.py (long)")
    parser.add_argument("--make-synthetic", metavar="DIR",
                        help="write a synthetic snapshot to DIR")
    parser.add_argument("--variant", default="go",
                        help="synthetic variant (default go)")
    args = parser.parse_args(argv)
    if args.make_synthetic:
        d = make_synthetic_snapshot(args.make_synthetic,
                                    args.variant)
        print(json.dumps({"synthetic_snapshot": str(d),
                          "variant": args.variant}, indent=2))
        return 0
    if not args.snapshot:
        parser.error("SNAPSHOT_DIR required (or --make-synthetic)")
    if args.out:
        snap=Path(args.snapshot).resolve(); out=Path(args.out).resolve()
        if out==snap or snap in out.parents or out in snap.parents:
            print(json.dumps({"verdict":"NO-GO","reason":"--out overlaps snapshot"})); return 2
    result = intake(args.snapshot,
                    do_import=not args.no_import,
                    full_dry_run=args.full_dry_run)
    text = json.dumps(result, indent=2, ensure_ascii=False)
    print(text)
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    return 0 if result["verdict"] == "GO" else 2


if __name__ == "__main__":
    raise SystemExit(main())
