#!/usr/bin/env python3
"""Targeted new probes for R01/R02/R03/R31 candidate. Usage: argv[1]=store dir.
Invariant: success => readable back & manifest <= cap; rejection => structured
Conflict, nothing staged, id/version reusable. Exit 1 on any FAIL."""
import ast, hashlib, json, os, random, sys, tempfile
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from shot_store import ShotStore, Conflict, _MAX_JSON, _MAX_META_DEPTH
JPEG = b"\xff\xd8SYNTH\xff\xd9"; CUBE = b'TITLE "x"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
META = {"look_id": "clear_v5"}; R = []
def case(name):
    def deco(fn):
        r = Path(tempfile.mkdtemp(prefix="g1cand_"))
        try: d = fn(r) or ""; R.append((name, "PASS")); print("PASS", name, d)
        except Exception as e:
            R.append((name, "FAIL")); print("FAIL", name, type(e).__name__, e)
        return fn
    return deco
def expect_conflict(fn, code):
    try: fn()
    except Conflict as e:
        assert e.code == code, f"code {e.code} != {code}"
        json.dumps(e.to_dict()); return e
    raise AssertionError("false success, expected Conflict " + code)
def blob_for_capture(total):
    m = {"shot_id": "b1", "display_name": "I.JPG",
         "sha256": hashlib.sha256(JPEG).hexdigest(), "look": "x",
         "protect": False, "protect_epoch": 0,
         "meta": {"look_id": "x", "blob": ""}}
    overhead = len(json.dumps(m, sort_keys=True).encode())
    return "A" * (total - overhead)
def blob_for_cube(total):
    m = {"cube_id": "clear", "version": "v1",
         "sha256": hashlib.sha256(CUBE).hexdigest(), "meta": {"blob": ""}}
    overhead = len(json.dumps(m, sort_keys=True).encode())
    return "B" * (total - overhead)
def nested_dicts(n):  # meta={"a": {... n dicts ... {"leaf":1}}}
    cur = {"leaf": 1}
    for _ in range(n): cur = {"a": cur}
    return cur

@case("N01_capture_exact_cap_ok_plus1_rejected_retry")
def _(r):
    st = ShotStore(r)
    st.capture("b1", "I.JPG", JPEG, {"look_id": "x", "blob": blob_for_capture(_MAX_JSON)})
    assert (r / "captures/b1/manifest.json").stat().st_size == _MAX_JSON
    assert "b1" in ShotStore(r).index()
    ShotStore(r).set_protect("b1", True); ShotStore(r).set_protect("b1", False)
    assert "b1" in ShotStore(r).recover() and "b1" in ShotStore(r).recover()
    # b2 id same length as b1 -> blob+1 makes manifest exactly cap+1
    expect_conflict(lambda: ShotStore(r).capture(
        "b2", "I.JPG", JPEG, {"look_id": "x", "blob": "A" * (len(blob_for_capture(_MAX_JSON)) + 1)}),
        "META_TOO_LARGE")
    assert not (r / "staging/b2").exists()
    ShotStore(r).capture("b2", "I.JPG", JPEG, META)
    assert {"b1", "b2"} <= set(ShotStore(r).index()); return "exact=cap readable, cap+1 rejected, retry ok"

@case("N02_cube_exact_cap_ok_plus1_rejected_retry")
def _(r):
    ShotStore(r).import_cube("clear", "v1", CUBE, {"blob": blob_for_cube(_MAX_JSON)})
    assert (r / "cubes/clear/versions/v1/manifest.json").stat().st_size == _MAX_JSON
    assert ShotStore(r).current_cube("clear")["version"] == "v1"
    expect_conflict(lambda: ShotStore(r).import_cube(
        "clear", "v2", CUBE, {"blob": "B" * (len(blob_for_cube(_MAX_JSON)) + 1)}),
        "META_TOO_LARGE")
    assert not (r / "staging_cubes/clear__v2").exists()
    ShotStore(r).import_cube("clear", "v2", CUBE, {})
    assert ShotStore(r).current_cube("clear")["version"] == "v2"
    assert ShotStore(r).rollback_cube("clear")["version"] == "v1"
    return "exact=cap readable, cap+1 rejected, retry+rollback ok"

