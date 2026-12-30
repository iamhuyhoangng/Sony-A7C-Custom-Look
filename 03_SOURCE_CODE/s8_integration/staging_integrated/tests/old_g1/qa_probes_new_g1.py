#!/usr/bin/env python3
"""QA NEW adversarial probes for G1 v2 final (beyond prior 74). QA-written.
Imports shot_store from clean-copy rerun dir. Synthetic bytes only, temp dirs.
Assert invariants: no committed byte destroyed, good items accessible,
index/recover never raise/stop, no false success (success => readable back).
Exit 1 if any FAIL. WARN = preserved bytes but design/API wart.
"""
import hashlib, json, os, shutil, sys, tempfile
from pathlib import Path

SRC = Path(os.environ.get("SHOT_STORE_DIR",
    Path(__file__).parent / "rerun" / "g1v2_final"))
sys.path.insert(0, str(SRC))
from shot_store import ShotStore, Conflict, NotFound, PowerCut  # noqa

JPEG = b"\xff\xd8QA-SYNTHETIC\xff\xd9"
CUBE = b"TITLE \"qa\"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n"
META = {"look_id": "clear_v5"}
RESULTS = []

class Warn(Exception): pass

def probe(name):
    def deco(fn):
        r = Path(tempfile.mkdtemp(prefix="qa_g1_"))
        try:
            detail = fn(r) or ""
            RESULTS.append(("PASS", name, detail)); print("PASS", name, detail)
        except Warn as e:
            RESULTS.append(("WARN", name, str(e))); print("WARN", name, "-", e)
        except Exception as e:
            RESULTS.append(("FAIL", name, f"{type(e).__name__}: {e}"))
            print("FAIL", name, "-", type(e).__name__, e)
        return fn
    return deco

def sha(b): return hashlib.sha256(b).hexdigest()
def expect(exc, fn, what):
    try:
        fn()
    except exc:
        return
    except Exception as e:
        raise AssertionError(f"{what}: wrong exc {type(e).__name__}: {e}")
    raise AssertionError(f"{what}: no exception (false success?)")

def manifest_bytes(sid, jpeg=JPEG, **over):
    m = {"shot_id": sid, "display_name": "IMG_0001.JPG", "sha256": sha(jpeg),
         "look": "clear_v5", "protect": False, "meta": dict(META)}
    m.update(over)
    return json.dumps(m, sort_keys=True).encode()

def plant_shot(r, folder, raw_manifest, jpeg=JPEG):
    d = r / "captures" / folder; d.mkdir(parents=True)
    (d / "image.jpg").write_bytes(jpeg)
    if raw_manifest is not None:
        (d / "manifest.json").write_bytes(raw_manifest)
    return d

def good(r, sid="good"):
    ShotStore(r).capture(sid, "IMG_0009.JPG", JPEG + sid.encode(), META)

def assert_good(r, sid="good"):
    idx = ShotStore(r).index()
    assert sid in idx, f"good {sid} not accessible: {sorted(idx)}"
    assert (r / "captures" / sid / "image.jpg").read_bytes() == JPEG + sid.encode()

def bytes_somewhere(r, data):
    for p in r.rglob("*"):
        if p.is_file() and not p.is_symlink():
            try:
                if p.read_bytes() == data: return str(p.relative_to(r))
            except Exception: pass
    return None

# ---------- R01/R02: builder-accepted input must be readable back ----------
@probe("R01_huge_meta_capture_readable_back")
def _(r):
    big = {"look_id": "x", "blob": "A" * (5 * 1024 * 1024)}
    try:
        ShotStore(r).capture("big1", "IMG_1.JPG", JPEG, big)
    except Conflict:
        # explicit rejection before write is acceptable; id must not burn
        ShotStore(r).capture("big1", "IMG_1.JPG", JPEG, META)
        assert "big1" in ShotStore(r).index(); return "rejected explicitly, retry ok"
    idx = ShotStore(r).index()
    if "big1" not in idx:
        msize = (r / 'captures/big1/manifest.json').stat().st_size
        loc = bytes_somewhere(r, JPEG)
        ShotStore(r).recover()
        q = (r / 'quarantine/big1/image.jpg').exists()
        raise AssertionError(
            f"capture reported success but index excludes it (manifest {msize}B "
            f"> 2MiB S0 read cap); recover quarantines committed shot "
            f"(quarantine/big1 exists={q}); jpeg was at {loc}")
    return "accessible"

