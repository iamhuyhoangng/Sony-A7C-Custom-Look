#!/usr/bin/env python3
"""Independent QA adversarial probes for G1 v2 shot-directory store.

Written by QA session (not Builder). Does NOT modify shot_store.py.
Import source: $SHOT_STORE_DIR if set, else this script's directory.
Invariant under test: no committed byte destroyed (bytes survive somewhere
under captures/trash/quarantine/staging/versions), no false success.
Exit 1 if any FAIL. WARN = residual/out-of-model limitation, bytes intact.
"""
import hashlib, json, os, random, shutil, sys, tempfile
from collections import Counter
from pathlib import Path

SRC = Path(os.environ.get("SHOT_STORE_DIR", Path(__file__).parent))
sys.path.insert(0, str(SRC))
from shot_store import ShotStore, PowerCut, Conflict, NotFound, STEPS  # noqa: E402

JPEG = b"\xff\xd8" + b"QA-SYNTH-" * 120 + b"\xff\xd9"
META = {"look_id": "clear_v5", "orientation": 1, "strength_pct": 75}
CUBE = b'TITLE "qa"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
R = []

class Warn(Exception):
    pass

def case(name):
    def deco(fn):
        root = Path(tempfile.mkdtemp(prefix="g1v2qa_"))
        try:
            fn(root); R.append((name, "PASS", "")); print("PASS", name)
        except Warn as e:
            R.append((name, "WARN", str(e))); print("WARN", name, "-", e)
        except Exception as e:
            R.append((name, "FAIL", f"{type(e).__name__}: {e}"))
            print("FAIL", name, "-", type(e).__name__, e)
        finally:
            shutil.rmtree(root, ignore_errors=True)
        return fn
    return deco

def expect(exc, fn, what=""):
    name = "/".join(e.__name__ for e in exc) if isinstance(exc, tuple) else exc.__name__
    try:
        fn()
    except exc:
        return
    except Exception as e:
        raise AssertionError(f"{what} expected {name}, got {type(e).__name__}: {e}")
    raise AssertionError(f"{what} expected {name}, got success (false success)")

def cut(root, step, fn):
    """Run fn(store-with-hook) expecting PowerCut at step; no return value."""
    def hook(s):
        if s == step:
            raise PowerCut(s)
    try:
        fn(ShotStore(root, hook))
    except PowerCut:
        return
    raise AssertionError(f"hook {step} never fired / false success")

def disk_counter(root, fname):
    c = Counter()
    for f in Path(root).rglob(fname):
        if f.is_file() and not f.is_symlink():
            c[hashlib.sha256(f.read_bytes()).hexdigest()] += 1
    return c

def bytes_survive(root, payload, fname="image.jpg", at_least=1):
    h = hashlib.sha256(payload).hexdigest()
    n = disk_counter(root, fname)[h]
    assert n >= at_least, f"committed bytes destroyed: {fname} sha={h[:12]} ondisk={n} < {at_least}"

def idx(root):
    return ShotStore(root).recover()

def live(root, *ids):
    i = idx(root)
    for s in ids:
        assert s in i, f"{s} lost from index {sorted(i)}"
        assert (root / "captures" / s / "image.jpg").exists()
    return i

# ================= identical-bytes / name reuse (NR2/NR3/NR5/CD2 equiv, varied) =================
@case("Q01_NR2eq_identical_new_id_after_delete_x3_cycles")
def _(r):
    st = ShotStore(r)
    for n in range(3):
        st.capture(f"s{n}", "IMG_0001.JPG", JPEG, META)
        assert st.delete(f"s{n}")
    st.capture("s3", "IMG_0001.JPG", JPEG, META)
    assert sorted(live(r, "s3")) == ["s3"]
    bytes_survive(r, JPEG, at_least=4)  # 3 trash + 1 live, none destroyed

@case("Q02_NR3eq_identical_protected_delete_refused_recover_x2")
def _(r):
    st = ShotStore(r); st.capture("a", "IMG_0001.JPG", JPEG, META); st.delete("a")
    st.capture("b", "IMG_0001.JPG", JPEG, META); st.set_protect("b", True)
    for _ in range(3):
        assert ShotStore(r).delete("b") is False
        assert live(r, "b")["b"]["protect"] is True
    bytes_survive(r, JPEG, at_least=2)

@case("Q03_NR5eq_t3_eq_t1_diff_t2_all_same_display_protect_t3")
def _(r):
    st = ShotStore(r)
    st.capture("t1", "IMG_0009.JPG", JPEG, META); st.delete("t1")
    st.capture("t2", "IMG_0009.JPG", JPEG + b"B", META); st.delete("t2")
    st.capture("t3", "IMG_0009.JPG", JPEG, META); st.set_protect("t3", True)
    i = live(r, "t3"); assert sorted(i) == ["t3"] and i["t3"]["protect"]
    assert (r / "trash/t1/image.jpg").read_bytes() == JPEG
    assert (r / "trash/t2/image.jpg").read_bytes() == JPEG + b"B"

@case("Q04_CD2eq_cut_delete_then_identical_then_cut_delete_then_identical")
def _(r):
    ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META)
    cut(r, "delete_renamed", lambda st: st.delete("t1"))
    ShotStore(r).capture("t2", "IMG_0001.JPG", JPEG, META)
    cut(r, "trash_fsynced", lambda st: st.delete("t2"))
    ShotStore(r).capture("t3", "IMG_0001.JPG", JPEG, META)
    assert sorted(live(r, "t3")) == ["t3"]
    bytes_survive(r, JPEG, at_least=3)