@case("N03_depth_boundary_64_ok_65_rejected")
def _(r):
    ok_meta = nested_dicts(_MAX_META_DEPTH - 2)   # deepest dict at depth 64
    bad_meta = nested_dicts(_MAX_META_DEPTH - 1)  # deepest dict at depth 65
    ShotStore(r).capture("d1", "I.JPG", JPEG, ok_meta)
    assert "d1" in ShotStore(r).index()
    expect_conflict(lambda: ShotStore(r).capture("d2", "I.JPG", JPEG, bad_meta), "META_TOO_DEEP")
    ShotStore(r).capture("d2", "I.JPG", JPEG, META)
    ShotStore(r).import_cube("c", "v1", CUBE, ok_meta)
    assert ShotStore(r).current_cube("c")["version"] == "v1"
    expect_conflict(lambda: ShotStore(r).import_cube("c", "v2", CUBE, bad_meta), "META_TOO_DEEP")
    ShotStore(r).import_cube("c", "v2", CUBE, {})
    deep_list = cur = []
    for _ in range(5000):
        nxt = []; cur.append(nxt); cur = nxt
    expect_conflict(lambda: ShotStore(r).capture("d3", "I.JPG", JPEG, {"x": deep_list}), "META_TOO_DEEP")
    return f"max_depth={_MAX_META_DEPTH} readable, +1 rejected both paths"

@case("N04_cycle_dag_hugeint_nan_nonserializable")
def _(r):
    cyc = {}; cyc["self"] = cyc
    expect_conflict(lambda: ShotStore(r).capture("c1", "I.JPG", JPEG, cyc), "META_CYCLE")
    lst = []; lst.append(lst)
    expect_conflict(lambda: ShotStore(r).capture("c1", "I.JPG", JPEG, {"x": lst}), "META_CYCLE")
    shared = {"v": [1, 2, 3]}
    ShotStore(r).capture("c1", "I.JPG", JPEG, {"a": shared, "b": shared})  # DAG ok
    assert "c1" in ShotStore(r).index()
    expect_conflict(lambda: ShotStore(r).capture("c2", "I.JPG", JPEG, {"n": 10 ** 5000000}),
                    "META_TOO_LARGE")
    expect_conflict(lambda: ShotStore(r).capture("c2", "I.JPG", JPEG, {"n": float("nan")}),
                    "META_NOT_SERIALIZABLE")
    expect_conflict(lambda: ShotStore(r).capture("c2", "I.JPG", JPEG, {"n": object()}),
                    "META_NOT_SERIALIZABLE")
    ShotStore(r).capture("c2", "I.JPG", JPEG, META); return "cycle/DAG/int/NaN/object explicit"

@case("N05_unicode_escape_expansion_and_breadth")
def _(r):
    # 800k 'é': utf8 1.6MB (passes lower-bound) but \uXXXX encoded 4.8MB > cap
    expect_conflict(lambda: ShotStore(r).capture("u1", "I.JPG", JPEG, {"blob": "é" * 800000}),
                    "META_TOO_LARGE")
    ShotStore(r).capture("u1", "I.JPG", JPEG, {"blob": "é" * 1000})
    assert "u1" in ShotStore(r).index()
    wide = {f"k{i}": "x" * 100 for i in range(60000)}  # breadth > cap (S0 code)
    expect_conflict(lambda: ShotStore(r).import_cube("c", "v1", CUBE, wide), "META_TOO_BROAD")
    ShotStore(r).import_cube("c", "v1", CUBE, {}); return "escape-expansion + breadth rejected"

@case("N06_versions_variants_file_symlinks_fifo")
def _(r):
    variants = []
    for i, kind in enumerate(["file", "link_dir", "link_file", "dangling", "fifo"]):
        cid = f"cube{i}"; cdir = r / "cubes" / cid; cdir.mkdir(parents=True)
        v = cdir / "versions"; outside = r / f"out{i}"; outside.mkdir()
        if kind == "file": v.write_bytes(b"file not dir")
        elif kind == "link_dir": os.symlink(outside, v)
        elif kind == "link_file":
            (outside / "f").write_bytes(b"x"); os.symlink(outside / "f", v)
        elif kind == "dangling": os.symlink(r / "nope", v)
        else: os.mkfifo(v)
        expect_conflict(lambda cid=cid: ShotStore(r).import_cube(cid, "v1", CUBE, {}),
                        "VERSIONS_NOT_DIR")
        assert not list((r / "staging_cubes").iterdir()), "staged despite rejection"
        assert not list(outside.glob("v1")), "bytes escaped"
        if kind == "file": assert v.read_bytes() == b"file not dir"
        v.unlink()  # test harness removes its own plant; version must not be burned
        ShotStore(r).import_cube(cid, "v1", CUBE, {})
        assert ShotStore(r).current_cube(cid)["version"] == "v1"
        variants.append(kind)
    return "variants=" + ",".join(variants) + " rejected, intact, retry ok"