@probe("R02_huge_meta_cube_import_readable_back")
def _(r):
    big = {"blob": "B" * (5 * 1024 * 1024)}
    try:
        ShotStore(r).import_cube("clear", "v1", CUBE, big)
    except Conflict:
        ShotStore(r).import_cube("clear", "v1", CUBE, {})
        assert ShotStore(r).current_cube("clear")["version"] == "v1"
        return "rejected explicitly, retry ok"
    try:
        cur = ShotStore(r).current_cube("clear")
    except Exception as e:
        raise AssertionError(f"import reported success but current_cube "
                             f"{type(e).__name__}: {e} (manifest >2MiB S0 read cap)")
    assert cur["version"] == "v1"; return "accessible"

@probe("R03_deep_meta_input_explicit_conflict")
def _(r):
    deep = cur = {}
    for _ in range(30000):
        cur["a"] = {}; cur = cur["a"]
    expect(Conflict, lambda: ShotStore(r).capture("d1", "I.JPG", JPEG, deep),
           "deep capture meta")
    assert not (r / "staging/d1").exists()
    ShotStore(r).capture("d1", "I.JPG", JPEG, META)
    expect(Conflict, lambda: ShotStore(r).import_cube("c", "v1", CUBE, deep),
           "deep cube meta")
    ShotStore(r).import_cube("c", "v1", CUBE, {})
    return "explicit Conflict, ids not burned"

@probe("R04_deep_planted_manifest_quarantine_only_itself")
def _(r):
    good(r)
    deep = '{"a":' * 30000 + '1' + '}' * 30000
    raw = ('{"display_name":"I.JPG","look":null,"meta":' + deep +
           ',"protect":false,"sha256":"' + sha(JPEG) + '","shot_id":"bad"}').encode()
    plant_shot(r, "bad", raw)
    idx = ShotStore(r).recover(); assert "good" in idx and "bad" not in idx
    ShotStore(r).recover(); assert_good(r)
    assert bytes_somewhere(r, JPEG); return "deep JSON quarantined, good ok x2 recover"

@probe("R05_duplicate_keys_manifest_and_pointer")
def _(r):
    good(r)
    raw = (b'{"shot_id":"bad","shot_id":"bad","display_name":"I.JPG","look":null,'
           b'"meta":{},"protect":false,"sha256":"' + sha(JPEG).encode() + b'"}')
    plant_shot(r, "bad", raw)
    idx = ShotStore(r).recover(); assert "good" in idx and "bad" not in idx
    ShotStore(r).import_cube("clear", "v1", CUBE, {})
    (r / "cubes/clear/current.json").write_bytes(b'{"current":"v1","current":"v1","previous":null}')
    expect(NotFound, lambda: ShotStore(r).current_cube("clear"), "dup-key pointer")
    assert ShotStore(r).adopt_cube_version("clear", "v1")["version"] == "v1"
    assert_good(r); return "dup keys rejected; adopt recovers cube"

@probe("R06_nan_infinity_variants")
def _(r):
    good(r)
    for i, tok in enumerate([b"NaN", b"Infinity", b"-Infinity"]):
        raw = (b'{"shot_id":"bad%d","display_name":"I.JPG","look":null,"meta":{"x":' % i
               + tok + b'},"protect":false,"sha256":"' + sha(JPEG).encode() + b'"}')
        plant_shot(r, f"bad{i}", raw)
    idx = ShotStore(r).recover()
    assert "good" in idx and not any(k.startswith("bad") for k in idx), sorted(idx)
    expect(Conflict, lambda: ShotStore(r).capture(
        "n1", "I.JPG", JPEG, {"look_id": "x", "v": float("nan")}), "NaN meta input")
    ShotStore(r).capture("n1", "I.JPG", JPEG, META)  # id not burned
    assert_good(r); return "NaN/Inf planted quarantined; NaN input Conflict+retry"

@probe("R07_manifest_identity_mismatch_variants")
def _(r):
    good(r)
    cases = [("other", "good"), ("CaseX", "casex"), ("CON", "CON"),
             ("t1x", "t1x."), ("uni", "caf\u00e9"), ("sp", "a b")]
    for folder, claimed in cases:
        plant_shot(r, folder, manifest_bytes(claimed))
    idx = ShotStore(r).recover()
    assert sorted(idx) == ["good"], sorted(idx)
    ShotStore(r).recover(); assert_good(r)
    return f"{len(cases)} identity mismatches quarantined only themselves"