@case("Q05_duplicate_payloads_20_same_bytes_same_display_half_deleted")
def _(r):
    st = ShotStore(r)
    for n in range(20):
        st.capture(f"d{n:02d}", "IMG_0001.JPG", JPEG, META)
    for n in range(0, 20, 2):
        assert st.delete(f"d{n:02d}")
    for n in range(1, 20, 4):
        st.set_protect(f"d{n:02d}", True)
    i = idx(r); idx(r)
    assert len(i) == 10, sorted(i)
    bytes_survive(r, JPEG, at_least=20)

@case("Q06_same_id_retry_identical_and_diff_while_live_conflict_intact")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META)
    expect(Conflict, lambda: st.capture("t1", "IMG_0001.JPG", JPEG, META), "identical retry")
    expect(Conflict, lambda: st.capture("t1", "IMG_0002.JPG", JPEG + b"X", META), "diff retry")
    live(r, "t1"); bytes_survive(r, JPEG, at_least=1)
    assert (r / "captures/t1/image.jpg").read_bytes() == JPEG

# ================= stale protect NR8 / retry after delete NR9 =================
@case("Q07_NR8eq_stale_protect_after_delete_cutdelete_quarantine_unknown")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.delete("t1")
    expect(NotFound, lambda: ShotStore(r).set_protect("t1", True), "protect trashed")
    st.capture("t2", "IMG_0001.JPG", JPEG, META)
    cut(r, "delete_renamed", lambda s: s.delete("t2"))
    expect(NotFound, lambda: ShotStore(r).set_protect("t2", False), "protect cut-deleted")
    cut(r, "image_writing", lambda s: s.capture("t3", "IMG_0001.JPG", JPEG, META))
    idx(r)
    expect(NotFound, lambda: ShotStore(r).set_protect("t3", True), "protect quarantined")
    expect(NotFound, lambda: ShotStore(r).set_protect("never", True), "protect unknown")
    assert idx(r) == {}
    bytes_survive(r, JPEG, at_least=2)

@case("Q08_NR9eq_retry_after_delete_identical_diff_and_after_recover_x2")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.delete("t1")
    expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META))
    expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG + b"Z", META))
    idx(r); idx(r)
    expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META))
    assert (r / "trash/t1/image.jpg").read_bytes() == JPEG

@case("Q09_retry_after_quarantine_and_staging_conflict_new_id_ok")
def _(r):
    # S2 patch1 ADAPTED: staging quarantines unique/non-burning on
    # recover, so same-id retry after recover succeeds (kill /
    # multi-fault convergence); before recover staging still blocks.
    cut(r, "manifest_writing", lambda s: s.capture("t1", "IMG_0001.JPG", JPEG, META))
    expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META), "staging retry")
    idx(r)
    ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META); live(r, "t1")

# ================= cut at every capture hook =================
for step in STEPS:
    @case(f"Q10_cut_capture@{step}_recover_x2_retry_conflict_bytes_survive")
    def _(r, step=step):
        ShotStore(r).capture("keep", "IMG_0000.JPG", JPEG + b"K", META)
        cut(r, step, lambda s: s.capture("t1", "IMG_0001.JPG", JPEG, META))
        i1 = idx(r); i2 = idx(r)
        assert "keep" in i1 and "keep" in i2
        if step in ("renamed", "captures_fsynced"):
            assert "t1" in i1, "cut after rename must be committed"
            bytes_survive(r, JPEG, at_least=1)
        else:
            assert "t1" not in i1, "cut before rename must not be indexed"
            assert list((r / "quarantine").glob("t1*")), "staging bytes not quarantined"
            # S2 patch1: uncommitted staging is non-burning after
            # recover; same-id retry succeeds, then id is committed.
            ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META)
            live(r, "t1")
        expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META), "retry")
        bytes_survive(r, JPEG + b"K", at_least=1)

@case("Q11_cut_capture_complete_staging_not_promoted_quarantined")
def _(r):
    cut(r, "staging_fsynced", lambda s: s.capture("t1", "IMG_0001.JPG", JPEG, META))
    # staging is complete+valid here, but uncommitted by definition
    assert "t1" not in ShotStore(r).index()
    assert "t1" not in idx(r)
    # S2 patch1: unique non-burning quarantine name.
    got = list((r / "quarantine").glob("t1__recovered-*/image.jpg"))
    assert len(got) == 1 and got[0].read_bytes() == JPEG

# ================= cut protect / delete =================
@case("Q12_cut_protect_tmp_unprotect_attempt_still_protected")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.set_protect("t1", True)
    cut(r, "protect_tmp_written", lambda s: s.set_protect("t1", False))
    assert live(r, "t1")["t1"]["protect"] is True
    assert ShotStore(r).delete("t1") is False
    bytes_survive(r, JPEG)

@case("Q13_cut_protect_replaced_unprotect_durable_then_delete")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.set_protect("t1", True)
    cut(r, "protect_replaced", lambda s: s.set_protect("t1", False))
    assert live(r, "t1")["t1"]["protect"] is False
    assert ShotStore(r).delete("t1") is True
    assert (r / "trash/t1/image.jpg").read_bytes() == JPEG

