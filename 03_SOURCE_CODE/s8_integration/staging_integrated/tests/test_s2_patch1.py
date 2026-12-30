#!/usr/bin/env python3
"""S2 patch1 builder tests (critic_s2 HIGH-1..3 + modal ABA).

HIGH-1: SIGKILL/multi-fault split captures<->protected state
reconciles toward protected; retry protect/unprotect converges.
HIGH-2: store staging quarantines unique/non-burning on recover;
adopt/retry after a kill converges, committed/trash still burn.
HIGH-3: orphan JPEG/meta without its pair is never indexed
(quarantined unique, retryable); complete pairs still merge;
multi-fault pairs + persistent ENOSPC converge after recover +
documented completion. MED-1: modal protect_epoch ABA.
Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests
-p 'test_s2_patch1.py' -v
"""
import errno
import itertools
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import capture_candidate as cap  # noqa: E402
import fault_injection as fi  # noqa: E402
import shot_store as g1  # noqa: E402
from integrated import IntegratedSession  # noqa: E402

PX = np.zeros((12, 16, 3), dtype=np.uint8)
JPEG = b"\xff\xd8SYNTH\xff\xd9"
A, B, D = fi.A_ID, fi.B_ID, fi.D_ID


def session(root):
    s = IntegratedSession(root / "exp", root / "store")
    s.capture(source_rgb=PX, shot_id=A, display_name="A.JPG",
              record={"look_id": "stock"})
    assert s._set_protect_both(A, True)
    s.capture(source_rgb=PX, shot_id=B, display_name="B.JPG",
              record={"look_id": "stock"})
    return s


def move(root, sid, kind, src, dst):
    os.replace(root / "exp" / src / f"{sid}.{kind}",
               root / "exp" / dst / f"{sid}.{kind}")