@probe("R08_schema_variants_quarantine")
def _(r):
    good(r)
    variants = []
    m = json.loads(manifest_bytes("v0")); m["extra"] = 1; variants.append(m)
    m = json.loads(manifest_bytes("v1")); del m["look"]; variants.append(m)
    m = json.loads(manifest_bytes("v2")); m["protect"] = 1; variants.append(m)
    m = json.loads(manifest_bytes("v3")); m["sha256"] = m["sha256"].upper(); variants.append(m)
    m = json.loads(manifest_bytes("v4")); m["look"] = 7; variants.append(m)
    m = json.loads(manifest_bytes("v5")); m["meta"] = []; variants.append(m)
    for i, m in enumerate(variants):
        plant_shot(r, f"v{i}", json.dumps(m).encode())
    idx = ShotStore(r).recover(); assert sorted(idx) == ["good"], sorted(idx)
    return "extra/missing/protect-int/sha-upper/look-int/meta-list all quarantined"

@probe("R09_pointer_traversal_variants_no_outside_read")
def _(r):
    ShotStore(r).import_cube("victim", "v1", CUBE + b"VICTIM", {})
    ShotStore(r).import_cube("clear", "v1", CUBE, {})
    for cur in ["../victim/versions/v1", "a/b", "a\\b", "/abs", "..", ".",
                "v1/../v1", "v1\u0000", ""]:
        (r / "cubes/clear/current.json").write_bytes(
            json.dumps({"current": cur, "previous": None}).encode())
        expect(NotFound, lambda: ShotStore(r).current_cube("clear"),
               f"pointer current={cur!r}")
    # previous traversal poisons pointer even though current is good:
    (r / "cubes/clear/current.json").write_bytes(
        json.dumps({"current": "v1", "previous": "../../victim"}).encode())
    expect(NotFound, lambda: ShotStore(r).current_cube("clear"), "previous traversal")
    # explicit adopt path restores access; victim untouched
    assert ShotStore(r).adopt_cube_version("clear", "v1")["version"] == "v1"
    assert ShotStore(r).current_cube("victim")["cube_id"] == "victim"
    return "9 current + 1 previous traversal rejected, adopt restores"

@probe("R10_symlink_manifest_image_shotdir")
def _(r):
    good(r)
    outside = r / "outside"; outside.mkdir()
    (outside / "image.jpg").write_bytes(JPEG + b"OUT")
    (outside / "manifest.json").write_bytes(manifest_bytes("linkdir", JPEG + b"OUT"))
    os.symlink(outside, r / "captures/linkdir")
    d = plant_shot(r, "linkman", None)
    os.symlink(r / "captures/good/manifest.json", d / "manifest.json")
    d2 = r / "captures/linkimg"; d2.mkdir()
    os.symlink(r / "captures/good/image.jpg", d2 / "image.jpg")
    (d2 / "manifest.json").write_bytes(
        manifest_bytes("linkimg", JPEG + b"good"))
    idx = ShotStore(r).recover()
    assert sorted(idx) == ["good"], sorted(idx)
    assert (outside / "image.jpg").read_bytes() == JPEG + b"OUT"
    assert_good(r); return "symlink dir/manifest/image excluded+quarantined, targets intact"

@probe("R11_symlink_pointer_profile_versiondir")
def _(r):
    ShotStore(r).import_cube("clear", "v1", CUBE, {})
    ptr = r / "cubes/clear/current.json"; saved = ptr.read_bytes()
    outside = r / "outside.json"; outside.write_bytes(saved)
    ptr.rename(r / "ptr_saved.json"); os.symlink(outside, ptr)
    expect(NotFound, lambda: ShotStore(r).current_cube("clear"), "symlink pointer")
    assert ShotStore(r).adopt_cube_version("clear", "v1")["version"] == "v1"
    assert outside.read_bytes() == saved  # target not overwritten
    # profile symlink
    prof = r / "cubes/clear/versions/v1/profile.cube"
    prof.rename(r / "prof_saved.cube"); os.symlink(r / "prof_saved.cube", prof)
    expect(Conflict, lambda: ShotStore(r).current_cube("clear"), "symlink profile")
    return "pointer/profile symlinks rejected, targets intact, adopt works"

