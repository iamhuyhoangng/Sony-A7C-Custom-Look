#!/usr/bin/env python3
"""Seeded JSON fuzz for G1 v2 final: capture manifest, cube manifest, pointer.

Mutations: non-dict, wrong types, missing/extra/duplicate keys, traversal ids,
truncated/binary/empty, identity mismatch, bad sha, NaN, oversized.
Invariants per iteration: index()/recover() never raise; good items stay
accessible; committed bytes survive somewhere; no false success (bad item
never indexed / current_cube never reports mutated identity).
Seed fixed: 20261223. Run: python3 test_json_fuzz.py
"""
import copy, hashlib, json, random, shutil, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # S0 staging root
from shot_store import ShotStore, Conflict, NotFound

JPEG = b"\xff\xd8" + b"FUZZ-SYNTH-" * 80 + b"\xff\xd9"
GOOD = JPEG + b"GOOD"
CUBE = b'TITLE "fuzz"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n'
META = {"look_id": "clear_v5", "strength_pct": 75}
SEED = 20261223

def mutations(base, rng):
    """Yield (label, bytes) invalid JSON payloads derived from base dict."""
    out = []
    for label, blob in [("list", b"[]"), ("str", b'"x"'), ("int", b"123"),
                        ("null", b"null"), ("bool", b"true"), ("empty", b""),
                        ("binary", b"\x00\xff\xfe"), ("truncated", b'{"a":'),
                        ("nan", b'{"a": NaN}'), ("trailing", b'{} garbage')]:
        out.append((label, blob))
    keys = list(base)
    for k in keys:  # missing each key
        m = copy.deepcopy(base); del m[k]
        out.append((f"missing:{k}", json.dumps(m).encode()))
    m = copy.deepcopy(base); m["extra_evil"] = 1
    out.append(("extra_key", json.dumps(m).encode()))
    # duplicate key (raw text)
    raw = json.dumps(base)
    out.append(("duplicate_key", (raw[:-1] + f',"{keys[0]}":{json.dumps(base[keys[0]])}' + "}").encode()))
    bad_values = [None, True, 123, 1.5, [], {}, "../../evil", "a/b", "a\\b",
                  "..", "", "x" * 65, "CON", "t1.", "ảnh", "0" * 64, "Z" * 64]
    for k in keys:
        for v in bad_values:
            if base[k] == v:
                continue
            m = copy.deepcopy(base); m[k] = v
            out.append((f"wrong:{k}={v!r:.24}", json.dumps(m).encode()))
    # random byte flips / truncations of the valid encoding
    valid = json.dumps(base, sort_keys=True).encode()
    for i in range(30):
        b = bytearray(valid)
        for _ in range(rng.randint(1, 6)):
            b[rng.randrange(len(b))] = rng.randrange(256)
        out.append((f"byteflip{i}", bytes(b)))
        out.append((f"truncate{i}", valid[:rng.randrange(len(valid))]))
    rng.shuffle(out)
    return out

def bytes_survive(root, payload, fname):
    h = hashlib.sha256(payload).hexdigest()
    return any(hashlib.sha256(f.read_bytes()).hexdigest() == h
               for f in Path(root).rglob(fname)
               if f.is_file() and not f.is_symlink())

