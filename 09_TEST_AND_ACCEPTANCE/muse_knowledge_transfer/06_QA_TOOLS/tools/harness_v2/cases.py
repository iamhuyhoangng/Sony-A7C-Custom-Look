"""Black-box QA cases (harness_v2, hardened). Each case takes an adapter
*factory* (fresh adapter per case) and raises checks.CheckFailure on
failure; the return dict is evidence.  No optimisable check statements
are used anywhere: every oracle check is an explicit check() call that
raises unconditionally, and the runner refuses to run under -O at all.

Cases check the CONTRACT.md oracle: exact error codes, required fields,
side effects verified by re-reading state (an ok response that did not
execute fails), and state_digest unchanged after every failure.
Stdlib only; no candidate code.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Callable

from . import fixtures as fx
from .adapter import CONTRACT_VERSION, REQUIRED_CAPABILITIES, canonical_digest, sha256_hex
from .checks import check, require_fail, require_fields, require_ok

META = dict(fx.EXAMPLE_METADATA)


@dataclass(frozen=True)
class Case:
    case_id: str
    category: str
    description: str
    expected: str               # human-readable oracle
    expected_error_code: str | None
    state_preserved_on_failure: bool | None
    fn: Callable


# -- helpers ---------------------------------------------------------------
def _session(a) -> str:
    r = require_ok(a.create_session(dict(META)), "create_session",
                   ("session_id", "look_id", "lut_sha256", "grid_size",
                    "generation", "state_digest"))
    check(isinstance(r["session_id"], str) and r["session_id"], r)
    check(r["look_id"] == "builtin:none" and r["generation"] == 0, r)
    check(r["lut_sha256"] is None and r["grid_size"] is None, r)
    return r["session_id"]


def _state(a, sid) -> dict:
    r = require_ok(a.get_state(sid), "get_state",
                   ("session_id", "look_id", "lut_sha256", "grid_size",
                    "generation", "state_digest", "expected_metadata",
                    "known_look_ids"))
    check(r["session_id"] == sid, r)
    check(type(r["generation"]) is int and r["generation"] >= 0, r)
    # Digest must be the canonical digest of the reported fields: an ok
    # response whose data is internally inconsistent fails here.
    recomputed = canonical_digest({
        "look_id": r["look_id"], "lut_sha256": r["lut_sha256"],
        "grid_size": r["grid_size"], "generation": r["generation"]})
    check(r["state_digest"] == recomputed,
          f"state_digest inconsistent with fields: {r}")
    return r


def _import_ok(a, sid, look_id, data, grid) -> dict:
    r = require_ok(a.import_lut(sid, **fx.import_args(look_id, data, grid)),
                   "import_lut",
                   ("look_id", "lut_sha256", "grid_size", "generation",
                    "state_digest"))
    check(r["look_id"] == look_id, r)
    check(r["lut_sha256"] == sha256_hex(data) and r["grid_size"] == grid, r)
    # Side-effect verification: success must have actually executed.
    st = _state(a, sid)
    check(st["look_id"] == look_id and st["lut_sha256"] == sha256_hex(data)
          and st["grid_size"] == grid, f"import ok but state not updated: {st}")
    check(st["state_digest"] == r["state_digest"]
          and st["generation"] == r["generation"], (r, st))
    check(look_id in st["known_look_ids"], st)
    return r


def _full_metadata(a, sid, **overrides) -> dict:
    st = _state(a, sid)
    md = {**META, "look_id": st["look_id"], "lut_sha256": st["lut_sha256"]}
    md.update(overrides)
    return md


def _expect_fail_preserving(a, sid, resp, code) -> dict:
    before = _expect_fail_preserving.before  # set by caller via _arm()
    require_fail(resp, f"expected {code}", code)
    after = _state(a, sid)
    check(after["state_digest"] == before["state_digest"], f"state not preserved on {code}: {before} -> {after}")
    check(after["look_id"] == before["look_id"])
    check(after["lut_sha256"] == before["lut_sha256"])
    check(after["grid_size"] == before["grid_size"])
    check(after["generation"] == before["generation"])
    check(after["known_look_ids"] == before["known_look_ids"],
          f"known looks changed on {code}: {before} -> {after}")
    return {"error_code": code, "state_digest": after["state_digest"]}


def _arm(a, sid) -> dict:
    _expect_fail_preserving.before = _state(a, sid)
    return _expect_fail_preserving.before


def _seeded(a):
    """Session with look_a (identity 17) active; returns (sid, data_a)."""
    sid = _session(a)
    data = fx.fixture_bytes("identity_17")
    _import_ok(a, sid, "look_a", data, 17)
    return sid, data


# -- case bodies -----------------------------------------------------------
def _hello(factory):
    a = factory()
    r = require_ok(a.hello(), "hello",
                   ("contract_version", "adapter_name", "adapter_version",
                    "candidate_id", "capabilities"))
    check(r["contract_version"] == CONTRACT_VERSION, r)
    check(isinstance(r["adapter_name"], str) and r["adapter_name"], r)
    check(r["candidate_id"] is None or isinstance(r["candidate_id"], str), r)
    check(isinstance(r["capabilities"], list), r)
    missing = sorted(set(REQUIRED_CAPABILITIES) - set(r["capabilities"]))
    check(not missing, f"hello missing required capabilities {missing}: {r}")
    return {"adapter_name": r["adapter_name"],
            "candidate_id": r["candidate_id"],
            "capabilities": sorted(r["capabilities"])}


def _valid_import(grid):
    def run(factory):
        a = factory()
        sid = _session(a)
        data = fx.fixture_bytes(f"identity_{grid}")
        r = _import_ok(a, sid, f"look_{grid}", data, grid)
        st = _state(a, sid)
        check(st["look_id"] == f"look_{grid}" and st["grid_size"] == grid)
        check(st["generation"] == 1)
        return {"grid": grid, "lut_sha256": r["lut_sha256"],
                "byte_len": len(data)}
    return run


def _invalid_import(fixture, code, declared_grid=17):
    def run(factory):
        a = factory()
        sid, _ = _seeded(a)
        _arm(a, sid)
        data = fx.fixture_bytes(fixture)
        r = a.import_lut(sid, **fx.import_args("look_bad", data, declared_grid))
        return _expect_fail_preserving(a, sid, r, code)
    return run


def _hash_mismatch(factory):
    a = factory(); sid, _ = _seeded(a); _arm(a, sid)
    data = fx.fixture_bytes("shifted_17")
    wrong = sha256_hex(b"not the lut bytes")
    r = a.import_lut(sid, **fx.import_args("look_b", data, 17,
                                           declared_sha256=wrong))
    return _expect_fail_preserving(a, sid, r, "HASH_MISMATCH")


def _grid_mismatch(factory):
    a = factory(); sid, _ = _seeded(a); _arm(a, sid)
    data = fx.fixture_bytes("identity_17")  # header 17, declare 33
    r = a.import_lut(sid, **fx.import_args("look_b", data, 17,
                                           declared_grid=33))
    return _expect_fail_preserving(a, sid, r, "GRID_MISMATCH")


def _failed_import_preserves(factory):
    """Dedicated: several failure kinds in a row never disturb look_a, and a
    later good import still works (no poisoned session)."""
    a = factory(); sid, data_a = _seeded(a)
    before = _state(a, sid)
    attempts = [
        ("malformed_bad_token", "MALFORMED_LUT"),
        ("nan_value", "NON_FINITE_VALUE"),
        ("partial_truncated", "MALFORMED_LUT"),
    ]
    for fixture, code in attempts:
        _arm(a, sid)
        data = fx.fixture_bytes(fixture)
        r = a.import_lut(sid, **fx.import_args("look_bad", data, 17))
        _expect_fail_preserving(a, sid, r, code)
    check(_state(a, sid)["state_digest"] == before["state_digest"])
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    return {"attempts": [c for _, c in attempts],
            "preserved_digest": before["state_digest"]}


def _mutate_during_read(factory):
    """Two-phase: a staged offset rewritten with different bytes must poison
    the commit (SOURCE_MUTATED_DURING_READ), preserving state. Identical
    rewrite is idempotent and must not poison a fresh import."""
    a = factory(); sid, _ = _seeded(a); _arm(a, sid)
    data = fx.fixture_bytes("shifted_17")
    begin = a.begin_import(sid, "look_b", sha256_hex(data), 17, len(data))
    check(begin["ok"], begin)
    iid = begin["import_id"]
    half = len(data) // 2
    check(a.write_chunk(sid, iid, 0, fx.b64(data[:half]))["ok"])
    mutated = bytes([data[0] ^ 0xFF]) + data[1:half]
    check(a.write_chunk(sid, iid, 0, fx.b64(mutated))["ok"])
    check(a.write_chunk(sid, iid, half, fx.b64(data[half:]))["ok"])
    r = a.commit_import(sid, iid)
    evidence = _expect_fail_preserving(a, sid, r, "SOURCE_MUTATED_DURING_READ")
    # Idempotent identical rewrite on a fresh staged import succeeds.
    begin2 = a.begin_import(sid, "look_b", sha256_hex(data), 17, len(data))
    iid2 = begin2["import_id"]
    check(a.write_chunk(sid, iid2, 0, fx.b64(data[:half]))["ok"])
    check(a.write_chunk(sid, iid2, 0, fx.b64(data[:half]))["ok"])
    check(a.write_chunk(sid, iid2, half, fx.b64(data[half:]))["ok"])
    check(a.commit_import(sid, iid2)["ok"])
    return evidence


def _partial_two_phase(factory):
    a = factory(); sid, _ = _seeded(a); _arm(a, sid)
    data = fx.fixture_bytes("shifted_17")
    begin = a.begin_import(sid, "look_b", sha256_hex(data), 17, len(data))
    iid = begin["import_id"]
    check(a.write_chunk(sid, iid, 0, fx.b64(data[: len(data) // 3]))["ok"])
    r = a.commit_import(sid, iid)  # 2/3 of bytes never arrived
    return _expect_fail_preserving(a, sid, r, "PARTIAL_FILE")


def _rollback(factory):
    a = factory(); sid = _session(a)
    _import_ok(a, sid, "look_a", fx.fixture_bytes("identity_17"), 17)
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    _import_ok(a, sid, "look_c", fx.fixture_bytes("identity_32"), 32)
    seq = []
    for expected_look in ("look_b", "look_a", "builtin:none"):
        r = a.rollback_look(sid)
        check(r["ok"] and r["look_id"] == expected_look, r)
        seq.append(r["look_id"])
    _arm(a, sid)
    r = a.rollback_look(sid)
    _expect_fail_preserving(a, sid, r, "NO_PREVIOUS_LOOK")
    return {"rollback_sequence": seq}


def _switch_unknown_and_known(factory):
    a = factory(); sid, _ = _seeded(a)
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    _arm(a, sid)
    r = a.switch_look(sid, "look_does_not_exist")
    _expect_fail_preserving(a, sid, r, "UNKNOWN_LOOK")
    r = a.switch_look(sid, "look_a")
    check(r["ok"] and r["look_id"] == "look_a", r)
    return {"switched_to": "look_a"}


def _switch_during_processing(factory):
    a = factory(); sid, _ = _seeded(a)
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    check(a.switch_look(sid, "look_a")["ok"])
    md = _full_metadata(a, sid)
    begin = a.begin_processing(sid, "img_1", fx.image_sha("img_1"), md)
    check(begin["ok"], begin)
    check(a.switch_look(sid, "look_b")["ok"])  # switch mid-processing
    fin = a.finish_processing(sid, begin["job_id"], "img_1",
                              fx.image_sha("img_1"))
    check(fin["ok"], fin)
    check(fin["snapshot"] == begin["snapshot"], (begin, fin))
    check(fin["snapshot"]["look_id"] == "look_a")
    check(_state(a, sid)["look_id"] == "look_b")  # switch still took effect
    return {"job_look": fin["snapshot"]["look_id"],
            "current_look": "look_b",
            "job_generation": fin["snapshot"]["generation"]}


def _capture_snapshot_consistency(factory):
    """Interleaved switch/capture: every snapshot's (look, hash, grid,
    generation) must be one coherent generation, generations monotonic."""
    a = factory(); sid, data_a = _seeded(a)
    data_b = fx.fixture_bytes("shifted_17")
    _import_ok(a, sid, "look_b", data_b, 17)
    known = {"look_a": (sha256_hex(data_a), 17),
             "look_b": (sha256_hex(data_b), 17)}
    snaps = []
    for look in ("look_a", "look_b", "look_a", "look_b"):
        check(a.switch_look(sid, look)["ok"])
        r = a.capture_snapshot(sid, "img_1")
        check(r["ok"], r)
        snap = r["snapshot"]
        check((snap["lut_sha256"], snap["grid_size"]) == known[snap["look_id"]], snap)
        check(snap["look_id"] == look and snap["metadata"] == META, snap)
        snaps.append(snap)
    gens = [s["generation"] for s in snaps]
    check(gens == sorted(gens) and len(set(gens)) == len(gens), gens)
    # Same state captured twice: identical snapshot digest.
    again = a.capture_snapshot(sid, "img_1")["snapshot"]
    check(again["snapshot_digest"] == snaps[-1]["snapshot_digest"])
    return {"generations": gens}


def _cross_session_wrong_image(factory):
    a = factory(); sid_a, _ = _seeded(a)
    sid_b = _session(a)
    begin = a.begin_processing(sid_a, "img_1", fx.image_sha("img_1"),
                               _full_metadata(a, sid_a))
    check(begin["ok"], begin)
    # Wrong image in the owning session: rejected, job not consumed.
    _arm(a, sid_a)
    r = a.finish_processing(sid_a, begin["job_id"], "img_2",
                            fx.image_sha("img_2"))
    _expect_fail_preserving(a, sid_a, r, "WRONG_IMAGE")
    # Right image id, wrong hash: also WRONG_IMAGE.
    r = a.finish_processing(sid_a, begin["job_id"], "img_1",
                            fx.image_sha("img_other"))
    check(not r["ok"] and r["error_code"] == "WRONG_IMAGE", r)
    # Job id presented to another session: not visible there.
    _arm(a, sid_b)
    r = a.finish_processing(sid_b, begin["job_id"], "img_1",
                            fx.image_sha("img_1"))
    _expect_fail_preserving(a, sid_b, r, "UNKNOWN_JOB")
    # Correct finish still works afterwards.
    fin = a.finish_processing(sid_a, begin["job_id"], "img_1",
                              fx.image_sha("img_1"))
    check(fin["ok"] and fin["snapshot"] == begin["snapshot"], fin)
    return {"wrong_image_rejected": True, "cross_session_rejected": True}


def _state_recovery(factory):
    a = factory(); sid, _ = _seeded(a)
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    exported = a.export_state(sid)
    check(exported["ok"], exported)
    digest_at_export = _state(a, sid)["state_digest"]
    check(exported["state_digest"] == digest_at_export)
    # Diverge, then restore into a fresh session: exact digest recovered,
    # and rollback history survives (look_a is previous).
    sid2 = _session(a)
    r = a.restore_state(sid2, exported["state_blob_b64"])
    check(r["ok"] and r["state_digest"] == digest_at_export, r)
    check(r["look_id"] == "look_b")
    rb = a.rollback_look(sid2)
    check(rb["ok"] and rb["look_id"] == "look_a", rb)
    return {"recovered_digest": digest_at_export}


def _state_recovery_corrupt(factory):
    a = factory(); sid, _ = _seeded(a)
    blob = base64.b64decode(a.export_state(sid)["state_blob_b64"])
    variants = {
        "truncated": blob[: len(blob) // 2],
        "byte_flipped": blob[:20] + bytes([blob[20] ^ 0xFF]) + blob[21:],
        "garbage": b"not a state blob at all",
        "empty": b"",
    }
    for name, bad in variants.items():
        _arm(a, sid)
        r = a.restore_state(sid, base64.b64encode(bad).decode())
        _expect_fail_preserving(a, sid, r, "STATE_CORRUPT")
    return {"corrupt_variants_rejected": sorted(variants)}


def _metadata_mismatch(factory):
    a = factory(); sid, data_a = _seeded(a)
    good = _full_metadata(a, sid)
    check(a.validate_metadata(sid, good)["ok"])
    bad_variants = {
        "camera_model": "OTHER-CAMERA", "firmware": "9.9-other",
        "color_space": "AdobeRGB", "bit_depth": 16,
        "look_id": "look_b", "lut_sha256": sha256_hex(b"other"),
    }
    for field, value in bad_variants.items():
        _arm(a, sid)
        r = a.validate_metadata(sid, {**good, field: value})
        _expect_fail_preserving(a, sid, r, "METADATA_MISMATCH")
        check(field in r.get("mismatched_fields", []), (field, r))
    # Missing field is a mismatch too (fail-closed, never assumed).
    _arm(a, sid)
    incomplete = {k: v for k, v in good.items() if k != "firmware"}
    r = a.validate_metadata(sid, incomplete)
    _expect_fail_preserving(a, sid, r, "METADATA_MISMATCH")
    # Mismatched metadata also blocks begin_processing and render.
    r = a.begin_processing(sid, "img_1", fx.image_sha("img_1"),
                           {**good, "color_space": "AdobeRGB"})
    check(not r["ok"] and r["error_code"] == "METADATA_MISMATCH", r)
    r = a.render(sid, "jpeg", "img_1", fx.EXAMPLE_PIXELS,
                 {**good, "bit_depth": 16})
    check(not r["ok"] and r["error_code"] == "METADATA_MISMATCH", r)
    return {"fields_checked": sorted(bad_variants)}


def _liveview_jpeg_sync(factory):
    """Offline sync: same snapshot+input on liveview and jpeg surfaces gives
    byte-identical output; after a Look switch both move together; a stale
    liveview snapshot is detectable against the new jpeg snapshot."""
    a = factory(); sid, _ = _seeded(a)  # identity look_a
    md = _full_metadata(a, sid)
    lv = a.render(sid, "liveview", "img_1", fx.EXAMPLE_PIXELS, md)
    jp = a.render(sid, "jpeg", "img_1", fx.EXAMPLE_PIXELS, md)
    check(lv["ok"] and jp["ok"], (lv, jp))
    check(lv["pixels"] == fx.EXAMPLE_PIXELS, lv)  # identity LUT
    check(lv["output_sha256"] == jp["output_sha256"])
    check(lv["snapshot"]["snapshot_digest"] == jp["snapshot"]["snapshot_digest"])
    # Switch to shifted look: both surfaces change, still in sync.
    _import_ok(a, sid, "look_b", fx.fixture_bytes("shifted_17"), 17)
    md_b = _full_metadata(a, sid)
    lv2 = a.render(sid, "liveview", "img_1", fx.EXAMPLE_PIXELS, md_b)
    jp2 = a.render(sid, "jpeg", "img_1", fx.EXAMPLE_PIXELS, md_b)
    check(lv2["output_sha256"] == jp2["output_sha256"])
    check(lv2["output_sha256"] != lv["output_sha256"])  # look actually applied
    check(lv2["snapshot"]["generation"] > lv["snapshot"]["generation"])
    check(lv["snapshot"]["snapshot_digest"] != jp2["snapshot"]["snapshot_digest"])
    # Varied input must produce varied output (fixed-fixture returns fail),
    # on both surfaces, still in sync.
    other_pixels = [[10, 20, 30], [200, 100, 50]]
    lv3 = a.render(sid, "liveview", "img_2", other_pixels, md_b)
    jp3 = a.render(sid, "jpeg", "img_2", other_pixels, md_b)
    require_ok(lv3, "render liveview varied", ("pixels", "output_sha256", "snapshot"))
    require_ok(jp3, "render jpeg varied", ("pixels", "output_sha256", "snapshot"))
    check(lv3["pixels"] == jp3["pixels"]
          and lv3["output_sha256"] == jp3["output_sha256"], (lv3, jp3))
    check(lv3["pixels"] != lv2["pixels"]
          and lv3["output_sha256"] != lv2["output_sha256"], (lv2, lv3))
    check(len(lv3["pixels"]) == len(other_pixels), lv3)
    return {"identity_output_sha256": lv["output_sha256"],
            "shifted_output_sha256": lv2["output_sha256"]}


def _ram_cycles(factory):
    """Repeated import/switch/rollback/render cycles must not grow allocated
    bytes or handles beyond tolerance; session create/close cycles leak
    nothing globally."""
    a = factory(); sid = _session(a)
    data_a, data_b = fx.fixture_bytes("identity_33"), fx.fixture_bytes("shifted_33")
    _import_ok(a, sid, "look_a", data_a, 33)
    _import_ok(a, sid, "look_b", data_b, 33)
    base = a.resource_stats(sid)
    check(base["ok"], base)
    cycles = 30
    for i in range(cycles):
        _import_ok(a, sid, "look_a", data_a, 33)   # idempotent re-import
        _import_ok(a, sid, "look_b", data_b, 33)
        check(a.switch_look(sid, "look_a")["ok"])
        md = _full_metadata(a, sid)
        check(a.render(sid, "liveview", "img_1", fx.EXAMPLE_PIXELS, md)["ok"])
        check(a.render(sid, "jpeg", "img_1", fx.EXAMPLE_PIXELS, md)["ok"])
    after = a.resource_stats(sid)
    tolerance = max(1024 * 1024, base["allocated_bytes"] // 10)
    check(after["allocated_bytes"] <= base["allocated_bytes"] + tolerance, (
        base, after))
    check(after["open_handles"] <= base["open_handles"], (base, after))
    global_before = a.resource_stats()
    for _ in range(50):
        s = _session(a)
        check(a.close_session(s)["ok"])
    global_after = a.resource_stats()
    check(global_after["sessions"] == global_before["sessions"], (
        global_before, global_after))
    check(global_after["allocated_bytes"] <= \
        global_before["allocated_bytes"] + tolerance, (global_before, global_after))
    check(global_after["open_handles"] <= global_before["open_handles"])
    return {"cycles": cycles, "baseline_allocated": base["allocated_bytes"],
            "final_allocated": after["allocated_bytes"],
            "baseline_handles": base["open_handles"],
            "final_handles": after["open_handles"]}


def _look_id_conflict(factory):
    a = factory(); sid, _ = _seeded(a); _arm(a, sid)
    data = fx.fixture_bytes("shifted_17")
    r = a.import_lut(sid, **fx.import_args("look_a", data, 17))
    return _expect_fail_preserving(a, sid, r, "LOOK_ID_CONFLICT")


def _unknown_session(factory):
    a = factory()
    for resp in (a.get_state("nope"), a.switch_look("nope", "look_a"),
                 a.rollback_look("nope"), a.close_session("nope")):
        check(not resp["ok"] and resp["error_code"] == "UNKNOWN_SESSION", resp)
    return {"unknown_session_rejected": True}


CASES: list[Case] = [
    Case("HELLO-01", "contract", "hello reports contract version/capabilities",
         "ok with contract_version and non-empty capabilities", None, None,
         _hello),
    *[Case(f"LUT-VALID-{g}", "lut_import", f"valid identity LUT grid {g} imports",
           f"ok, grid_size={g}, lut_sha256 matches bytes, generation=1",
           None, None, _valid_import(g)) for g in (17, 32, 33, 65)],
    Case("LUT-MALFORMED-TOKEN", "lut_import", "non-numeric token in LUT row",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("malformed_bad_token", "MALFORMED_LUT")),
    Case("LUT-MALFORMED-COLUMNS", "lut_import", "row with 2 columns",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("malformed_two_columns", "MALFORMED_LUT")),
    Case("LUT-MALFORMED-HEADER", "lut_import", "missing LUT_3D_SIZE header",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("malformed_missing_header", "MALFORMED_LUT")),
    Case("LUT-MALFORMED-EXTRA", "lut_import", "extra row beyond grid^3",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("malformed_extra_rows", "MALFORMED_LUT")),
    Case("LUT-MALFORMED-SHORT", "lut_import", "far fewer rows than grid^3",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("malformed_short_rows", "MALFORMED_LUT")),
    Case("LUT-NAN", "lut_import", "NaN value in LUT",
         "NON_FINITE_VALUE, state preserved", "NON_FINITE_VALUE", True,
         _invalid_import("nan_value", "NON_FINITE_VALUE")),
    Case("LUT-INF", "lut_import", "+Inf value in LUT",
         "NON_FINITE_VALUE, state preserved", "NON_FINITE_VALUE", True,
         _invalid_import("inf_value", "NON_FINITE_VALUE")),
    Case("LUT-NEG-INF", "lut_import", "-Inf value in LUT",
         "NON_FINITE_VALUE, state preserved", "NON_FINITE_VALUE", True,
         _invalid_import("neg_inf_value", "NON_FINITE_VALUE")),
    Case("LUT-OUT-OF-RANGE", "lut_import", "value 1.5 outside [0,1]",
         "VALUE_OUT_OF_RANGE, state preserved", "VALUE_OUT_OF_RANGE", True,
         _invalid_import("out_of_range_value", "VALUE_OUT_OF_RANGE")),
    Case("LUT-GRID-UNSUPPORTED-66", "lut_import", "grid 66 above maximum",
         "GRID_SIZE_UNSUPPORTED, state preserved", "GRID_SIZE_UNSUPPORTED",
         True, _invalid_import("grid_unsupported_66", "GRID_SIZE_UNSUPPORTED",
                               declared_grid=66)),
    Case("LUT-GRID-UNSUPPORTED-1", "lut_import", "grid 1 below minimum",
         "GRID_SIZE_UNSUPPORTED, state preserved", "GRID_SIZE_UNSUPPORTED",
         True, _invalid_import("grid_unsupported_1", "GRID_SIZE_UNSUPPORTED",
                               declared_grid=1)),
    Case("LUT-HASH-MISMATCH", "lut_import",
         "declared sha256 does not match LUT bytes",
         "HASH_MISMATCH, state preserved", "HASH_MISMATCH", True,
         _hash_mismatch),
    Case("LUT-GRID-MISMATCH", "lut_import",
         "declared grid 33 vs header grid 17 (hash correct)",
         "GRID_MISMATCH, state preserved", "GRID_MISMATCH", True,
         _grid_mismatch),
    Case("LUT-PARTIAL-TRUNCATED", "lut_import",
         "single-shot LUT truncated mid-row (hash of truncated bytes)",
         "MALFORMED_LUT, state preserved", "MALFORMED_LUT", True,
         _invalid_import("partial_truncated", "MALFORMED_LUT")),
    Case("LUT-PARTIAL-EMPTY", "lut_import", "empty LUT file",
         "PARTIAL_FILE, state preserved", "PARTIAL_FILE", True,
         _invalid_import("empty", "PARTIAL_FILE")),
    Case("LUT-PARTIAL-TWO-PHASE", "lut_import",
         "two-phase commit with 2/3 of bytes missing",
         "PARTIAL_FILE, state preserved", "PARTIAL_FILE", True,
         _partial_two_phase),
    Case("LUT-MUTATE-DURING-READ", "lut_import",
         "staged bytes rewritten with different content before commit",
         "SOURCE_MUTATED_DURING_READ, state preserved; identical rewrite ok",
         "SOURCE_MUTATED_DURING_READ", True, _mutate_during_read),
    Case("LUT-FAILED-PRESERVES", "state",
         "repeated failed imports preserve old Look; session not poisoned",
         "each failure preserves digest; later good import succeeds",
         None, True, _failed_import_preserves),
    Case("LUT-LOOK-ID-CONFLICT", "lut_import",
         "re-binding an existing look_id to a different LUT",
         "LOOK_ID_CONFLICT, state preserved", "LOOK_ID_CONFLICT", True,
         _look_id_conflict),
    Case("LOOK-ROLLBACK", "state", "rollback pops history A->B->C to B,A,builtin",
         "rollback sequence look_b, look_a, builtin:none, then "
         "NO_PREVIOUS_LOOK preserved", "NO_PREVIOUS_LOOK", True, _rollback),
    Case("LOOK-SWITCH", "state", "switch to known/unknown Look",
         "unknown -> UNKNOWN_LOOK preserved; known switch succeeds",
         "UNKNOWN_LOOK", True, _switch_unknown_and_known),
    Case("LOOK-SWITCH-DURING-PROCESSING", "processing",
         "switch Look between begin/finish processing",
         "job snapshot frozen at begin Look; current state switched",
         None, None, _switch_during_processing),
    Case("SNAPSHOT-CONSISTENCY", "processing",
         "capture snapshot interleaved with switches",
         "each snapshot internally coherent, generations monotonic, "
         "repeat capture identical", None, None,
         _capture_snapshot_consistency),
    Case("CROSS-SESSION-WRONG-IMAGE", "processing",
         "finish with wrong image/hash; job id used cross-session",
         "WRONG_IMAGE (job not consumed), cross-session UNKNOWN_JOB, "
         "correct finish then succeeds", "WRONG_IMAGE", True,
         _cross_session_wrong_image),
    Case("STATE-RECOVERY", "state", "export then restore into fresh session",
         "restored state_digest equals exported; history survives",
         None, None, _state_recovery),
    Case("STATE-RECOVERY-CORRUPT", "state",
         "restore truncated/flipped/garbage/empty state blob",
         "STATE_CORRUPT each time, state preserved", "STATE_CORRUPT", True,
         _state_recovery_corrupt),
    Case("METADATA-MISMATCH", "metadata",
         "each metadata field mismatched/missing; blocks processing+render",
         "METADATA_MISMATCH with field named, state preserved",
         "METADATA_MISMATCH", True, _metadata_mismatch),
    Case("LIVEVIEW-JPEG-SYNC", "render",
         "offline LiveView vs JPEG render sync across a Look switch",
         "identical output+snapshot per generation on both surfaces; "
         "output changes after switch; stale snapshot detectable",
         None, None, _liveview_jpeg_sync),
    Case("RAM-CYCLES", "resources",
         "30 import/switch/render cycles + 50 session create/close cycles",
         "allocated bytes/handles within tolerance of baseline; no leaks",
         None, None, _ram_cycles),
    Case("SESSION-UNKNOWN", "contract", "operations on unknown session",
         "UNKNOWN_SESSION", "UNKNOWN_SESSION", None, _unknown_session),
]

CASES_BY_ID = {c.case_id: c for c in CASES}
check(len(CASES_BY_ID) == len(CASES), "duplicate case_id")