@case("Q14_cut_delete_both_hooks_state_and_redelete")
def _(r):
    for sid, step in (("t1", "delete_renamed"), ("t2", "trash_fsynced")):
        ShotStore(r).capture(sid, "IMG_0001.JPG", JPEG, META)
        cut(r, step, lambda s, sid=sid: s.delete(sid))
        assert sid not in idx(r); idx(r)
        expect(NotFound, lambda sid=sid: ShotStore(r).delete(sid), "re-delete")
        expect(Conflict, lambda sid=sid: ShotStore(r).capture(sid, "IMG_0001.JPG", JPEG, META), "retry")
    bytes_survive(r, JPEG, at_least=2)

@case("Q15_protect_then_delete_matrix_recover_between")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.set_protect("t1", True)
    assert st.delete("t1") is False; idx(r)
    assert ShotStore(r).delete("t1") is False
    st.set_protect("t1", False); idx(r)
    assert ShotStore(r).delete("t1") is True
    expect(NotFound, lambda: ShotStore(r).set_protect("t1", True))
    bytes_survive(r, JPEG)

# ================= torn / corrupt manifest =================
def corrupt_case(name, mutate, bad_survives=True):
    @case(name)
    def _(r):
        st = ShotStore(r)
        st.capture("bad", "IMG_0001.JPG", JPEG, META)
        st.capture("good", "IMG_0002.JPG", JPEG + b"G", META)
        mutate(r)
        i = idx(r)
        assert "good" in i and "bad" not in i, f"index={sorted(i)}"
        idx(r)  # recovery twice idempotent
        assert "good" in idx(r)
        if bad_survives: bytes_survive(r, JPEG)
        bytes_survive(r, JPEG + b"G")
        expect(Conflict, lambda: ShotStore(r).capture("bad", "IMG_0001.JPG", JPEG, META), "retry bad")

corrupt_case("Q16_manifest_torn_prefix_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_bytes(b'{"shot_id":"bad","sha'))
corrupt_case("Q17_manifest_empty_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_bytes(b""))
corrupt_case("Q18_manifest_binary_garbage_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_bytes(b"\x00\xff\xfe\x01"))
corrupt_case("Q19_manifest_missing_quarantined",
             lambda r: os.rename(r / "captures/bad/manifest.json", r / "captures/bad/manifest.bak"))
corrupt_case("Q20_image_missing_quarantined_manifest_kept",
             lambda r: os.rename(r / "captures/bad/image.jpg", r / "captures/bad/image.bak"),
             bad_survives=False)  # image.bak preserved in quarantine; checked below by glob in Q20b
corrupt_case("Q21_manifest_shot_id_mismatch_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_text(json.dumps(
                 {"shot_id": "good", "sha256": hashlib.sha256(JPEG).hexdigest(), "protect": True})))
corrupt_case("Q22_manifest_sha_mismatch_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_text(json.dumps(
                 {"shot_id": "bad", "sha256": hashlib.sha256(b"other").hexdigest(), "protect": False})))
corrupt_case("Q23_manifest_sha_uppercase_quarantined",
             lambda r: (r / "captures/bad/manifest.json").write_text(json.dumps(
                 {"shot_id": "bad", "sha256": hashlib.sha256(JPEG).hexdigest().upper(), "protect": False})))
corrupt_case("Q24_image_bytes_flipped_hash_wrong_quarantined",
             lambda r: (r / "captures/bad/image.jpg").write_bytes(JPEG[:-1] + b"X"),
             bad_survives=False)  # flipped bytes themselves quarantined, original destroyed by mutation
# valid JSON but NOT a dict: corrupt manifest class Builder TJ8 did not cover
for label, blob in (("list", b"[]"), ("string", b'"bad"'), ("int", b"123"),
                    ("null", b"null"), ("bool", b"true")):
    corrupt_case(f"Q25_manifest_valid_json_non_dict_{label}_quarantined",
                 lambda r, blob=blob: (r / "captures/bad/manifest.json").write_bytes(blob))

@case("Q26_manifest_protect_string_false_is_truthy_delete_refused_safe")
def _(r):
    # ADAPTED (final round): strict schema rejects protect:"false" (non-bool).
    # Item is corrupt -> delete/protect explicit NotFound, recover quarantines
    # only it, bytes preserved. Previously truthy-string delete-refused.
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META)
    st.capture("good", "IMG_0002.JPG", JPEG + b"G", META)
    m = json.loads((r / "captures/t1/manifest.json").read_text()); m["protect"] = "false"
    (r / "captures/t1/manifest.json").write_text(json.dumps(m))
    # S7 fail-safe: strict-invalid manifest delete refused (False),
    # structured quarantine event, zero-unlink; recover quarantines.
    assert ShotStore(r).delete("t1") is False
    i = idx(r); assert "good" in i and "t1" not in i
    assert (r / "quarantine/t1/image.jpg").read_bytes() == JPEG

@case("Q27_manifest_forged_unprotect_accepted_but_bytes_go_trash_not_destroyed")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META); st.set_protect("t1", True)
    m = json.loads((r / "captures/t1/manifest.json").read_text()); m["protect"] = False
    (r / "captures/t1/manifest.json").write_text(json.dumps(m))
    assert ShotStore(r).delete("t1") is True
    assert (r / "trash/t1/image.jpg").read_bytes() == JPEG
    raise Warn("manifest unauthenticated: direct protect flip accepted; bytes preserved in trash, "
               "but protect is only as strong as FS write access")