def main():
    rng = random.Random(SEED)
    total = 0; failures = []

    # --- capture manifest fuzz ---
    # base manifest as written by capture()
    probe_root = Path(tempfile.mkdtemp(prefix="g1fuzz_base_"))
    ShotStore(probe_root).capture("bad", "IMG_0001.JPG", JPEG, META)
    base_cap = json.loads((probe_root / "captures/bad/manifest.json").read_text())
    shutil.rmtree(probe_root, ignore_errors=True)
    for label, blob in mutations(base_cap, rng):
        # A mutation that is still a fully valid manifest for "bad" is not a
        # failure case (e.g. byteflip inside meta string); detect via store.
        total += 1
        root = Path(tempfile.mkdtemp(prefix="g1fuzz_"))
        try:
            st = ShotStore(root)
            st.capture("bad", "IMG_0001.JPG", JPEG, META)
            st.capture("good", "IMG_0002.JPG", GOOD, META)
            (root / "captures/bad/manifest.json").write_bytes(blob)
            idx = ShotStore(root).index()          # must not raise
            assert "good" in idx, f"{label}: good lost from index"
            if "bad" in idx:  # only acceptable if still strictly valid+hash ok
                assert idx["bad"]["shot_id"] == "bad"
                assert idx["bad"]["sha256"] == hashlib.sha256(JPEG).hexdigest()
                assert type(idx["bad"]["protect"]) is bool
            idx2 = ShotStore(root).recover()       # must not raise / stop midway
            assert "good" in idx2, f"{label}: good lost after recover"
            ShotStore(root).recover()
            assert bytes_survive(root, JPEG, "image.jpg"), f"{label}: bad bytes destroyed"
            assert bytes_survive(root, GOOD, "image.jpg"), f"{label}: good bytes destroyed"
        except Exception as e:
            failures.append(f"capture/{label}: {type(e).__name__}: {e}")
        finally:
            shutil.rmtree(root, ignore_errors=True)

    # --- cube manifest + pointer fuzz ---
    probe_root = Path(tempfile.mkdtemp(prefix="g1fuzz_base_"))
    st = ShotStore(probe_root); st.import_cube("clear", "v1", CUBE, {})
    base_cube = json.loads((probe_root / "cubes/clear/versions/v1/manifest.json").read_text())
    base_ptr = json.loads((probe_root / "cubes/clear/current.json").read_text())
    shutil.rmtree(probe_root, ignore_errors=True)

    for target, base in (("cube_manifest", base_cube), ("pointer", base_ptr)):
        for label, blob in mutations(base, rng):
            total += 1
            root = Path(tempfile.mkdtemp(prefix="g1fuzz_"))
            try:
                st = ShotStore(root)
                st.import_cube("clear", "v1", CUBE, {})
                st.import_cube("clear", "v2", CUBE + b"#2", {})
                st.capture("good", "IMG_0002.JPG", GOOD, META)
                if target == "cube_manifest":
                    (root / "cubes/clear/versions/v2/manifest.json").write_bytes(blob)
                else:
                    (root / "cubes/clear/current.json").write_bytes(blob)
                # current_cube: either explicit error, or strictly-valid identity
                try:
                    got = ShotStore(root).current_cube("clear")
                    assert got["cube_id"] == "clear" and got["version"] in ("v1", "v2"), \
                        f"false metadata {got}"
                except (NotFound, Conflict):
                    pass
                try:
                    got = ShotStore(root).rollback_cube("clear")
                    assert got["cube_id"] == "clear" and got["version"] in ("v1", "v2")
                except (NotFound, Conflict):
                    pass
                idx = ShotStore(root).recover()    # never raises
                assert "good" in idx, f"{target}/{label}: good shot lost"
                assert bytes_survive(root, CUBE, "profile.cube"), f"{target}/{label}: cube v1 destroyed"
                assert bytes_survive(root, CUBE + b"#2", "profile.cube"), f"{target}/{label}: cube v2 destroyed"
                assert bytes_survive(root, GOOD, "image.jpg")
            except Exception as e:
                failures.append(f"{target}/{label}: {type(e).__name__}: {e}")
            finally:
                shutil.rmtree(root, ignore_errors=True)

    # --- many bad items at once: recover must process all, good survives ---
    root = Path(tempfile.mkdtemp(prefix="g1fuzz_many_"))
    try:
        st = ShotStore(root)
        st.capture("good", "IMG_0000.JPG", GOOD, META)
        for i in range(20):
            st.capture(f"bad{i}", "IMG_0001.JPG", JPEG, META)
            (root / f"captures/bad{i}/manifest.json").write_bytes(
                [b"[]", b'"x"', b"{torn", b"null", b'{"shot_id":"../evil"}'][i % 5])
        (root / "staging/junkfile").write_bytes(JPEG)
        idx = ShotStore(root).recover()
        assert sorted(idx) == ["good"], sorted(idx)
        assert len(list((root / "quarantine").glob("bad*"))) == 20
        total += 1
    except Exception as e:
        failures.append(f"many_bad: {type(e).__name__}: {e}")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    print(f"seed={SEED} iterations={total} failures={len(failures)}")
    for f in failures[:30]:
        print("FAIL", f)
    print("FUZZ PASS" if not failures else "FUZZ FAIL")
    return 1 if failures else 0

if __name__ == "__main__":
    raise SystemExit(main())