@probe("R12_versions_dir_symlink_escape")
def _(r):
    outside = r / "outside_versions"; outside.mkdir()
    cdir = r / "cubes/clear"; cdir.mkdir(parents=True)
    os.symlink(outside, cdir / "versions")
    try:
        ShotStore(r).import_cube("clear", "v1", CUBE, {})
    except (Conflict, NotFound):
        assert not list(outside.iterdir()); return "explicitly rejected, nothing escaped"
    escaped = (outside / "v1/profile.cube").exists()
    cur_ok = True
    try: ShotStore(r).current_cube("clear")
    except Exception: cur_ok = False
    if escaped:
        raise Warn(f"import succeeded via symlinked versions/ -> bytes OUTSIDE "
                   f"store root (current_cube ok={cur_ok}); needs planted symlink "
                   f"(FS-write attacker), bytes not destroyed")
    return "bytes stayed in root"

@probe("R13_tmp_symlink_plants_protect_and_cube")
def _(r):
    good(r)
    d = r / "captures/good"
    for name in ["manifest.json.tmp", ".manifest.json.tmp",
                 f".manifest.json.{os.getpid()}.deadbeefdeadbeef.tmp"]:
        os.symlink(d / "image.jpg", d / name)
    assert ShotStore(r).set_protect("good", True)["protect"] is True
    assert (d / "image.jpg").read_bytes() == JPEG + b"good"
    ShotStore(r).import_cube("clear", "v1", CUBE, {})
    os.symlink(r / "cubes/clear/versions/v1/profile.cube",
               r / "cubes/clear/current.json.tmp")
    ShotStore(r).import_cube("clear", "v2", CUBE + b"2", {})
    assert (r / "cubes/clear/versions/v1/profile.cube").read_bytes() == CUBE
    assert ShotStore(r).current_cube("clear")["version"] == "v2"
    return "planted tmp symlinks never opened; image/profile intact"

@probe("R14_cube_import_corrupt_pointer_variants_then_retry")
def _(r):
    variants = [b'["v1"]', b'{"current":"../x","previous":null}',
                b'{"current":"v1","current":"v1","previous":null}',
                b'\xff\xfe binary', b'', b'{"current":"v1"}']
    for i, raw in enumerate(variants):
        cid = f"cube{i}"
        cdir = r / "cubes" / cid; cdir.mkdir(parents=True)
        (cdir / "current.json").write_bytes(raw)
        ShotStore(r).import_cube(cid, "v1", CUBE, {})
        assert ShotStore(r).current_cube(cid)["version"] == "v1", cid
        # retry same version: explicit Conflict, current unchanged
        expect(Conflict, lambda cid=cid: ShotStore(r).import_cube(cid, "v1", CUBE, {}),
               "retry existing version")
        assert ShotStore(r).current_cube(cid)["version"] == "v1"
    return f"{len(variants)} corrupt-pointer variants: import ok, retry Conflict"

@probe("R15_recover_idempotent_mixed_tree")
def _(r):
    good(r); good(r, "good2")
    plant_shot(r, "bad", b"[]")
    (r / "staging/stuck").mkdir(parents=True)
    (r / "staging/stuck/image.jpg").write_bytes(JPEG + b"S")
    (r / "staging/plainfile").write_bytes(JPEG + b"F")
    os.symlink("/nonexistent-target", r / "captures/dangling")
    os.mkfifo(r / "captures/fifo1")
    def snap():
        out = {}
        for p in sorted(r.rglob("*")):
            rel = str(p.relative_to(r))
            if p.is_symlink(): out[rel] = ("link", os.readlink(p))
            elif p.is_file(): out[rel] = ("file", sha(p.read_bytes()))
            elif p.is_dir(): out[rel] = ("dir",)
            else: out[rel] = ("other",)
        return out
    idx1 = ShotStore(r).recover(); s1 = snap()
    idx2 = ShotStore(r).recover(); s2 = snap()
    idx3 = ShotStore(r).recover(); s3 = snap()
    assert sorted(idx1) == ["good", "good2"] == sorted(idx2) == sorted(idx3)
    assert s1 == s2 == s3, "recover not idempotent"
    assert bytes_somewhere(r, JPEG + b"S") and bytes_somewhere(r, JPEG + b"F")
    return "recover x3 idempotent (tree identical), FIFO/dangling/file quarantined"

