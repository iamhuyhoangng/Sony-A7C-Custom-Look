#!/usr/bin/env python3
"""VM_STAGING_UNMERGED (S2 builder): ENOSPC fault injection at every
integrated write boundary. SIMULATOR_CONTRACT_PENDING_BODY_VERIFY;
0/18 body-verified; REAL CAMERA NO-GO; isp_sync_gate=0. VM only.

Method: a dry run of each integrated operation traces every mutating
write boundary in order -- os.open (mutating flags), os.write,
os.fsync, os.rename, os.replace, os.link, os.mkdir (Path.mkdir routes
through os.mkdir), plus the semantic tmp-file write boundary
capture_candidate._write_tmp_excl (JPEG encode / meta / index bytes go
through a BufferedWriter whose C-level writes cannot be patched from
Python; injecting there writes a partial tmp then raises ENOSPC, which
exercises the same partial-tmp quarantine path). The operation is then
replayed from an identical fresh state once per boundary, raising a
single ENOSPC at that boundary; rollback/recovery writes after the
fault are allowed to succeed (single-fault model).

Invariants checked after the fault, after recover()/recover_index()/
playback refresh (must not crash), and after the documented completion
path (retry / adopt_exported / second recover):
- synthetic RAW file hash and source array hash unchanged;
- previously committed protected shot A accessible in both stores,
  JPEG hash identical in both, protect still on, never in trash;
- every index record points at existing jpeg+meta whose protect flag
  and hash agree across meta/index/store manifest;
- protect/unprotect/trash: immediate two-store coherence (both old or
  both new state), completion reaches the target state;
- capture: either both stores committed, neither, or exporter-only
  and strictly adoptable (no staging/quarantine id burn); completion
  (adopt or retry) commits both with equal hashes;
- index recovery: second recover reaches a valid index with A intact;
- delete of a protected shot always refuses, shot intact.

Output is deterministic JSON (sorted keys, normalised paths/names, no
timestamps/pids/random quarantine names).
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import capture_candidate as cap  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

LABEL = "SIMULATOR_CONTRACT_PENDING_BODY_VERIFY"
A_ID = "SIM_000001_A"
B_ID = "SIM_000002_B"
D_ID = "SIM_000003_D"


def _pixels() -> np.ndarray:
    arr = np.zeros((12, 16, 3), dtype=np.uint8)
    arr[:, :, 0] = np.linspace(0, 255, 16, dtype=np.uint8)[None, :]
    arr[:, :, 1] = np.linspace(0, 255, 12, dtype=np.uint8)[:, None]
    arr[:, :, 2] = 128
    return arr


PX = _pixels()
PX_SHA = hashlib.sha256(PX.tobytes()).hexdigest()
RAW_BYTES = b"RAW-SYNTHETIC-READ-ONLY" * 64


def _sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


_TMP_RE = re.compile(r"\.\w+_\d+_\d+_\d+_[0-9a-f]+")
_TMP2_RE = re.compile(r"\.manifest\.json\.\d+\.[0-9a-f]+\.tmp")
_QUAR_RE = re.compile(r"-\d+-[0-9a-f]{12}-")


def _norm(value, root: str) -> str:
    text = str(value).replace(root, "<ROOT>")
    text = _TMP_RE.sub(".<tmp>", text)
    text = _TMP2_RE.sub(".<tmp>", text)
    text = _QUAR_RE.sub("-<pid>-<rand>-", text)
    return text


class WriteBoundaryInjector:
    """Trace/inject ENOSPC at the Nth mutating write boundary."""

    def __init__(self, root: str, target: int | None = None):
        self.root = root
        self.target = target
        self.count = 0
        self.trace: list[dict] = []
        self.fired = False
        self._fd_path: dict[int, str] = {}
        self._orig: dict = {}
        self._orig_wte = None

    def _hit(self, op: str, detail: str) -> bool:
        self.count += 1
        self.trace.append({"n": self.count, "op": op,
                           "detail": _norm(detail, self.root)})
        return self.target == self.count and not self.fired

    def __enter__(self):
        inj = self
        for name in ("open", "write", "fsync", "rename", "replace",
                     "link", "mkdir"):
            self._orig[name] = getattr(os, name)
        self._orig_wte = cap._write_tmp_excl

        def wrap(name):
            fn = inj._orig[name]

            def wrapper(*args, **kwargs):
                if name == "open":
                    flags = args[1] if len(args) > 1 else 0
                    mutating = bool(flags & (os.O_CREAT | os.O_WRONLY
                                             | os.O_RDWR | os.O_TRUNC
                                             | os.O_APPEND))
                    if mutating and inj._hit(
                            "open", f"{args[0]} flags={flags}"):
                        inj.fired = True
                        raise OSError(errno.ENOSPC, "injected ENOSPC open")
                    fd = fn(*args, **kwargs)
                    if mutating:
                        inj._fd_path[fd] = _norm(args[0], inj.root)
                    return fd
                if name in ("write", "fsync"):
                    detail = inj._fd_path.get(args[0], "<fd>")
                    if name == "write":
                        try:
                            detail += f" bytes={len(args[1])}"
                        except Exception:
                            pass
                    if inj._hit(name, detail):
                        inj.fired = True
                        raise OSError(errno.ENOSPC, f"injected ENOSPC {name}")
                    return fn(*args, **kwargs)
                detail = " -> ".join(str(a) for a in args[:2])
                if inj._hit(name, detail):
                    inj.fired = True
                    raise OSError(errno.ENOSPC, f"injected ENOSPC {name}")
                return fn(*args, **kwargs)

            return wrapper

        for name in self._orig:
            setattr(os, name, wrap(name))

        orig_wte = self._orig_wte

        def write_tmp_excl(directory, prefix, suffix, writer,
                           quarantine_dir=None):
            if inj._hit("tmp_write", f"{directory}/{prefix}*{suffix}"):
                inj.fired = True

                def bad(fh):
                    fh.write(b"PARTIAL")
                    fh.flush()
                    raise OSError(errno.ENOSPC, "injected ENOSPC tmp_write")

                return orig_wte(directory, prefix, suffix, bad,
                                quarantine_dir)
            return orig_wte(directory, prefix, suffix, writer,
                            quarantine_dir)

        cap._write_tmp_excl = write_tmp_excl
        return self

    def __exit__(self, *exc):
        for name, fn in self._orig.items():
            setattr(os, name, fn)
        cap._write_tmp_excl = self._orig_wte
        return False


# ---------------------------------------------------------------- setup
def _capture(session, shot_id, name):
    return session.capture(source_rgb=PX, shot_id=shot_id,
                           display_name=name, record={"look_id": "stock"})


def prepare(root: Path, op: str):
    """Identical fresh state per replay: RAW + protected committed A,
    plus op-specific pre-state."""
    raw = root / "RAW_SYNTH.ARW"
    raw.write_bytes(RAW_BYTES)
    session = IntegratedSession(root / "exp", root / "store")
    _capture(session, A_ID, "A.JPG")
    assert session._set_protect_both(A_ID, True)
    a_sha = _sha_file(root / "store" / "captures" / A_ID / "image.jpg")
    if op in ("protect", "trash", "delete_protected"):
        _capture(session, B_ID, "B.JPG")
        if op == "delete_protected":
            assert session._set_protect_both(B_ID, True)
    elif op == "unprotect":
        _capture(session, B_ID, "B.JPG")
        assert session._set_protect_both(B_ID, True)
    elif op == "index_recover":
        session.exporter.index_path.write_bytes(b"{corrupt-index")
    elif op == "adopt_protected":
        # Exporter-only protected D (store half never committed).
        session.exporter.export(pixels_u8=PX, shot_id=D_ID,
                                record={"look_id": "stock"})
        session.exporter.set_protected(D_ID, True)
    elif op == "store_recover":
        torn = root / "store" / "staging" / "torn1"
        torn.mkdir()
        (torn / "image.jpg").write_bytes(b"\xff\xd8partial")
        corrupt = root / "store" / "captures" / "corrupt1"
        corrupt.mkdir()
        (corrupt / "image.jpg").write_bytes(b"\xff\xd8x\xff\xd9")
        (corrupt / "manifest.json").write_bytes(b"not json")
    elif op != "capture":
        raise ValueError(op)
    return session, raw, a_sha


def run_op(session, op: str):
    if op == "capture":
        return _capture(session, B_ID, "B.JPG")
    if op == "protect":
        return session._set_protect_both(B_ID, True)
    if op == "unprotect":
        return session._set_protect_both(B_ID, False)
    if op in ("trash", "delete_protected"):
        return session._delete_both(B_ID)
    if op == "index_recover":
        return session.exporter.recover_index()
    if op == "adopt_protected":
        return session.adopt_exported(D_ID, "D.JPG")
    if op == "store_recover":
        return session.store.recover()
    raise ValueError(op)


OPS = ("capture", "index_recover", "protect", "unprotect", "trash",
       "delete_protected", "adopt_protected", "store_recover")


# ------------------------------------------------------------ invariants
def check_invariants(root: Path, session, raw: Path, a_sha: str,
                     op: str, phase: str) -> list[str]:
    """phase: 'immediate' | 'recovered' | 'completed'."""
    v: list[str] = []
    if _sha_file(raw) != hashlib.sha256(RAW_BYTES).hexdigest():
        v.append("RAW hash changed")
    if hashlib.sha256(PX.tobytes()).hexdigest() != PX_SHA:
        v.append("source array changed")
    try:
        store_index = session.store.index()
    except Exception as e:  # index() contract: never raises
        return v + [f"store.index crashed {type(e).__name__}"]
    a = store_index.get(A_ID)
    if a is None:
        v.append("A missing from store index")
    else:
        if a["protect"] is not True:
            v.append("A protect lost in store")
        if a["sha256"] != a_sha:
            v.append("A store hash changed")
    if (root / "store" / "trash" / A_ID).exists():
        v.append("A in trash")
    # Exporter index may legitimately be the planted corrupt file in
    # the index_recover immediate phase; after recovery it must parse.
    recs: dict = {}
    index_ok = True
    try:
        ei = json.loads(session.exporter.index_path.read_bytes())
        recs = {r["shot_id"]: r for r in ei["shots"]}
    except Exception:
        index_ok = False
        if not (op == "index_recover" and phase == "immediate"):
            v.append("exporter index unreadable")
    if index_ok:
        ar = recs.get(A_ID)
        if ar is None:
            if not (op == "index_recover" and phase == "immediate"):
                v.append("A missing from exporter index")
        elif ar.get("protect") is not True:
            v.append("A protect lost in exporter")
        for sid, rec in sorted(recs.items()):
            loc = "protected" if rec.get("protect") else "captures"
            jp = root / "exp" / loc / f"{sid}.jpg"
            mp = root / "exp" / loc / f"{sid}.json"
            if not jp.is_file() or jp.is_symlink():
                v.append(f"exporter jpeg missing {sid}")
                continue
            if not mp.is_file() or mp.is_symlink():
                v.append(f"exporter meta missing {sid}")
                continue
            try:
                meta = json.loads(mp.read_bytes())
            except Exception:
                v.append(f"exporter meta unreadable {sid}")
                continue
            if meta.get("protect") != rec.get("protect"):
                v.append(f"meta/index protect diverge {sid}")
            if sid in store_index:
                if _sha_file(jp) != store_index[sid]["sha256"]:
                    v.append(f"cross-store jpeg hash diverge {sid}")
                if bool(store_index[sid]["protect"]) != bool(
                        rec.get("protect")):
                    v.append(f"cross-store protect diverge {sid}")
    # Op-specific coherence.
    def b_state():
        in_store = B_ID in store_index
        in_exp = B_ID in recs
        files = any((root / "exp" / loc / f"{B_ID}.jpg").exists()
                    for loc in ("captures", "protected"))
        return in_store, in_exp, files

    if op == "capture":
        in_store, in_exp, files = b_state()
        if phase == "completed":
            if not (in_store and in_exp):
                v.append("capture not committed in both after completion")
        elif in_store != in_exp:
            # Exporter-only is allowed ONLY if strictly adoptable and
            # the store id is not burned by staging/quarantine.
            adoptable = False
            if in_exp and not in_store:
                try:
                    session.exporter.validate_exported(B_ID)
                    adoptable = not session.store._exists_anywhere(B_ID)
                except Exception:
                    adoptable = False
            if not adoptable:
                v.append(f"capture incoherent store={in_store} "
                         f"exp={in_exp} files={files} not adoptable")
        if files and not in_exp and index_ok:
            v.append("capture exporter orphan files without index")
    elif op in ("protect", "unprotect", "delete_protected"):
        in_store, in_exp, _ = b_state()
        if not (in_store and in_exp):
            v.append(f"{op}: B missing store={in_store} exp={in_exp}")
        elif phase == "completed":
            want = op in ("protect", "delete_protected")
            if store_index[B_ID]["protect"] is not want:
                v.append(f"{op}: B protect != {want} after completion")
        if op == "delete_protected" and (
                root / "store" / "trash" / B_ID).exists():
            v.append("protected B in trash")
    elif op == "trash":
        in_store, in_exp, files = b_state()
        if phase == "completed":
            if in_store or in_exp or files:
                v.append("trash: B still present after completion")
            if not (root / "store" / "trash" / B_ID
                    / "image.jpg").is_file():
                v.append("trash: B bytes not preserved in trash")
        elif in_store != in_exp or (files != in_exp and index_ok):
            v.append(f"trash incoherent store={in_store} exp={in_exp} "
                     f"files={files}")
    elif op == "adopt_protected":
        in_store = D_ID in store_index
        if phase == "completed":
            if not in_store:
                v.append("adopt: D not in store after completion")
            elif store_index[D_ID]["protect"] is not True:
                v.append("adopt: D protect lost")
        elif not in_store:
            try:
                session.exporter.validate_exported(D_ID)
                if session.store._exists_anywhere(D_ID):
                    v.append("adopt: D id burned in store")
            except Exception:
                v.append("adopt: D no longer adoptable")
        elif store_index[D_ID]["protect"] is not True:
            v.append("adopt: D committed without protect")
    elif op == "store_recover" and phase == "completed":
        if (root / "store" / "staging" / "torn1").exists():
            v.append("store_recover: torn staging not quarantined")
        if "corrupt1" in store_index:
            v.append("store_recover: corrupt capture indexed")
        if not list((root / "store" / "quarantine").glob("torn1*")):
            v.append("store_recover: torn bytes not in quarantine")
    return v


def complete(session, op: str) -> str:
    """Documented completion path after the fault clears."""
    try:
        if op == "capture":
            if B_ID in session.store.index():
                return "already_committed"
            try:
                _capture(session, B_ID, "B.JPG")
                return "retry_capture"
            except Exception:
                session.adopt_exported(B_ID, "B.JPG")
                return "adopt_exported"
        if op == "protect":
            return f"retry_protect={session._set_protect_both(B_ID, True)}"
        if op == "unprotect":
            return f"retry_unprotect={session._set_protect_both(B_ID, False)}"
        if op == "trash":
            return f"retry_delete={session._delete_both(B_ID)}"
        if op == "delete_protected":
            return f"retry_delete={session._delete_both(B_ID)}"
        if op == "index_recover":
            return f"retry_recover={session.exporter.recover_index()['action']}"
        if op == "adopt_protected":
            if D_ID in session.store.index() and \
                    session.store.index()[D_ID]["protect"]:
                return "already_adopted"
            session.adopt_exported(D_ID, "D.JPG")
            return "retry_adopt"
        if op == "store_recover":
            session.store.recover()
            return "retry_recover"
    except Exception as e:
        return f"completion_failed:{type(e).__name__}"
    return "?"


def _outcome(result_or_exc) -> str:
    if isinstance(result_or_exc, BaseException):
        e = result_or_exc
        code = getattr(e, "errno", None) or getattr(e, "code", None) \
            or type(e).__name__
        return f"raise:{type(e).__name__}:{code}"
    if isinstance(result_or_exc, bool):
        return f"return:{result_or_exc}"
    if isinstance(result_or_exc, dict) and "action" in result_or_exc:
        return f"return:action={result_or_exc['action']}"
    return f"return:{type(result_or_exc).__name__}"


def run_matrix(ops=OPS) -> dict:
    """Full deterministic fault matrix. Raises AssertionError listing
    every invariant violation (used by tests); returns the report."""
    report: dict = {"label": LABEL, "staging": "VM_STAGING_UNMERGED",
                    "fault": "ENOSPC single-boundary", "ops": {}}
    all_violations: list[str] = []
    for op in ops:
        # Dry run: enumerate boundaries.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            session, raw, a_sha = prepare(root, op)
            with WriteBoundaryInjector(str(root)) as inj:
                try:
                    dry = run_op(session, op)
                    dry_outcome = _outcome(dry)
                except Exception as e:
                    dry_outcome = _outcome(e)
            trace = inj.trace
            dry_violations = check_invariants(
                root, session, raw, a_sha, op, "completed")
        cases = []
        for target in range(1, len(trace) + 1):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                session, raw, a_sha = prepare(root, op)
                with WriteBoundaryInjector(str(root), target) as inj:
                    try:
                        outcome = _outcome(run_op(session, op))
                    except Exception as e:
                        outcome = _outcome(e)
                assert inj.fired, f"{op} boundary {target} never fired"
                immediate = check_invariants(
                    root, session, raw, a_sha, op, "immediate")
                # recover/index/playback must never crash.
                recover_error = None
                try:
                    session.store.recover()
                    session.exporter.recover_index()
                    session.playback.refresh()
                    session.playback.render()
                    session.store.index()
                except Exception as e:
                    recover_error = f"{type(e).__name__}"
                recovered = check_invariants(
                    root, session, raw, a_sha, op, "recovered")
                completion = complete(session, op)
                completed = check_invariants(
                    root, session, raw, a_sha, op, "completed")
                case = {
                    "boundary": trace[target - 1],
                    "outcome": outcome,
                    "immediate_violations": immediate,
                    "recover_error": recover_error,
                    "recovered_violations": recovered,
                    "completion": completion,
                    "completed_violations": completed,
                }
                cases.append(case)
                for phase_name, viols in (
                        ("immediate", immediate),
                        ("recovered", recovered),
                        ("completed", completed)):
                    for viol in viols:
                        all_violations.append(
                            f"{op}#{target} {trace[target-1]['op']} "
                            f"{phase_name}: {viol}")
                if recover_error:
                    all_violations.append(
                        f"{op}#{target} recover crashed {recover_error}")
        report["ops"][op] = {
            "boundaries": len(trace),
            "dry_outcome": dry_outcome,
            "dry_violations": dry_violations,
            "trace": trace,
            "cases": cases,
        }
        for viol in dry_violations:
            all_violations.append(f"{op} dry: {viol}")
    report["total_boundaries"] = sum(
        o["boundaries"] for o in report["ops"].values())
    report["violations"] = sorted(all_violations)
    report["verdict"] = "PASS" if not all_violations else "FAIL"
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=None,
                    help="write deterministic JSON report here")
    ap.add_argument("--ops", nargs="*", default=list(OPS))
    args = ap.parse_args(argv)
    report = run_matrix(tuple(args.ops))
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text)
    print(f"S2 fault injection: {report['verdict']} "
          f"boundaries={report['total_boundaries']} "
          f"ops={ {k: v['boundaries'] for k, v in report['ops'].items()} } "
          f"violations={len(report['violations'])} label={LABEL}")
    for viol in report["violations"]:
        print("VIOLATION", viol)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