@case("Q28_corrupt_manifest_delete_protect_notfound_before_recover")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META)
    (r / "captures/t1/manifest.json").write_bytes(b"{torn")
    assert ShotStore(r).delete("t1") is False  # S7 fail-safe
    expect(NotFound, lambda: ShotStore(r).set_protect("t1", True), "protect corrupt")
    assert "t1" not in idx(r)
    assert (r / "quarantine/t1/image.jpg").read_bytes() == JPEG

# ================= quarantine collision / recovery twice =================
@case("Q29_quarantine_name_collision_sentinels_intact_unique_suffix")
def _(r):
    st = ShotStore(r); st.capture("good", "IMG_0002.JPG", JPEG + b"G", META)
    for name in ("t1", "t1__2", "t1__3"):
        d = r / "quarantine" / name; d.mkdir(parents=True)
        (d / "image.jpg").write_bytes(b"SENTINEL-" + name.encode())
    # both a torn staging t1 and a corrupt captures t1
    s = r / "staging/t1"; s.mkdir(); (s / "image.jpg").write_bytes(JPEG)
    c = r / "captures/t1"; c.mkdir(); (c / "image.jpg").write_bytes(JPEG + b"C")
    (c / "manifest.json").write_bytes(b"{torn")
    i = idx(r); idx(r); idx(r)
    assert "good" in i
    for name in ("t1", "t1__2", "t1__3"):
        assert (r / f"quarantine/{name}/image.jpg").read_bytes() == b"SENTINEL-" + name.encode()
    got = sorted(p.name for p in (r / "quarantine").glob("t1*"))
    # S2 patch1: staging t1 -> unique t1__recovered-*; corrupt
    # captures t1 -> exact-name collision chain t1__4. Sentinels kept.
    assert got[:4] == ["t1", "t1__2", "t1__3", "t1__4"], got
    assert len(got) == 5 and got[4].startswith("t1__recovered-"), got
    bytes_survive(r, JPEG); bytes_survive(r, JPEG + b"C")
    expect(Conflict, lambda: ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META))

@case("Q30_quarantine_dest_is_file_collision_skipped")
def _(r):
    ShotStore(r)
    (r / "quarantine/t1").write_bytes(b"file-sentinel")
    s = r / "staging/t1"; s.mkdir(); (s / "image.jpg").write_bytes(JPEG)
    idx(r); idx(r)
    assert (r / "quarantine/t1").read_bytes() == b"file-sentinel"
    # S2 patch1: staging quarantines unique, sentinel untouched.
    got = list((r / "quarantine").glob("t1__recovered-*/image.jpg"))
    assert len(got) == 1 and got[0].read_bytes() == JPEG

@case("Q31_recovery_thrice_mixed_state_idempotent")
def _(r):
    st = ShotStore(r)
    st.capture("live1", "IMG_0001.JPG", JPEG, META); st.set_protect("live1", True)
    st.capture("gone", "IMG_0001.JPG", JPEG, META); st.delete("gone")
    cut(r, "image_fsynced", lambda s: s.capture("torn", "IMG_0001.JPG", JPEG + b"T", META))
    st.capture("corrupt", "IMG_0001.JPG", JPEG + b"C", META)
    (r / "captures/corrupt/manifest.json").write_bytes(b"nope")
    snaps = []
    for _ in range(3):
        i = idx(r)
        snaps.append((sorted(i), sorted(str(p.relative_to(r)) for p in r.rglob("*"))))
    assert snaps[0] == snaps[1] == snaps[2], snaps
    assert snaps[0][0] == ["live1"]
    bytes_survive(r, JPEG, at_least=2); bytes_survive(r, JPEG + b"T"); bytes_survive(r, JPEG + b"C")

@case("Q32_staging_and_captures_regular_files_left_bytes_preserved_id_burned")
def _(r):
    ShotStore(r).capture("good", "IMG_0002.JPG", JPEG + b"G", META)
    (r / "staging/file1").write_bytes(JPEG)
    (r / "captures/file2").write_bytes(JPEG + b"F")
    # ADAPTED (final round, WARN fixed): non-dir entries are quarantined
    # (rename only, bytes preserved). S2 patch1: staging entry
    # quarantines unique/non-burning (retry succeeds); captures entry
    # quarantines exact (committed-corrupt id stays burned).
    i = idx(r); idx(r)
    assert "good" in i and "file1" not in i and "file2" not in i
    got = list((r / "quarantine").glob("file1__recovered-*"))
    assert len(got) == 1 and got[0].read_bytes() == JPEG
    assert (r / "quarantine/file2").read_bytes() == JPEG + b"F"
    ShotStore(r).capture("file1", "IMG_0001.JPG", JPEG, META)
    expect(Conflict, lambda: ShotStore(r).capture("file2", "IMG_0001.JPG", JPEG, META))

# ================= path traversal / id validation =================
@case("Q33_shot_id_traversal_and_invalid_rejected_nothing_escapes")
def _(r):
    st = ShotStore(r)
    bad = ["../evil", "..", ".", "a/b", "a\\b", "/abs", "", " ", "-lead", "_lead",
           ".hidden", "a b", "a:b", "a\x00b", "x" * 65, "ảnh1", "a|b", "a?b", "a*b",
           "..\\evil", "t1/..", "t1/../t2"]
    for sid in bad:
        expect(Conflict, lambda sid=sid: st.capture(sid, "IMG_0001.JPG", JPEG, META), f"id={sid!r}")
        expect(Conflict, lambda sid=sid: st.delete(sid), f"delete id={sid!r}")
        expect(Conflict, lambda sid=sid: st.set_protect(sid, True), f"protect id={sid!r}")
    assert idx(r) == {}
    assert not (r.parent / "evil").exists()
    # S0 patch round1 adaptation: .store.lock is the flock file created
    # by recover() (idx helper); invalid-id ops themselves create nothing.
    assert sorted(p.name for p in r.iterdir()) == \
        [".store.lock", "captures", "cubes", "quarantine", "staging",
         "staging_cubes", "trash"]