@probe("R16_mixed_10good_10bad_access")
def _(r):
    for i in range(10): good(r, f"g{i}")
    for i in range(10):
        plant_shot(r, f"b{i}", [b"[]", b"null", b"{", b"", b'"x"',
                                manifest_bytes("zzz"), manifest_bytes(f"b{i}", JPEG + b"X"),
                                b'{"a":1}', b"123", b"true"][i])
    idx = ShotStore(r).recover()
    assert sorted(idx) == [f"g{i}" for i in range(10)], sorted(idx)
    for i in range(10):
        assert (r / f"captures/g{i}/image.jpg").read_bytes() == JPEG + f"g{i}".encode()
    return "10/10 good accessible, 10/10 bad quarantined"

@probe("R17_identical_bytes_name_reuse_all_states")
def _(r):
    st = ShotStore(r)
    st.capture("live", "IMG_1.JPG", JPEG, META)
    expect(Conflict, lambda: st.capture("live", "IMG_1.JPG", JPEG, META), "live identical")
    expect(Conflict, lambda: st.capture("live", "IMG_1.JPG", JPEG + b"D", META), "live diff")
    st.capture("gone", "IMG_1.JPG", JPEG, META); assert st.delete("gone") is True
    expect(Conflict, lambda: st.capture("gone", "IMG_1.JPG", JPEG, META), "trash identical")
    # different id, identical bytes + display name: allowed, both accessible
    st.capture("twin", "IMG_1.JPG", JPEG, META)
    idx = st.index(); assert "live" in idx and "twin" in idx
    assert (r / "trash/gone/image.jpg").read_bytes() == JPEG
    # cube identical bytes: same version Conflict, new version ok
    st.import_cube("clear", "v1", CUBE, {})
    expect(Conflict, lambda: st.import_cube("clear", "v1", CUBE, {}), "cube identical retry")
    st.import_cube("clear", "v2", CUBE, {})
    assert st.rollback_cube("clear")["version"] == "v1"
    assert st.adopt_cube_version("clear", "v1")["version"] == "v1"  # idempotent
    return "NR2/3/5-style reuse Conflict everywhere; twin id + cube v2 identical ok"

@probe("R18_protect_delete_orderings")
def _(r):
    st = ShotStore(r); st.capture("s1", "I.JPG", JPEG, META)
    st.set_protect("s1", True)
    assert st.delete("s1") is False and "s1" in st.index()
    st.set_protect("s1", False); assert st.delete("s1") is True
    expect(NotFound, lambda: st.delete("s1"), "double delete")
    expect(NotFound, lambda: st.set_protect("s1", True), "protect after delete")
    assert (r / "trash/s1/image.jpg").read_bytes() == JPEG
    return "protect blocks, unprotect+delete, double-delete/protect-trash NotFound"

@probe("R19_cut_protect_tmp_and_delete_renamed")
def _(r):
    good(r)
    def cut(step):
        def hook(s):
            if s == step: raise PowerCut(step)
        return hook
    expect(PowerCut, lambda: ShotStore(r, hook=cut("protect_tmp_written"))
           .set_protect("good", True), "cut protect tmp")
    idx = ShotStore(r).index()
    assert idx["good"]["protect"] is False  # old manifest intact
    assert ShotStore(r).set_protect("good", True)["protect"] is True  # retry works
    ShotStore(r).set_protect("good", False)
    expect(PowerCut, lambda: ShotStore(r, hook=cut("delete_renamed")).delete("good"),
           "cut delete renamed")
    assert "good" not in ShotStore(r).index()
    assert (r / "trash/good/image.jpg").read_bytes() == JPEG + b"good"
    expect(NotFound, lambda: ShotStore(r).delete("good"), "retry delete after cut")
    expect(Conflict, lambda: ShotStore(r).capture("good", "I.JPG", JPEG, META),
           "reuse after cut-delete")
    return "cuts leave old-or-trash state, explicit retry outcomes, bytes intact"