class TestSplitProtectReconcile(unittest.TestCase):
    def test_protect_split_states_complete_toward_protected(self):
        # Kill windows: jpeg moved / both moved / meta rewritten.
        for stage in ("jpeg", "both", "meta"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                s = session(root)
                move(root, B, "jpg", "captures", "protected")
                if stage in ("both", "meta"):
                    move(root, B, "json", "captures", "protected")
                if stage == "meta":
                    meta = json.loads(
                        (root / f"exp/protected/{B}.json").read_text())
                    meta.update({"protect": True, "protect_epoch": 1,
                                 "jpeg_rel": f"protected/{B}.jpg",
                                 "meta_rel": f"protected/{B}.json"})
                    (root / f"exp/protected/{B}.json").write_text(
                        json.dumps(meta))
                # Delete must be blocked even before explicit recover.
                self.assertFalse(s._delete_both(B), stage)
                self.assertIn(B, s.store.index(), stage)
                report = s.exporter.recover_index()
                self.assertIn(report["action"],
                              ("reconcile_files", "none"), stage)
                rec = s.exporter.exported_record(B)
                self.assertTrue(rec["protect"], stage)
                self.assertGreaterEqual(rec["protect_epoch"], 1, stage)
                self.assertTrue(
                    (root / f"exp/protected/{B}.jpg").is_file(), stage)
                self.assertTrue(
                    (root / f"exp/protected/{B}.json").is_file(), stage)
                # Retry protect syncs the store half; then coherent.
                self.assertTrue(s._set_protect_both(B, True), stage)
                self.assertTrue(s.store.index()[B]["protect"], stage)
                self.assertEqual(s.exporter.recover_index()["action"],
                                 "none", stage)
                self.assertFalse(s._delete_both(B), stage)

    def test_unprotect_split_states_roll_back_to_protected(self):
        for stage in ("jpeg", "both", "meta"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                s = session(root)
                assert s._set_protect_both(B, True)
                move(root, B, "jpg", "protected", "captures")
                if stage in ("both", "meta"):
                    move(root, B, "json", "protected", "captures")
                if stage == "meta":
                    meta = json.loads(
                        (root / f"exp/captures/{B}.json").read_text())
                    meta.update({"protect": False,
                                 "protect_epoch": meta["protect_epoch"] + 1,
                                 "jpeg_rel": f"captures/{B}.jpg",
                                 "meta_rel": f"captures/{B}.json"})
                    (root / f"exp/captures/{B}.json").write_text(
                        json.dumps(meta))
                self.assertFalse(s._delete_both(B), stage)
                s.exporter.recover_index()
                rec = s.exporter.exported_record(B)
                self.assertTrue(rec["protect"], stage)
                self.assertTrue(
                    (root / f"exp/protected/{B}.jpg").is_file(), stage)
                # Retry unprotect now converges both stores.
                self.assertTrue(s._set_protect_both(B, False), stage)
                self.assertFalse(s.store.index()[B]["protect"], stage)
                self.assertFalse(
                    s.exporter.exported_record(B)["protect"], stage)
                self.assertEqual(s.exporter.recover_index()["action"],
                                 "none", stage)

    def test_meta_missing_or_corrupt_healed_from_index(self):
        for damage in ("missing", "corrupt"):
            with tempfile.TemporaryDirectory() as td:
                root = Path(td)
                s = session(root)
                meta = root / f"exp/captures/{B}.json"
                if damage == "missing":
                    meta.rename(root / "saved.json")
                else:
                    meta.write_bytes(b"{corrupt")
                report = s.exporter.recover_index()
                self.assertEqual(report["action"],
                                 "report_corrupt_meta", damage)
                self.assertIn(B, report["corrupt_metas"], damage)
                rec, _jpg, _meta = s.exporter.validate_exported(B)
                self.assertEqual(rec["shot_id"], B, damage)
                self.assertEqual(s.exporter.recover_index()["action"],
                                 "none", damage)
                self.assertTrue(s._set_protect_both(B, True), damage)


class TestOrphanNoIndex(unittest.TestCase):
    def test_orphan_jpeg_and_meta_quarantined_retryable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            (root / "exp/captures/SIM_000009_X.jpg").write_bytes(b"orphan")
            (root / "exp/captures/SIM_000010_X.json").write_text(
                json.dumps({"shot_id": "SIM_000010_X"}))
            report = s.exporter.recover_index()
            self.assertEqual(report["action"], "reconcile_files")
            self.assertEqual(sorted(report["quarantined_orphans"]),
                             ["SIM_000009_X", "SIM_000010_X"])
            idx = json.loads((root / "exp/session_index.json").read_text())
            self.assertNotIn("SIM_000009_X",
                             [r["shot_id"] for r in idx["shots"]])
            self.assertGreaterEqual(idx["next_seq"], 11)
            self.assertTrue(list((root / "exp/quarantine").glob(
                "*SIM_000009_X.jpg")))
            # Capture retry of the orphan id converges.
            s.capture(source_rgb=PX, shot_id="SIM_000009_X",
                      display_name="X.JPG", record={})
            self.assertIn("SIM_000009_X", s.store.index())
            self.assertEqual(s.exporter.recover_index()["action"],
                             "none")

    def test_complete_pair_merges_and_adopts(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            s.exporter.export(pixels_u8=PX, shot_id=D,
                              record={"look_id": "stock"})
            s.exporter.set_protected(D, True)
            # Simulate lost index commit for D only.
            idx_path = root / "exp/session_index.json"
            idx = json.loads(idx_path.read_text())
            idx["shots"] = [r for r in idx["shots"]
                            if r["shot_id"] != D]
            idx_path.write_text(json.dumps(idx))
            report = s.exporter.recover_index()
            self.assertEqual(report["action"], "merge_orphans")
            manifest = s.adopt_exported(D, "D.JPG")
            self.assertTrue(manifest["protect"])

    def test_legacy_recovered_orphan_record_dropped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            (root / "exp/captures/SIM_000009_X.jpg").write_bytes(b"orphan")
            idx_path = root / "exp/session_index.json"
            idx = json.loads(idx_path.read_text())
            idx["shots"].append({
                "shot_id": "SIM_000009_X", "recovered_orphan": True,
                "protect": False,
                "jpeg_rel": "captures/SIM_000009_X.jpg",
                "meta_rel": "captures/SIM_000009_X.json"})
            idx_path.write_text(json.dumps(idx))
            report = s.exporter.recover_index()
            self.assertEqual(report["dropped_orphan_records"],
                             ["SIM_000009_X"])
            idx = json.loads(idx_path.read_text())
            self.assertNotIn("SIM_000009_X",
                             [r["shot_id"] for r in idx["shots"]])
            s.capture(source_rgb=PX, shot_id="SIM_000009_X",
                      display_name="X.JPG", record={})
            self.assertIn("SIM_000009_X", s.store.index())

    def test_corrupt_index_rebuild_pairs_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            (root / "exp/captures/SIM_000009_X.jpg").write_bytes(b"orphan")
            (root / "exp/session_index.json").write_bytes(b"{corrupt")
            report = s.exporter.recover_index()
            self.assertEqual(report["action"], "quarantine_and_rebuild")
            # S7 fail-safe: corrupt index protects EVERY disk shot,
            # incl. orphan X (tombstone, delete refused).
            self.assertEqual(sorted(report["recovered_shots"]),
                             [A, B, "SIM_000009_X"])
            self.assertIn("SIM_000009_X",
                          report["fail_safe_protected"])
            self.assertFalse(
                s.exporter.delete_exported("SIM_000009_X"))
            self.assertEqual(s.exporter.recover_index()["action"],
                             "none")
            self.assertTrue(s.store.index()[A]["protect"])


class TestStagingNonBurning(unittest.TestCase):
    def test_recover_staging_unique_retry_same_id(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = g1.ShotStore(root / "st")
            stage = root / "st/staging/t1"
            stage.mkdir()
            (stage / "image.jpg").write_bytes(JPEG)
            st.recover()
            self.assertTrue(list((root / "st/quarantine").glob(
                "t1__recovered-*/image.jpg")))
            self.assertFalse((root / "st/quarantine/t1").exists())
            st.capture("t1", "IMG.JPG", JPEG, {})
            self.assertIn("t1", st.index())
            # Committed/trash ids still burn.
            assert st.delete("t1")
            with self.assertRaises(g1.Conflict):
                st.capture("t1", "IMG.JPG", JPEG, {})

    def test_corrupt_capture_still_burns(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = g1.ShotStore(root / "st")
            st.capture("t1", "IMG.JPG", JPEG, {})
            (root / "st/captures/t1/manifest.json").write_bytes(b"nope")
            st.recover()
            self.assertTrue(
                (root / "st/quarantine/t1/image.jpg").exists())
            with self.assertRaises(g1.Conflict):
                st.capture("t1", "IMG.JPG", JPEG, {})

    def test_adopt_after_staging_left_by_kill(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            s.exporter.export(pixels_u8=PX, shot_id=D,
                              record={"look_id": "stock"})
            s.exporter.set_protected(D, True)
            stage = root / f"store/staging/{D}"
            stage.mkdir()
            (stage / "image.jpg").write_bytes(b"partial")
            s.store.recover()
            s.exporter.recover_index()
            manifest = s.adopt_exported(D, "D.JPG")
            self.assertTrue(manifest["protect"])


class TestModalEpochABA(unittest.TestCase):
    def test_aba_flip_refuses_first_confirm(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            s.playback.refresh()
            s.playback._index = sorted(s.store.index()).index(B)
            s.playback.render()
            epoch0 = s.store.index()[B]["protect_epoch"]
            self.assertEqual(s.playback.key_trash(), "pb_open_trash")
            assert s._set_protect_both(B, True)
            assert s._set_protect_both(B, False)  # ABA: net unchanged
            self.assertEqual(s.store.index()[B]["protect_epoch"],
                             epoch0 + 2)
            self.assertFalse(s.store.index()[B]["protect"])
            self.assertEqual(s.playback.key_trash(), "")
            self.assertEqual(s.playback.banner,
                             "PROTECT CHANGED - CONFIRM AGAIN")
            self.assertIn(B, s.store.index())
            self.assertEqual(s.playback.key_trash(),
                             "trash_confirm_delete")
            self.assertNotIn(B, s.store.index())

    def test_aba_press_release_swallowed(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            s = session(root)
            s.playback.refresh()
            s.playback._index = sorted(s.store.index()).index(B)
            s.playback.render()
            self.assertEqual(s.playback.key_trash(), "pb_open_trash")
            s.playback.render()
            cx, cy = s.playback.region_center("trash_confirm_delete")
            s.playback.pointer_down(cx, cy, pointer_id=0)
            assert s._set_protect_both(B, True)
            assert s._set_protect_both(B, False)
            self.assertEqual(s.playback.pointer_up(cx, cy, pointer_id=0),
                             "")
            self.assertIn(B, s.store.index())

    def test_epoch_monotonic_and_legacy_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            st = g1.ShotStore(root / "st")
            st.capture("t1", "IMG.JPG", JPEG, {})
            self.assertEqual(st.index()["t1"]["protect_epoch"], 0)
            st.set_protect("t1", True)
            st.set_protect("t1", False)
            self.assertEqual(st.index()["t1"]["protect_epoch"], 2)
            # Legacy manifest without epoch reads as 0, then migrates.
            man = root / "st/captures/t1/manifest.json"
            data = json.loads(man.read_text())
            del data["protect_epoch"]
            man.write_text(json.dumps(data, sort_keys=True))
            self.assertNotIn("protect_epoch", st.index()["t1"])
            st.set_protect("t1", True)
            self.assertEqual(st.index()["t1"]["protect_epoch"], 1)


class MultiInjector:
    """ENOSPC at a set of write-boundary ordinals, or persistent
    from k (rollback writes fail too). Mirrors critic_s2 probes."""

    def __init__(self, targets=(), persistent_from=None):
        self.targets = set(targets)
        self.persistent_from = persistent_from
        self.count = 0
        self.fired = []

    def _hit(self):
        self.count += 1
        fire = self.count in self.targets or (
            self.persistent_from is not None
            and self.count >= self.persistent_from)
        if fire:
            self.fired.append(self.count)
        return fire

    def __enter__(self):
        inj = self
        self._orig = {name: getattr(os, name) for name in
                      ("open", "write", "fsync", "rename", "replace",
                       "link", "mkdir")}
        self._orig_wte = cap._write_tmp_excl

        def wrap(name):
            fn = inj._orig[name]

            def wrapper(*args, **kwargs):
                if name == "open":
                    flags = args[1] if len(args) > 1 else 0
                    mut = bool(flags & (os.O_CREAT | os.O_WRONLY
                                        | os.O_RDWR | os.O_TRUNC
                                        | os.O_APPEND))
                    if mut and inj._hit():
                        raise OSError(errno.ENOSPC, "patch1 ENOSPC open")
                    return fn(*args, **kwargs)
                if inj._hit():
                    raise OSError(errno.ENOSPC, f"patch1 ENOSPC {name}")
                return fn(*args, **kwargs)
            return wrapper

        for name in self._orig:
            setattr(os, name, wrap(name))
        orig_wte = self._orig_wte

        def wte(directory, prefix, suffix, writer, quarantine_dir=None):
            if inj._hit():
                def bad(fh):
                    fh.write(b"PARTIAL")
                    fh.flush()
                    raise OSError(errno.ENOSPC, "patch1 ENOSPC tmp")
                return orig_wte(directory, prefix, suffix, bad,
                                quarantine_dir)
            return orig_wte(directory, prefix, suffix, writer,
                            quarantine_dir)
        cap._write_tmp_excl = wte
        return self

    def __exit__(self, *exc):
        for name, fn in self._orig.items():
            setattr(os, name, fn)
        cap._write_tmp_excl = self._orig_wte
        return False


def dry_len(op):
    with tempfile.TemporaryDirectory() as td:
        s, _raw, _sha = fi.prepare(Path(td), op)
        with fi.WriteBoundaryInjector(td) as inj:
            try:
                fi.run_op(s, op)
            except Exception:
                pass
        return len(inj.trace)


def converge(op, targets=(), persistent_from=None):
    """Returns completed-state violations after <=3 recover+complete
    rounds (critic HARD definition)."""
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        s, raw, a_sha = fi.prepare(root, op)
        with MultiInjector(targets, persistent_from) as inj:
            try:
                fi.run_op(s, op)
            except Exception:
                pass
        if not inj.fired:
            return []
        final = None
        for _ in range(3):
            s.store.recover()
            s.exporter.recover_index()
            s.playback.refresh()
            s.playback.render()
            fi.complete(s, op)
            final = fi.check_invariants(root, s, raw, a_sha, op,
                                        "completed")
            if not final:
                return []
        return final


class TestMultiPersistentConvergence(unittest.TestCase):
    def test_critic_minimal_examples(self):
        # protect#4+#5, capture#26+#27, capture#13+#15 (ordinals may
        # shift with patch1; the pair/persistent sweeps below are the
        # authoritative check, these are the named repros).
        for op, pair in (("protect", (4, 5)), ("capture", (26, 27)),
                         ("capture", (13, 15))):
            self.assertEqual(converge(op, targets=pair), [],
                             f"{op}{pair}")

    def test_pairs_and_persistent_high_ops(self):
        # Full pair + persistent sweep for the HIGH ops; trash /
        # delete_protected / index_recover / store_recover are swept
        # by the critic probe suite (already robust pre-patch).
        for op in ("protect", "unprotect", "capture",
                   "adopt_protected"):
            n = dry_len(op)
            cases = [(pair, None) for pair in
                     itertools.combinations(range(1, n + 1), 2)]
            cases += [((), k) for k in range(1, n + 1)]
            for targets, persistent in cases:
                violations = converge(op, targets, persistent)
                self.assertEqual(
                    violations, [],
                    f"{op} targets={targets} persistent={persistent}")


if __name__ == "__main__":
    unittest.main()