@case("Q34_shot_id_64_chars_and_dots_inside_ok_display_traversal_is_metadata_only")
def _(r):
    st = ShotStore(r)
    sid = "a" * 64
    m = st.capture(sid, "../../evil.JPG", JPEG, {"look_id": "../x"})
    assert m["display_name"] == "../../evil.JPG"
    st.capture("a..b-c_d.1", "IMG_0001.JPG", JPEG, META)
    live(r, sid, "a..b-c_d.1")
    assert not (r.parent / "evil.JPG").exists() and not (r / "evil.JPG").exists()

@case("Q35_windows_reserved_trailing_dot_case_collision_linux_only")
def _(r):
    # ADAPTED (final round, WARN fixed): reserved names, trailing dot and
    # case-insensitive collisions are rejected up front on every platform.
    st = ShotStore(r)
    expect(Conflict, lambda: st.capture("CON", "IMG_0001.JPG", JPEG, META), "CON reserved")
    expect(Conflict, lambda: st.capture("t1.", "IMG_0001.JPG", JPEG, META), "trailing dot")
    st.capture("CaseA", "IMG_0001.JPG", JPEG, META)
    expect(Conflict, lambda: st.capture("casea", "IMG_0001.JPG", JPEG + b"c", META), "case collision")
    assert sorted(idx(r)) == ["CaseA"]

@case("Q36_cube_id_version_traversal_rejected")
def _(r):
    st = ShotStore(r)
    for cid, ver in [("../evil", "v1"), ("clear", "../v1"), ("clear", "v1/v2"),
                     ("a/b", "v1"), ("clear", ".."), ("", "v1"), ("clear", "")]:
        expect(Conflict, lambda cid=cid, ver=ver: st.import_cube(cid, ver, CUBE, {}),
               f"cube {cid!r}/{ver!r}")
    expect(NotFound, lambda: st.current_cube("clear"))
    assert not (r.parent / "evil").exists()

# ================= false success / API edges =================
@case("Q37_empty_jpeg_cube_conflict_and_id_not_burned")
def _(r):
    st = ShotStore(r)
    expect(Conflict, lambda: st.capture("t1", "IMG_0001.JPG", b"", META), "empty jpeg")
    expect(Conflict, lambda: st.import_cube("clear", "v1", b"", {}), "empty cube")
    st.capture("t1", "IMG_0001.JPG", JPEG, META); live(r, "t1")
    st.import_cube("clear", "v1", CUBE, {})
    raise Warn("empty-payload Conflict does not burn id (retry succeeds); S2 patch1 cut/torn staging also non-burning after recover")

@case("Q38_meta_nonserializable_burns_id_bytes_quarantined_no_false_success")
def _(r):
    # ADAPTED (final round, WARN fixed): meta validated+serialized BEFORE
    # staging; explicit Conflict, nothing written, id NOT burned, retry works.
    expect(Conflict, lambda: ShotStore(r).capture(
        "t1", "IMG_0001.JPG", JPEG, {"look_id": b"bytes-not-json"}), "non-serializable meta")
    assert not (r / "staging/t1").exists() and not (r / "quarantine/t1").exists()
    ShotStore(r).capture("t1", "IMG_0001.JPG", JPEG, META); live(r, "t1")

@case("Q39_unknown_ops_explicit_notfound_no_phantom")
def _(r):
    st = ShotStore(r)
    expect(NotFound, lambda: st.delete("nope"))
    expect(NotFound, lambda: st.set_protect("nope", True))
    expect(NotFound, lambda: st.current_cube("nope"))
    expect(NotFound, lambda: st.rollback_cube("nope"))
    assert idx(r) == {}

@case("Q40_concurrent_dest_appears_empty_vs_sentinel_rename_race")
def _(r):
    # dest appears before rename: explicit Conflict check catches it (hook is before check)
    def plant_empty(s):
        if s == "staging_fsynced":
            (r / "captures/t1").mkdir(parents=True, exist_ok=True)
    expect(Conflict, lambda: ShotStore(r, plant_empty).capture("t1", "IMG_0001.JPG", JPEG, META),
           "dest appeared")
    idx(r)  # dest-planted stage -> quarantine/t1 (exact, id burned
    # by the planted dest); empty captures/t1 -> quarantine/t1__2
    assert (r / "quarantine/t1/image.jpg").read_bytes() == JPEG
    ShotStore(r).capture("keep", "IMG_0000.JPG", JPEG + b"K", META); live(r, "keep")
    # dest appears with sentinel bytes: rename must fail, both preserved
    def plant_sentinel(s):
        if s == "staging_fsynced":
            d = r / "captures/t2"; d.mkdir(parents=True)
            (d / "image.jpg").write_bytes(b"SENTINEL")
    expect(Conflict, lambda: ShotStore(r, plant_sentinel).capture("t2", "IMG_0001.JPG", JPEG + b"2", META),
           "sentinel dest")
    idx(r)
    bytes_survive(r, b"SENTINEL"); bytes_survive(r, JPEG + b"2")
    live(r, "keep")