@probe("R20_dest_appears_during_capture_variants")
def _(r):
    good(r)
    for i, mode in enumerate(["dir", "symlink", "case"]):
        sid = f"race{i}"
        def hook(s, sid=sid, mode=mode):
            if s == "staging_fsynced":
                if mode == "dir": (r / "captures" / sid).mkdir()
                elif mode == "symlink": os.symlink(r / "captures/good", r / "captures" / sid)
                else: (r / "captures" / sid.upper()).mkdir()
        expect(Conflict, lambda sid=sid, hook=hook: ShotStore(r, hook=hook)
               .capture(sid, "I.JPG", JPEG + sid.encode(), META), f"dest {mode}")
        ShotStore(r).recover()
        assert bytes_somewhere(r, JPEG + sid.encode()), mode
        expect(Conflict, lambda sid=sid: ShotStore(r).capture(sid, "I.JPG", JPEG, META),
               "retry burned id")
    assert_good(r); return "dir/symlink/case dest-appears Conflict, staged bytes quarantined"

@probe("R21_cube_vdir_appears_during_import")
def _(r):
    ShotStore(r).import_cube("clear", "v1", CUBE, {})
    def hook(s):
        if s == "cube_manifest_fsynced":
            (r / "cubes/clear/versions/v2").mkdir(parents=True)
    expect(Conflict, lambda: ShotStore(r, hook=hook)
           .import_cube("clear", "v2", CUBE + b"2", {}), "vdir appears")
    assert ShotStore(r).current_cube("clear")["version"] == "v1"  # pointer untouched
    ShotStore(r).recover()
    assert bytes_somewhere(r, CUBE + b"2")
    expect(Conflict, lambda: ShotStore(r).import_cube("clear", "v2", CUBE + b"2", {}),
           "retry v2")
    return "pointer stays v1, staged cube bytes quarantined, retry explicit Conflict"

@probe("R22_quarantine_collision_sentinels")
def _(r):
    good(r)
    (r / "quarantine/bad").write_bytes(b"SENTINEL")
    os.symlink("/nonexistent", r / "quarantine/bad__2")
    plant_shot(r, "bad", b"[]")
    ShotStore(r).recover()
    assert (r / "quarantine/bad").read_bytes() == b"SENTINEL"
    assert (r / "quarantine/bad__2").is_symlink()
    assert (r / "quarantine/bad__3/image.jpg").read_bytes() == JPEG
    assert_good(r); return "sentinel + dangling symlink preserved, bad -> bad__3"

@probe("R23_quarantine_is_file_recover_never_raises")
def _(r):
    good(r); plant_shot(r, "bad", b"[]")
    st = ShotStore(r)  # instance created before corruption
    (r / "quarantine").rename(r / "quarantine_dir_saved")
    (r / "quarantine").write_bytes(b"not a dir")
    idx = st.recover()  # must not raise
    assert "good" in idx and "bad" not in idx
    assert st.last_recovery_errors, "errors should be recorded"
    assert (r / "captures/bad/image.jpg").read_bytes() == JPEG  # not destroyed
    nerr = len(st.last_recovery_errors)
    (r / "quarantine").rename(r / "quarantine_file_saved")
    (r / "quarantine_dir_saved").rename(r / "quarantine")
    idx = ShotStore(r).recover(); assert "good" in idx
    assert (r / "quarantine/bad/image.jpg").read_bytes() == JPEG
    return f"recover recorded {nerr} error(s), good accessible, bad preserved then quarantined"

@probe("R24_captures_missing_or_file_index_recover")
def _(r):
    good(r)
    (r / "captures").rename(r / "captures_saved")
    st = ShotStore.__new__(ShotStore)  # avoid __init__ recreating dirs
    st.root = r; st.hook = lambda s: None
    st.last_recovery_errors = []; st.last_index_errors = []
    assert st.index() == {} and st.last_index_errors
    assert st.recover() == {}
    (r / "captures").write_bytes(b"file not dir")
    assert st.index() == {}; assert st.recover() == {}
    assert (r / "captures_saved/good/image.jpg").read_bytes() == JPEG + b"good"
    return "index/recover return {} + recorded errors, never raise"

@probe("R25_huge_planted_manifest_cap")
def _(r):
    good(r)
    raw = manifest_bytes("bad") + b" " * (5 * 1024 * 1024)
    plant_shot(r, "bad", raw)
    idx = ShotStore(r).recover()
    assert "good" in idx and "bad" not in idx
    return "5MiB whitespace-padded valid JSON quarantined by cap, good ok"