@case("N07_idempotent_rejections_and_recover")
def _(r):
    ShotStore(r).capture("good", "I.JPG", JPEG, META)
    codes = []
    for _ in range(3):
        e = expect_conflict(lambda: ShotStore(r).capture(
            "x1", "I.JPG", JPEG, {"blob": "A" * (5 * 1024 * 1024)}), "META_TOO_LARGE")
        codes.append((e.code, e.detail["cap_bytes"]))
    assert len(set(codes)) == 1
    idx1 = ShotStore(r).recover(); tree1 = sorted(str(p.relative_to(r)) for p in r.rglob("*"))
    idx2 = ShotStore(r).recover(); tree2 = sorted(str(p.relative_to(r)) for p in r.rglob("*"))
    assert set(idx1) == set(idx2) == {"good"} and tree1 == tree2
    ShotStore(r).capture("x1", "I.JPG", JPEG, META)
    assert {"good", "x1"} <= set(ShotStore(r).index()); return "reject x3 same code, recover x2 stable"

@case("N08_no_unlink_ast")
def _(r):
    src = (Path(sys.argv[1]) / "shot_store.py").read_text()
    tree = ast.parse(src); calls = [n.func.attr for n in ast.walk(tree)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    bad = [c for c in calls if c in ("unlink", "remove", "rmtree", "removedirs")]
    assert not bad, bad
    return f"rename={calls.count('rename')} replace={calls.count('replace')} unlink/remove/rmtree=0"

@case("N09_seeded_meta_fuzz")
def _(r):
    rng = random.Random(20261223); ok = rej = 0
    def rand_meta(depth=0):
        kind = rng.choice(["str", "int", "float", "bool", "none", "list", "dict",
                           "bigstr", "deep"] if depth < 3 else
                          ["str", "int", "bool", "none"])
        if kind == "str": return "".join(rng.choice("abcé\x01") for _ in range(rng.randrange(50)))
        if kind == "int": return rng.choice([0, -1, 10 ** rng.randrange(1, 100)])
        if kind == "float": return rng.choice([0.5, -1.25, 1e30])
        if kind == "bool": return rng.choice([True, False])
        if kind == "none": return None
        if kind == "list": return [rand_meta(depth + 1) for _ in range(rng.randrange(5))]
        if kind == "dict": return {f"k{i}": rand_meta(depth + 1) for i in range(rng.randrange(5))}
        if kind == "bigstr": return "A" * rng.choice([1000, 100000, 2000000, 5000000])
        cur = leaf = {}
        for _ in range(rng.choice([10, 63, 64, 65, 200, 5000])):
            leaf["a"] = {}; leaf = leaf["a"]
        return cur
    for i in range(300):
        meta = {"look_id": "x", "v": rand_meta()}
        if rng.random() < 0.05: meta["self"] = meta
        sid = f"s{i}"
        try:
            ShotStore(r).capture(sid, "I.JPG", JPEG, meta); ok += 1
            assert sid in ShotStore(r).index(), f"false success {sid}"
            assert (r / f"captures/{sid}/manifest.json").stat().st_size <= _MAX_JSON
        except Conflict:
            rej += 1
            assert not (r / f"staging/{sid}").exists()
            ShotStore(r).capture(sid, "I.JPG", JPEG, META)  # id reusable
            assert sid in ShotStore(r).index()
    for i in range(100):
        meta = {"v": rand_meta()}
        try:
            ShotStore(r).import_cube("fz", f"v{i}", CUBE, meta); ok += 1
            assert ShotStore(r).current_cube("fz")["version"] == f"v{i}"
        except Conflict:
            rej += 1
            ShotStore(r).import_cube("fz", f"v{i}", CUBE, {})
            assert ShotStore(r).current_cube("fz")["version"] == f"v{i}"
    return f"seed=20261223 iters=400 accepted_readable={ok} rejected_reusable={rej} other_exc=0"

fails = [n for n, s in R if s == "FAIL"]
print(f"SUMMARY {len(R) - len(fails)}/{len(R)} PASS fails={fails}")
sys.exit(1 if fails else 0)