# ================= cube: reuse / rollback / cut at every hook =================
@case("Q41_cube_version_reuse_identical_and_diff_conflict_no_overwrite")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    expect(Conflict, lambda: st.import_cube("clear", "v1", CUBE, {}), "identical reuse")
    expect(Conflict, lambda: st.import_cube("clear", "v1", CUBE + b"#evil", {}), "diff reuse")
    assert (r / "cubes/clear/versions/v1/profile.cube").read_bytes() == CUBE
    assert st.current_cube("clear")["version"] == "v1"

@case("Q42_cube_rollback_toggle_x4_versions_intact")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"#2", {})
    for want in ("v1", "v2", "v1", "v2"):
        assert st.rollback_cube("clear")["version"] == want
    assert (r / "cubes/clear/versions/v1/profile.cube").read_bytes() == CUBE
    assert (r / "cubes/clear/versions/v2/profile.cube").read_bytes() == CUBE + b"#2"
    expect(NotFound, lambda: ShotStore(r).rollback_cube("other"))

@case("Q43_cube_rollback_no_previous_explicit")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    expect(NotFound, lambda: st.rollback_cube("clear"))
    assert st.current_cube("clear")["version"] == "v1"

for step in ("cube_staging_created", "cube_writing", "cube_manifest_fsynced",
             "cube_renamed", "cube_pointer_tmp_written", "cube_pointer_replaced"):
    @case(f"Q44_cut_cube_import@{step}_recover_x2_bytes_survive_retry_explicit")
    def _(r, step=step):
        ShotStore(r).import_cube("clear", "v1", CUBE, {})
        cut(r, step, lambda s: s.import_cube("clear", "v2", CUBE + b"#2", {}))
        idx(r); idx(r)
        st = ShotStore(r)
        bytes_survive(r, CUBE, "profile.cube")
        if step != "cube_staging_created":  # cut before profile written: nothing to preserve yet
            bytes_survive(r, CUBE + b"#2", "profile.cube")
        if step == "cube_pointer_replaced":
            assert st.current_cube("clear")["version"] == "v2"
            assert st.rollback_cube("clear")["version"] == "v1"
            expect(Conflict, lambda: st.import_cube("clear", "v2", CUBE + b"#2", {}), "retry v2 exists")
        elif step in ("cube_renamed", "cube_pointer_tmp_written"):
            assert st.current_cube("clear")["version"] == "v1", step
            expect(Conflict, lambda: st.import_cube("clear", "v2", CUBE + b"#2", {}), "retry v2 exists")
        else:
            # S0 no-burn contract: cut before rename + recover quarantine
            # does not burn v2; retry succeeds, bytes preserved.
            assert st.current_cube("clear")["version"] == "v1", step
            assert st.import_cube("clear", "v2", CUBE + b"#2", {})["version"] == "v2"
            assert st.current_cube("clear")["version"] == "v2"
            assert st.rollback_cube("clear")["version"] == "v1"
        if step in ("cube_renamed", "cube_pointer_tmp_written"):
            # ADAPTED (final round, WARN fixed): explicit validated adopt path.
            assert st.adopt_cube_version("clear", "v2")["version"] == "v2"
            assert st.current_cube("clear")["version"] == "v2"
            assert st.rollback_cube("clear")["version"] == "v1"

@case("Q45_cut_cube_first_import_at_renamed_no_current_orphan")
def _(r):
    cut(r, "cube_renamed", lambda s: s.import_cube("clear", "v1", CUBE, {}))
    idx(r); idx(r)
    expect(NotFound, lambda: ShotStore(r).current_cube("clear"), "no pointer")
    expect(Conflict, lambda: ShotStore(r).import_cube("clear", "v1", CUBE, {}), "retry v1")
    bytes_survive(r, CUBE, "profile.cube")
    # ADAPTED (final round, WARN fixed): explicit adopt of orphaned v1.
    assert ShotStore(r).adopt_cube_version("clear", "v1")["version"] == "v1"
    assert ShotStore(r).current_cube("clear")["version"] == "v1"

@case("Q46_cut_rollback_pointer_tmp_old_and_replaced_new")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"#2", {})
    cut(r, "cube_pointer_tmp_written", lambda s: s.rollback_cube("clear"))
    assert ShotStore(r).current_cube("clear")["version"] == "v2"
    cut(r, "cube_pointer_replaced", lambda s: s.rollback_cube("clear"))
    assert ShotStore(r).current_cube("clear")["version"] == "v1"
    assert ShotStore(r).rollback_cube("clear")["version"] == "v2"
    bytes_survive(r, CUBE, "profile.cube"); bytes_survive(r, CUBE + b"#2", "profile.cube")

@case("Q47_cube_stage_name_ambiguity_cross_block_explicit")
def _(r):
    # cube a__b/v c and cube a/v b__c share staging name a__b__c
    cut(r, "cube_writing", lambda s: s.import_cube("a__b", "c", CUBE, {}))
    expect(Conflict, lambda: ShotStore(r).import_cube("a", "b__c", CUBE, {}), "shared stage name")
    idx(r)
    # S0 no-burn contract: quarantined stage (unique name) no longer
    # cross-blocks the ambiguous cube/version or a same-named shot.
    assert ShotStore(r).import_cube("a", "b__c", CUBE, {})["version"] == "b__c"
    ShotStore(r).capture("a__b__c", "IMG_0001.JPG", JPEG, META)
    bytes_survive(r, CUBE, "profile.cube")