@probe("R26_fifo_manifest_and_image_no_hang")
def _(r):
    good(r)
    d = plant_shot(r, "fifoman", None); os.mkfifo(d / "manifest.json")
    d2 = r / "captures/fifoimg"; d2.mkdir(); os.mkfifo(d2 / "image.jpg")
    (d2 / "manifest.json").write_bytes(manifest_bytes("fifoimg"))
    idx = ShotStore(r).recover()
    assert sorted(idx) == ["good"], sorted(idx)
    return "FIFO manifest/image excluded+quarantined without blocking read"

@probe("R27_meta_type_coercion_readback")
def _(r):
    # S0 contract: non-str keys / tuples rejected pre-serialise, id reusable.
    expect(Conflict, lambda: ShotStore(r).capture("m1", "I.JPG", JPEG, {1: "intkey"}),
           "int key")
    expect(Conflict, lambda: ShotStore(r).capture(
        "m2", "I.JPG", JPEG, {"look_id": "x", "t": (1, 2)}), "tuple")
    ShotStore(r).capture("m1", "I.JPG", JPEG, {"1": "intkey"})
    ShotStore(r).capture("m2", "I.JPG", JPEG, {"look_id": "x", "t": [1, 2]})
    idx = ShotStore(r).index()
    assert idx["m1"]["meta"] == {"1": "intkey"} and idx["m2"]["meta"]["t"] == [1, 2]
    return "coercion rejected explicitly; JSON meta round-trips exactly"

@probe("R28_boundary_display_look_reserved")
def _(r):
    st = ShotStore(r)
    st.capture("b1", "x" * 255, JPEG, {"look_id": "y" * 128})
    expect(Conflict, lambda: st.capture("b2", "x" * 256, JPEG, META), "display 256")
    expect(Conflict, lambda: st.capture("b3", "I.JPG", JPEG, {"look_id": "y" * 129}),
           "look 129")
    st.capture("b2", "I.JPG", JPEG, META)  # not burned
    for bad in ["CON", "con.txt", "COM1", "lpt9", "v1.", ".v1", "a/b", "a\\b", ""]:
        expect(Conflict, lambda bad=bad: st.capture(bad, "I.JPG", JPEG, META),
               f"id {bad!r}")
        expect(Conflict, lambda bad=bad: st.import_cube("c", bad, CUBE, {}),
               f"version {bad!r}")
    st.capture("console", "I.JPG", JPEG, META)
    assert {"b1", "b2", "console"} <= set(st.index())
    return "255/128 ok, 256/129 Conflict+retry, reserved/traversal ids rejected"

@probe("R29_pointer_previous_variants")
def _(r):
    st = ShotStore(r)
    st.import_cube("clear", "v1", CUBE, {}); st.import_cube("clear", "v2", CUBE + b"2", {})
    ptr = r / "cubes/clear/current.json"
    ptr.write_bytes(json.dumps({"current": "v2", "previous": "v2"}).encode())
    assert st.rollback_cube("clear")["version"] == "v2"
    ptr.write_bytes(json.dumps({"current": "v2", "previous": "missing"}).encode())
    assert st.current_cube("clear")["version"] == "v2"
    expect(Conflict, lambda: st.rollback_cube("clear"), "rollback to missing")
    assert st.current_cube("clear")["version"] == "v2"  # pointer unchanged
    # previous manifest corrupt
    (r / "cubes/clear/versions/v1/manifest.json").write_bytes(b"[]")
    ptr.write_bytes(json.dumps({"current": "v2", "previous": "v1"}).encode())
    expect(Conflict, lambda: st.rollback_cube("clear"), "rollback to corrupt")
    assert st.current_cube("clear")["version"] == "v2"
    return "prev==current ok; missing/corrupt prev Conflict, pointer stays v2"

@probe("R30_adopt_invalid_variants_pointer_unchanged")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    before = (r / "cubes/clear/current.json").read_bytes()
    expect(NotFound, lambda: st.adopt_cube_version("clear", "nope"), "adopt missing")
    expect(Conflict, lambda: st.adopt_cube_version("clear", "../v1"), "adopt traversal")
    expect(Conflict, lambda: st.adopt_cube_version("../clear", "v1"), "adopt cube traversal")
    assert (r / "cubes/clear/current.json").read_bytes() == before
    assert st.current_cube("clear")["version"] == "v1"
    return "adopt missing/traversal explicit, pointer byte-identical"

def _retry_note(r):
    try:
        ShotStore(r).import_cube("clear", "v1", CUBE, {}); return "succeeded"
    except Exception as e:
        return f"{type(e).__name__}: {e}"

@probe("R31_versions_is_file_import")
def _(r):
    cdir = r / "cubes/clear"; cdir.mkdir(parents=True)
    (cdir / "versions").write_bytes(b"file not dir")
    try:
        ShotStore(r).import_cube("clear", "v1", CUBE, {})
    except Conflict:
        return "explicit Conflict"
    except Exception as e:
        ShotStore(r).recover()
        loc = bytes_somewhere(r, CUBE)
        raise AssertionError(f"non-explicit {type(e).__name__}: {e}; staged cube "
                             f"bytes at {loc}; retry after recover: " +
                             _retry_note(r))
    raise AssertionError("false success with versions as file")

@probe("R32_non_utf8_entry_name")
def _(r):
    good(r)
    raw_name = os.fsencode(r / "captures") + b"/bad\xffname"
    os.mkdir(raw_name)
    with open(raw_name + b"/image.jpg", "wb") as f: f.write(JPEG)
    with open(raw_name + b"/manifest.json", "wb") as f: f.write(b"[]")
    idx = ShotStore(r).recover()
    assert "good" in idx and len(idx) == 1, sorted(idx)
    ShotStore(r).recover(); assert_good(r)
    return "non-UTF8 entry quarantined, recover/index never raise"

@probe("R33_set_protect_value_coercion")
def _(r):
    good(r)
    # S0 contract: strict bool, no coercion.
    expect(Conflict, lambda: ShotStore(r).set_protect("good", "false"),
           "protect str")
    assert ShotStore(r).index()["good"]["protect"] is False
    return "set_protect non-bool rejected, protect unchanged"

@probe("R34_cube_identity_mismatch_variants")
def _(r):
    st = ShotStore(r); st.import_cube("clear", "v1", CUBE, {})
    mpath = r / "cubes/clear/versions/v1/manifest.json"
    orig = mpath.read_bytes()
    for over in [{"version": "V1"}, {"cube_id": "other"}, {"version": "v2"}]:
        m = json.loads(orig); m.update(over); mpath.write_bytes(json.dumps(m).encode())
        expect(Conflict, lambda: st.current_cube("clear"), f"identity {over}")
        expect(NotFound, lambda: st.adopt_cube_version("clear", "v1"),
               f"adopt identity {over}")
    mpath.write_bytes(orig)
    assert st.current_cube("clear")["version"] == "v1"
    return "cube_id/version case+value mismatches Conflict/NotFound, restore ok"

@probe("R35_recover_leaves_trash_and_cube_pointer")
def _(r):
    st = ShotStore(r)
    st.capture("gone", "I.JPG", JPEG, META); st.delete("gone")
    st.import_cube("clear", "v1", CUBE, {})
    (r / "cubes/clear/current.json").write_bytes(b"[]")
    idx = st.recover()
    assert idx == {} and (r / "trash/gone/image.jpg").read_bytes() == JPEG
    expect(NotFound, lambda: st.current_cube("clear"), "bad pointer after recover")
    assert st.adopt_cube_version("clear", "v1")["version"] == "v1"
    return "trash untouched by recover; bad pointer explicit + adopt path"

@probe("R36_manifest_look_vs_meta_mismatch")
def _(r):
    good(r)
    raw = manifest_bytes("bad", look="fl_v5", meta={"look_id": "clear_v5"})
    plant_shot(r, "bad", raw)
    idx = ShotStore(r).index()
    if "bad" in idx and idx["bad"]["look"] != idx["bad"]["meta"]["look_id"]:
        raise Warn("planted manifest look != meta.look_id accepted as-is "
                   "(schema-valid; unauthenticated-manifest class Q27)")
    return "look/meta inconsistency rejected"

if __name__ == "__main__":
    p = sum(1 for s, *_ in RESULTS if s == "PASS")
    w = sum(1 for s, *_ in RESULTS if s == "WARN")
    f = sum(1 for s, *_ in RESULTS if s == "FAIL")
    print(f"\nQA NEW G1: {p} PASS, {w} WARN, {f} FAIL / {len(RESULTS)} probes (src={SRC})")
    sys.exit(1 if f else 0)