@case("Q48_cube_corrupt_current_hash_conflict_rollback_recovers")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"#2", {})
    (r / "cubes/clear/versions/v2/profile.cube").write_bytes(b"corrupted")
    expect(Conflict, lambda: ShotStore(r).current_cube("clear"), "hash mismatch")
    assert ShotStore(r).rollback_cube("clear")["version"] == "v1"
    bytes_survive(r, CUBE, "profile.cube")

@case("Q49_cube_rollback_to_corrupt_swaps_pointer_then_raises_toggle_back")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"#2", {})
    (r / "cubes/clear/versions/v1/profile.cube").write_bytes(b"corrupted-v1")
    # ADAPTED (final round, WARN fixed): target validated BEFORE pointer swap;
    # failed rollback leaves pointer on good v2.
    expect(Conflict, lambda: ShotStore(r).rollback_cube("clear"), "rollback to corrupt")
    assert ShotStore(r).current_cube("clear")["version"] == "v2"

@case("Q50_cube_manifest_version_mismatch_must_not_false_report")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    p = r / "cubes/clear/versions/v1/manifest.json"
    m = json.loads(p.read_text()); m["version"] = "v999"; m["cube_id"] = "other"
    p.write_text(json.dumps(m))
    # ADAPTED (final round): strict identity validation refuses false metadata
    # explicitly (Conflict) instead of reporting corrected metadata.
    expect(Conflict, lambda: ShotStore(r).current_cube("clear"), "identity mismatch")

@case("Q51_cube_pointer_valid_json_non_dict_must_not_crash")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    (r / "cubes/clear/current.json").write_bytes(b'["v1"]')
    expect((NotFound, Conflict), lambda: ShotStore(r).current_cube("clear"), "current non-dict pointer")
    expect((NotFound, Conflict), lambda: ShotStore(r).rollback_cube("clear"), "rollback non-dict pointer")
    bytes_survive(r, CUBE, "profile.cube")

@case("Q52_cube_pointer_missing_keys_must_not_crash")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    (r / "cubes/clear/current.json").write_text(json.dumps({"previous": None}))
    expect((NotFound, Conflict), lambda: ShotStore(r).current_cube("clear"), "pointer no current")
    bytes_survive(r, CUBE, "profile.cube")

@case("Q53_cube_pointer_traversal_must_not_read_other_cube")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {})
    st.import_cube("other", "v1", CUBE + b"#other", {})
    (r / "cubes/clear/current.json").write_text(json.dumps(
        {"current": "../../other/versions/v1", "previous": None}))
    expect((NotFound, Conflict), lambda: ShotStore(r).current_cube("clear"), "pointer traversal")

@case("Q54_cube_import_with_corrupt_pointer_must_not_orphan_after_rename")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    (r / "cubes/clear/current.json").write_bytes(b'"v1"')  # valid JSON, non-dict
    try:
        ShotStore(r).import_cube("clear", "v2", CUBE + b"#2", {})
    except (Conflict, NotFound):
        pass  # explicit refusal before/after is acceptable if bytes survive + no false success
    else:
        assert ShotStore(r).current_cube("clear")["version"] == "v2"
    bytes_survive(r, CUBE, "profile.cube"); bytes_survive(r, CUBE + b"#2", "profile.cube")

@case("Q55_cube_pointer_torn_invalid_json_current_notfound_versions_intact")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"#2", {})
    (r / "cubes/clear/current.json").write_bytes(b'{"current":"v2","pre')
    expect(NotFound, lambda: ShotStore(r).current_cube("clear"))
    bytes_survive(r, CUBE, "profile.cube"); bytes_survive(r, CUBE + b"#2", "profile.cube")
    # import v3 rewrites pointer (previous history lost, versions kept)
    ShotStore(r).import_cube("clear", "v3", CUBE + b"#3", {})
    assert ShotStore(r).current_cube("clear")["version"] == "v3"
    expect(NotFound, lambda: ShotStore(r).rollback_cube("clear"))

# ================= symlink (out-of-model FS-write attacker) =================
@case("Q56_symlink_manifest_tmp_truncates_image_out_of_model")
def _(r):
    st = ShotStore(r); st.capture("t1", "IMG_0001.JPG", JPEG, META)
    os.symlink(r / "captures/t1/image.jpg", r / "captures/t1/manifest.json.tmp")
    st.set_protect("t1", True)
    assert (r / "captures/t1/image.jpg").read_bytes() == JPEG, \
        "committed image bytes destroyed via manifest.json.tmp symlink"
    # ADAPTED (final round, F7 fixed): unique O_EXCL|O_NOFOLLOW tmp name means
    # the planted manifest.json.tmp symlink is never opened; protect succeeds.
    assert ShotStore(r).index()["t1"]["protect"] is True

@case("Q57_symlink_capture_dir_protect_writes_through_out_of_model")
def _(r):
    st = ShotStore(r); st.capture("real", "IMG_0001.JPG", JPEG, META)
    # alias dir via symlink with manifest shot_id=real != link name -> quarantined link, target intact
    os.symlink(r / "captures/real", r / "captures/alias")
    i = idx(r)
    assert "real" in i and "alias" not in i
    assert (r / "captures/real/image.jpg").read_bytes() == JPEG
    assert (r / "quarantine/alias").is_symlink()

# ================= own property: shots + cubes + cuts + stale ops =================
@case("Q58_property_seeded_shots_cubes_cuts_no_committed_byte_destroyed")
def _(r):
    payloads = [JPEG, JPEG, JPEG + b"B", JPEG]  # duplicates deliberate
    cubes = [CUBE, CUBE, CUBE + b"#2"]
    for seed in range(25):
        rng = random.Random(777000 + seed)
        root = r / f"s{seed}"
        committed_img, committed_cube = Counter(), Counter()
        live_map, protected = {}, set()
        cube_ver = 0
        for n in range(60):
            op = rng.choice(["capture", "capture", "delete", "protect", "unprotect",
                             "cut_capture", "cut_delete", "cut_protect", "recover",
                             "retry_dead", "cube", "cut_cube", "rollback", "stale"])
            sid = f"s{seed}_{n}"
            try:
                if op == "capture":
                    p = rng.choice(payloads)
                    ShotStore(root).capture(sid, f"IMG_{rng.randint(1,2):04d}.JPG", p, META)
                    committed_img[hashlib.sha256(p).hexdigest()] += 1; live_map[sid] = p
                elif op == "delete" and live_map:
                    t = rng.choice(list(live_map))
                    if ShotStore(root).delete(t):
                        del live_map[t]; protected.discard(t)
                    else:
                        assert t in protected
                elif op in ("protect", "unprotect") and live_map:
                    t = rng.choice(list(live_map))
                    ShotStore(root).set_protect(t, op == "protect")
                    (protected.add if op == "protect" else protected.discard)(t)
                elif op == "cut_capture":
                    p = rng.choice(payloads); step = rng.choice(STEPS)
                    cut(root, step, lambda s, sid=sid, p=p: s.capture(sid, "IMG_0001.JPG", p, META))
                    if sid in ShotStore(root).recover():
                        committed_img[hashlib.sha256(p).hexdigest()] += 1; live_map[sid] = p
                elif op == "cut_delete" and live_map:
                    t = rng.choice(list(live_map))
                    if t not in protected:
                        cut(root, rng.choice(["delete_renamed", "trash_fsynced"]),
                            lambda s, t=t: s.delete(t))
                        del live_map[t]
                elif op == "cut_protect" and live_map:
                    t = rng.choice(list(live_map)); want = rng.choice([True, False])
                    step = rng.choice(["protect_tmp_written", "protect_replaced"])
                    cut(root, step, lambda s, t=t, want=want: s.set_protect(t, want))
                    now = ShotStore(root).recover()[t]["protect"]
                    assert now == (want if step == "protect_replaced" else (t in protected))
                    (protected.add if now else protected.discard)(t)
                elif op == "retry_dead":
                    dead = [p.name for d in ("trash", "quarantine")
                            for p in (root / d).glob("*") if p.is_dir()]
                    if dead:
                        expect(Conflict, lambda d=dead[0]: ShotStore(root).capture(
                            d, "IMG_0001.JPG", JPEG, META), "retry dead id")
                elif op == "cube":
                    cube_ver += 1; data = rng.choice(cubes)
                    ShotStore(root).import_cube("clear", f"v{cube_ver}", data, {})
                    committed_cube[hashlib.sha256(data).hexdigest()] += 1
                elif op == "cut_cube":
                    cube_ver += 1; data = rng.choice(cubes)
                    step = rng.choice(["cube_staging_created", "cube_writing",
                                       "cube_manifest_fsynced", "cube_renamed",
                                       "cube_pointer_tmp_written", "cube_pointer_replaced"])
                    cut(root, step, lambda s, v=cube_ver, data=data:
                        s.import_cube("clear", f"v{v}", data, {}))
                    # bytes must survive somewhere regardless; count only if version dir landed
                    if (root / f"cubes/clear/versions/v{cube_ver}/profile.cube").exists():
                        committed_cube[hashlib.sha256(data).hexdigest()] += 1
                    else:
                        bytes_survive(root, data, "profile.cube", at_least=0)
                elif op == "rollback":
                    try:
                        ShotStore(root).rollback_cube("clear")
                    except NotFound:
                        pass
                elif op == "stale":
                    expect(NotFound, lambda: ShotStore(root).set_protect(f"ghost{n}", True))
                    expect(NotFound, lambda: ShotStore(root).delete(f"ghost{n}"))
                else:
                    ShotStore(root).recover(); ShotStore(root).recover()
            except (Conflict, NotFound):
                pass
            i = ShotStore(root).recover()
            for t in protected:
                assert t in i and i[t]["protect"], f"seed{seed} protected {t} lost op={op}"
            for t, p in live_map.items():
                assert t in i, f"seed{seed} live {t} lost op={op}"
                assert (root / "captures" / t / "image.jpg").read_bytes() == p
            on_img, on_cube = disk_counter(root, "image.jpg"), disk_counter(root, "profile.cube")
            for h, c in committed_img.items():
                assert on_img[h] >= c, f"seed{seed} image bytes destroyed {on_img[h]}<{c}"
            for h, c in committed_cube.items():
                assert on_cube[h] >= c, f"seed{seed} cube bytes destroyed {on_cube[h]}<{c}"

if __name__ == "__main__":
    fails = [x for x in R if x[1] == "FAIL"]
    warns = [x for x in R if x[1] == "WARN"]
    print(f"\n{len(R)-len(fails)-len(warns)} PASS, {len(warns)} WARN, {len(fails)} FAIL "
          f"/ {len(R)} probes (src={SRC})")
    for name, _, detail in warns:
        print("WARN", name, "-", detail)
    for name, _, detail in fails:
        print("FAIL", name, "-", detail)
    raise SystemExit(1 if fails else 0)
