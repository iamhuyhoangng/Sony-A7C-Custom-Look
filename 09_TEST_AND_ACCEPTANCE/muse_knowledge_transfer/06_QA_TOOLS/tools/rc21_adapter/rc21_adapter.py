"""QA-side adapter: harness_v2 contract -> REAL RC2.1 candidate code.

Candidate under test (never edited):
  ~/workspace/HOANG_A7C_RC21_QA_DEC29/candidate/
  (zip HOANG_A7C_DEC29_PRODUCT_RC2_AUDIT.zip
   sha256 432c5056ec294deb84d00f04f459e22c81c0ed4711b94824ce25339c1197a748)

Product logic is the candidate's, called for real:
  - .cube parse/validate/hash/grid : lut_importer.load_and_validate_custom_cube
    (+ candidate app.core underneath it, bundled in the RC2 zip)
  - look registry/history/rollback/generation/state-recovery :
    color_pipeline.SimulatorColorPipeline.import_custom_lut/select_look/
    rollback_look_status/export_state_blob_b64/restore_state_blob_b64
  - render liveview : SimulatorColorPipeline.render_snapshot
  - render jpeg     : SimulatorColorPipeline.render_for_capture
  - simulator_state/session_storage/input_dispatch/lcd_renderer imported
    (load check).

Adapter-side THIN TRANSLATION only (contract CONTRACT.md SS4/SS7):
  - contract look_id alias <-> candidate custom:<sha12> id / stock=builtin:none
  - generation offset (reset_all(stock) -> candidate gen 1 is contract gen 0)
  - declared hash/grid comparison, error-message -> contract error_code map
  - two-phase staging buffer (wrapper stages bytes, commit calls candidate)
  - state blob wrapper: candidate export_state_blob_b64 blob carried verbatim
    inside a checksummed QA envelope that also records the contract alias
    map + generation offset (candidate blob knows only candidate ids);
    restore validates envelope + alias consistency against the candidate
    payload BEFORE calling candidate restore_state_blob_b64 for real, and
    only then adopts alias map/offset. Corrupt envelope/candidate blob ->
    STATE_CORRUPT with session state untouched.
  - session/job bookkeeping, metadata field comparison, snapshot/state
    digest formatting, RSS/fd sampling.

Dependency disclosure: RC2 zip bundles app/core.py + tools/ (Option B) but
NOT frozen/ assets. Adapter therefore uses ONLY the candidate tree as
repo_root (no repo-mirror deps): DualLookSession init fails on missing
frozen/, pipeline freeze_ok=False and falls back to stock; stock/custom
render paths (the harness contract surface) do not need frozen LUTs.
app/core.py LF SHA-256 verified against candidate-pinned 7eebd725...
Bytecode writing disabled so candidate tree stays byte-identical.
"""
from __future__ import annotations

import base64
import gc
import hashlib
import importlib
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

import numpy as np

sys.dont_write_bytecode = True

RC2_ROOT = Path.home() / "workspace/HOANG_A7C_RC21_QA_DEC29/candidate"
ZIP_SHA256 = "432c5056ec294deb84d00f04f459e22c81c0ed4711b94824ce25339c1197a748"
# RC2 bundles app/ + tools/; frozen/ intentionally external (Option B).
# No mirror deps: candidate tree alone is repo_root.
DEP_REPO = RC2_ROOT
APP_CORE_PINNED_LF_SHA256 = (
    "7eebd725e455999ffddc6a11c2cc9d126f62b91c774f327baac0abff209ad774")

for _p in (str(RC2_ROOT),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# --- load REAL candidate modules (fail loudly if dependency hash drifts) ---
_core_bytes = (RC2_ROOT / "app/core.py").read_bytes().replace(b"\r\n", b"\n")
APP_CORE_ACTUAL_LF_SHA256 = hashlib.sha256(_core_bytes).hexdigest()
if APP_CORE_ACTUAL_LF_SHA256 != APP_CORE_PINNED_LF_SHA256:
    raise RuntimeError(
        f"app/core.py dependency hash drift: {APP_CORE_ACTUAL_LF_SHA256} "
        f"!= pinned {APP_CORE_PINNED_LF_SHA256}")

cp = importlib.import_module("04_LCD_SIMULATOR.color_pipeline")
li = importlib.import_module("04_LCD_SIMULATOR.lut_importer")
# Load-check the remaining candidate modules named in the task.
sm_mod = importlib.import_module("04_LCD_SIMULATOR.simulator_state")
ss_mod = importlib.import_module("04_LCD_SIMULATOR.session_storage")
idisp_mod = importlib.import_module("04_LCD_SIMULATOR.input_dispatch")
lr_mod = importlib.import_module("04_LCD_SIMULATOR.lcd_renderer")
pkg = importlib.import_module("04_LCD_SIMULATOR")

BUILTIN = "builtin:none"
CANDIDATE_BUILTIN = "stock"  # candidate identity/no-LUT look


def _canonical_digest(obj) -> str:
    text = json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      allow_nan=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _err(code: str, message: str, **extra) -> dict:
    return {"ok": False, "error_code": code, "message": message, **extra}


def _map_lut_error(exc: Exception) -> dict:
    """Translate a real candidate CustomLutValidationError to a contract code."""
    msg = str(exc)
    low = msg.lower()
    if "non-finite" in low:
        code = "NON_FINITE_VALUE"
    elif "outside [0.0, 1.0]" in low or "outside [0, 1]" in low:
        code = "VALUE_OUT_OF_RANGE"
    elif "unsupported lut_3d_size" in low:
        code = "GRID_SIZE_UNSUPPORTED"
    elif "empty" in low:
        code = "PARTIAL_FILE"
    else:
        code = "MALFORMED_LUT"
    return _err(code, f"candidate lut_importer: {msg}")


class _Session:
    def __init__(self, expected_metadata: dict):
        self.pipeline = cp.SimulatorColorPipeline(repo_root=DEP_REPO)
        # Candidate starts on clear_v5 gen 0; contract session starts on
        # builtin (stock) gen 0 with empty history. reset_all is the
        # candidate's own API: stock + history cleared + generation 1.
        self.pipeline.reset_all(default_look=CANDIDATE_BUILTIN)
        self.gen_offset = self.pipeline.generation_id  # contract gen 0
        self.expected_metadata = dict(expected_metadata)
        self.aliases: dict[str, dict] = {}   # contract id -> candidate info
        self.alias_order: list[str] = []
        self.contract_active = BUILTIN
        self.jobs: dict[str, dict] = {}
        self.imports: dict[str, dict] = {}


class Rc2Adapter:
    """harness_v2 ProductAdapter backed by the real RC2 candidate."""

    def __init__(self):
        self._sessions: dict[str, _Session] = {}

    # -- helpers ---------------------------------------------------------
    def _sess(self, session_id):
        return self._sessions.get(session_id)

    def _state_fields(self, session_id: str, s: _Session) -> dict:
        look_id = s.contract_active
        if look_id == BUILTIN:
            lut_sha256, grid_size = None, None
            cand_active = s.pipeline.active_look
            if cand_active != CANDIDATE_BUILTIN:
                raise RuntimeError(
                    f"adapter/candidate active mismatch: contract {look_id} "
                    f"vs candidate {cand_active}")
        else:
            info = s.aliases[look_id]
            rec = s.pipeline.get_custom_lut(info["candidate_id"])
            if rec is None or s.pipeline.active_look != info["candidate_id"]:
                raise RuntimeError(
                    f"adapter/candidate active mismatch: contract {look_id} "
                    f"candidate_id {info['candidate_id']} vs candidate "
                    f"active {s.pipeline.active_look}")
            lut_sha256, grid_size = rec.sha256, int(rec.size)
        generation = s.pipeline.generation_id - s.gen_offset
        digest = _canonical_digest({
            "look_id": look_id, "lut_sha256": lut_sha256,
            "grid_size": grid_size, "generation": generation})
        return {
            "session_id": session_id, "look_id": look_id,
            "lut_sha256": lut_sha256, "grid_size": grid_size,
            "generation": generation, "state_digest": digest,
            "expected_metadata": dict(s.expected_metadata),
            "known_look_ids": [BUILTIN] + list(s.alias_order),
        }

    def _snapshot(self, session_id: str, s: _Session, image_id: str) -> dict:
        st = self._state_fields(session_id, s)
        body = {
            "session_id": session_id, "image_id": image_id,
            "look_id": st["look_id"], "lut_sha256": st["lut_sha256"],
            "grid_size": st["grid_size"], "generation": st["generation"],
            "metadata": dict(s.expected_metadata),
        }
        digest = _canonical_digest(body)
        return {"snapshot_id": f"snap-{digest[:16]}",
                "snapshot_digest": digest, **body}

    def _metadata_check(self, s: _Session, metadata) -> dict | None:
        """None if metadata matches expected+active, else failure dict.
        (Adapter-side field comparison; candidate has no metadata API.)"""
        if not isinstance(metadata, dict):
            return _err("METADATA_MISMATCH", "metadata is not an object",
                        mismatched_fields=["camera_model", "firmware",
                                           "color_space", "bit_depth",
                                           "look_id", "lut_sha256"])
        active_sha = (None if s.contract_active == BUILTIN
                      else s.aliases[s.contract_active]["sha256"])
        expected = {**s.expected_metadata, "look_id": s.contract_active,
                    "lut_sha256": active_sha}
        mismatched = [f for f, v in expected.items()
                      if f not in metadata or metadata[f] != v]
        if mismatched:
            return _err("METADATA_MISMATCH",
                        f"metadata mismatch on {mismatched}",
                        mismatched_fields=mismatched)
        return None

    def _import_bytes(self, session_id, s, look_id, data: bytes,
                      declared_sha256, declared_grid) -> dict:
        """Contract precedence SS4 around the real candidate importer."""
        if len(data) == 0:
            return _err("PARTIAL_FILE", "empty LUT bytes")
        actual_sha = hashlib.sha256(data).hexdigest()
        if actual_sha != declared_sha256:
            return _err("HASH_MISMATCH",
                        f"declared sha256 {declared_sha256} != actual "
                        f"{actual_sha}")
        with tempfile.TemporaryDirectory(prefix="rc2_qa_lut_") as td:
            cube = Path(td) / "import.cube"
            cube.write_bytes(data)
            # 1) candidate validation only (no state change)
            try:
                rec = li.load_and_validate_custom_cube(cube)
            except Exception as exc:  # candidate validation error
                return _map_lut_error(exc)
            # 2) declared-grid check after candidate parse/value checks
            if int(rec.size) != declared_grid:
                return _err("GRID_MISMATCH",
                            f"declared grid {declared_grid} != candidate-"
                            f"parsed header grid {rec.size}")
            # 3) contract look_id binding (candidate ids are sha-derived)
            if look_id == BUILTIN:
                return _err("LOOK_ID_CONFLICT",
                            "builtin:none cannot be rebound to a LUT")
            existing = s.aliases.get(look_id)
            if existing is not None and existing["sha256"] != actual_sha:
                return _err("LOOK_ID_CONFLICT",
                            f"look_id {look_id!r} already bound to "
                            f"{existing['sha256']}, not {actual_sha}")
            # 4) real candidate import+activate (re-validates, atomic)
            try:
                rec2 = s.pipeline.import_custom_lut(cube)
            except Exception as exc:
                return _map_lut_error(exc)
        if rec2.sha256 != actual_sha or int(rec2.size) != declared_grid:
            return _err("INVALID_REQUEST",
                        f"candidate import record mismatch: {rec2}")
        if existing is None:
            s.aliases[look_id] = {"candidate_id": rec2.look_id,
                                  "sha256": rec2.sha256,
                                  "grid_size": int(rec2.size)}
            s.alias_order.append(look_id)
        s.contract_active = look_id
        st = self._state_fields(session_id, s)
        return {"ok": True, "look_id": st["look_id"],
                "lut_sha256": st["lut_sha256"],
                "grid_size": st["grid_size"],
                "generation": st["generation"],
                "state_digest": st["state_digest"]}

    # -- contract ---------------------------------------------------------
    def hello(self) -> dict:
        # Capabilities taken from the candidate's own declaration, not invented.
        caps = list(pkg.SIMULATOR_CAPABILITIES)
        return {
            "ok": True, "contract_version": "1.0.0",
            "adapter_name": "rc21-candidate-adapter",
            "adapter_version": "1.0.0",
            "candidate_id": f"HOANG_A7C_DEC29_PRODUCT_RC21 zip-sha256:{ZIP_SHA256}",
            "capabilities": caps,
            "candidate_simulator_version": pkg.SIMULATOR_VERSION,
            "candidate_modules_loaded": [
                "04_LCD_SIMULATOR.color_pipeline",
                "04_LCD_SIMULATOR.lut_importer",
                "04_LCD_SIMULATOR.simulator_state",
                "04_LCD_SIMULATOR.session_storage",
                "04_LCD_SIMULATOR.input_dispatch",
                "04_LCD_SIMULATOR.lcd_renderer"],
            "dependency_note": (
                "zip bundles app/ + tools/ (Option B), frozen/ external; "
                "adapter uses candidate tree only as repo_root, no mirror "
                "deps; app/core.py LF sha256 "
                f"{APP_CORE_ACTUAL_LF_SHA256} = candidate-pinned; "
                "DualLookSession/frozen looks unavailable without frozen/ "
                "(pipeline freeze_ok=False, stock fallback), stock/custom "
                "contract surface unaffected"),
        }

    def create_session(self, expected_metadata: dict) -> dict:
        if not isinstance(expected_metadata, dict) or any(
                k not in expected_metadata for k in
                ("camera_model", "firmware", "color_space", "bit_depth")):
            return _err("INVALID_REQUEST",
                        "expected_metadata missing required fields")
        session_id = f"sess-{uuid.uuid4().hex[:12]}"
        s = _Session(expected_metadata)
        self._sessions[session_id] = s
        return {"ok": True, **self._state_fields(session_id, s)}

    def close_session(self, session_id: str) -> dict:
        s = self._sessions.pop(session_id, None)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        try:
            s.pipeline.shutdown_pool()
        finally:
            del s
            gc.collect()
        return {"ok": True}

    def get_state(self, session_id: str) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        return {"ok": True, **self._state_fields(session_id, s)}

    def import_lut(self, session_id, look_id, data_b64, declared_sha256,
                   declared_grid) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        try:
            data = base64.b64decode(data_b64, validate=True)
        except Exception as exc:
            return _err("INVALID_REQUEST", f"bad base64: {exc}")
        return self._import_bytes(session_id, s, look_id, data,
                                  declared_sha256, declared_grid)

    def begin_import(self, session_id, look_id, declared_sha256,
                     declared_grid, total_bytes) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        if type(total_bytes) is not int or total_bytes < 0:
            return _err("INVALID_REQUEST", f"bad total_bytes {total_bytes!r}")
        import_id = f"imp-{uuid.uuid4().hex[:12]}"
        s.imports[import_id] = {
            "look_id": look_id, "declared_sha256": declared_sha256,
            "declared_grid": declared_grid, "total_bytes": total_bytes,
            "buf": bytearray(total_bytes), "filled": bytearray(total_bytes),
            "mutated": False}
        return {"ok": True, "import_id": import_id}

    def write_chunk(self, session_id, import_id, offset, data_b64) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        staged = s.imports.get(import_id)
        if staged is None:
            return _err("UNKNOWN_IMPORT", f"unknown import {import_id!r}")
        try:
            data = base64.b64decode(data_b64, validate=True)
        except Exception as exc:
            return _err("INVALID_REQUEST", f"bad base64: {exc}")
        if (type(offset) is not int or offset < 0
                or offset + len(data) > staged["total_bytes"]):
            return _err("IMPORT_OUT_OF_RANGE",
                        f"chunk [{offset},{offset + len(data)}) outside "
                        f"total_bytes {staged['total_bytes']}")
        for i, b in enumerate(data):
            pos = offset + i
            if staged["filled"][pos] and staged["buf"][pos] != b:
                staged["mutated"] = True
            staged["buf"][pos] = b
            staged["filled"][pos] = 1
        return {"ok": True, "import_id": import_id}

    def commit_import(self, session_id, import_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        staged = s.imports.pop(import_id, None)  # consumed either way
        if staged is None:
            return _err("UNKNOWN_IMPORT", f"unknown import {import_id!r}")
        if staged["mutated"]:
            return _err("SOURCE_MUTATED_DURING_READ",
                        "staged offset rewritten with different bytes")
        if not all(staged["filled"]):
            return _err("PARTIAL_FILE",
                        f"commit with {staged['filled'].count(0)} of "
                        f"{staged['total_bytes']} bytes missing")
        return self._import_bytes(session_id, s, staged["look_id"],
                                  bytes(staged["buf"]),
                                  staged["declared_sha256"],
                                  staged["declared_grid"])

    def abort_import(self, session_id, import_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        if s.imports.pop(import_id, None) is None:
            return _err("UNKNOWN_IMPORT", f"unknown import {import_id!r}")
        return {"ok": True}

    def switch_look(self, session_id, look_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        if look_id == BUILTIN:
            target = CANDIDATE_BUILTIN
        elif look_id in s.aliases:
            target = s.aliases[look_id]["candidate_id"]
        else:
            return _err("UNKNOWN_LOOK", f"unknown look {look_id!r}")
        try:
            s.pipeline.select_look(target)  # real candidate switch
        except ValueError as exc:
            return _err("UNKNOWN_LOOK", f"candidate select_look: {exc}")
        s.contract_active = look_id
        return {"ok": True, **self._state_fields(session_id, s)}

    def rollback_look(self, session_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        rolled, returned, code = s.pipeline.rollback_look_status()
        if not rolled:
            return _err("NO_PREVIOUS_LOOK",
                        f"candidate rollback_look_status: {code}")
        if returned == CANDIDATE_BUILTIN:
            s.contract_active = BUILTIN
        else:
            matches = [lid for lid in s.alias_order
                       if s.aliases[lid]["candidate_id"] == returned]
            if not matches:
                return _err("INVALID_REQUEST",
                            f"candidate rolled back to unmapped look "
                            f"{returned!r}")
            s.contract_active = matches[-1]
        return {"ok": True, **self._state_fields(session_id, s)}

    def capture_snapshot(self, session_id, image_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        return {"ok": True,
                "snapshot": self._snapshot(session_id, s, image_id)}

    def begin_processing(self, session_id, image_id, image_sha256,
                         metadata) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        bad = self._metadata_check(s, metadata)
        if bad is not None:
            return bad
        job_id = f"job-{uuid.uuid4().hex[:12]}"
        snap = self._snapshot(session_id, s, image_id)
        # Freeze candidate look+params (candidate CaptureSnapshot semantics:
        # render_for_capture is locked to the shutter-press look/params).
        cand_look = s.pipeline.active_look
        s.jobs[job_id] = {
            "image_id": image_id, "image_sha256": image_sha256,
            "snapshot": snap, "candidate_look": cand_look,
            "params": s.pipeline.get_params(cand_look)}
        return {"ok": True, "job_id": job_id, "snapshot": snap}

    def finish_processing(self, session_id, job_id, image_id,
                          image_sha256) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        job = s.jobs.get(job_id)
        if job is None:
            return _err("UNKNOWN_JOB",
                        f"job {job_id!r} not in this session")
        if image_id != job["image_id"] or image_sha256 != job["image_sha256"]:
            return _err("WRONG_IMAGE",
                        "image id/hash does not match begin_processing "
                        "(job not consumed)")
        # Prove the frozen candidate look still renders via the candidate's
        # capture path (locked look/params), regardless of later switches.
        probe = np.zeros((1, 1, 3), dtype=np.uint8)
        _out, ok, err = s.pipeline.render_for_capture(
            probe, look_id=job["candidate_look"], params=job["params"])
        if not ok:
            return _err("INVALID_REQUEST",
                        f"candidate render_for_capture frozen look failed: "
                        f"{err}")
        del s.jobs[job_id]
        return {"ok": True, "job_id": job_id, "snapshot": job["snapshot"]}

    def render(self, session_id, surface, image_id, pixels,
               metadata) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        if surface not in ("liveview", "jpeg"):
            return _err("INVALID_REQUEST", f"unknown surface {surface!r}")
        bad = self._metadata_check(s, metadata)
        if bad is not None:
            return bad
        if (not isinstance(pixels, list) or not pixels or any(
                not isinstance(px, list) or len(px) != 3 or any(
                    type(c) is not int or not 0 <= c <= 255 for c in px)
                for px in pixels)):
            return _err("INVALID_REQUEST", "pixels must be [[r,g,b],...] "
                                           "ints 0-255")
        snap = self._snapshot(session_id, s, image_id)
        arr = np.array([pixels], dtype=np.uint8)  # (1, N, 3)
        cand_look = s.pipeline.active_look
        params = s.pipeline.get_params(cand_look)
        if surface == "liveview":
            out = s.pipeline.render_snapshot(
                arr, look_id=cand_look, params=params,
                expected_generation=s.pipeline.generation_id)
            if not out.accepted or out.pixels_u8 is None:
                return _err("INVALID_REQUEST",
                            f"candidate render_snapshot rejected: "
                            f"{out.reason} {out.error_message}")
            rendered = out.pixels_u8
        else:
            rendered, ok, err = s.pipeline.render_for_capture(
                arr, look_id=cand_look, params=params)
            if not ok:
                return _err("INVALID_REQUEST",
                            f"candidate render_for_capture failed: {err}")
        out_pixels = [[int(c) for c in px]
                      for px in rendered.reshape(-1, 3).tolist()]
        return {
            "ok": True, "surface": surface, "pixels": out_pixels,
            "output_sha256": hashlib.sha256(json.dumps(
                out_pixels, separators=(",", ":")).encode()).hexdigest(),
            "snapshot": snap}

    def validate_metadata(self, session_id, metadata) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        bad = self._metadata_check(s, metadata)
        return bad if bad is not None else {"ok": True}

    def export_state(self, session_id) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")
        cand = s.pipeline.export_state_blob_b64(session_id=session_id)
        if not cand.get("ok"):
            return _err("INVALID_REQUEST",
                        f"candidate export_state_blob_b64 failed: {cand}")
        st = self._state_fields(session_id, s)
        envelope = {
            "qa_envelope_version": 1,
            "candidate_blob_b64": cand["state_blob_b64"],
            "candidate_state_digest": cand["state_digest"],
            "aliases": {lid: dict(info) for lid, info in s.aliases.items()},
            "alias_order": list(s.alias_order),
            "contract_active": s.contract_active,
            "gen_offset": s.gen_offset,
            "contract_state_digest": st["state_digest"],
        }
        envelope["checksum"] = _canonical_digest(envelope)
        blob = json.dumps(envelope, sort_keys=True,
                          separators=(",", ":")).encode("utf-8")
        return {"ok": True,
                "state_blob_b64": base64.b64encode(blob).decode("ascii"),
                "state_digest": st["state_digest"],
                "candidate_state_digest": cand["state_digest"]}

    def restore_state(self, session_id, state_blob_b64) -> dict:
        s = self._sess(session_id)
        if s is None:
            return _err("UNKNOWN_SESSION", f"unknown session {session_id!r}")

        def corrupt(msg):
            # State-preserved failure: nothing above the candidate call
            # mutates the session, and candidate restore is atomic.
            return {**_err("STATE_CORRUPT", msg),
                    "state_digest":
                        self._state_fields(session_id, s)["state_digest"]}

        try:
            raw = base64.b64decode(state_blob_b64, validate=True)
            envelope = json.loads(raw.decode("utf-8"))
            if not isinstance(envelope, dict):
                raise ValueError("envelope not an object")
            checksum = envelope.pop("checksum")
            if checksum != _canonical_digest(envelope):
                raise ValueError("envelope checksum mismatch")
            if envelope["qa_envelope_version"] != 1:
                raise ValueError("envelope version")
            cand_blob = envelope["candidate_blob_b64"]
            aliases = envelope["aliases"]
            alias_order = envelope["alias_order"]
            contract_active = envelope["contract_active"]
            gen_offset = envelope["gen_offset"]
            if (not isinstance(aliases, dict)
                    or not isinstance(alias_order, list)
                    or set(alias_order) != set(aliases)
                    or type(gen_offset) is not int
                    or (contract_active != BUILTIN
                        and contract_active not in aliases)):
                raise ValueError("envelope alias/active/offset inconsistent")
            # Validate alias map against candidate payload BEFORE mutating:
            # every alias must name a custom LUT in the candidate blob with
            # matching sha/grid, and active/history must map back.
            cand_payload = json.loads(base64.b64decode(
                cand_blob, validate=True).decode("utf-8"))
            custom = cand_payload["lut_provenance"]["custom_luts"]
            for lid, info in aliases.items():
                entry = custom.get(info["candidate_id"])
                if (entry is None or entry.get("sha256") != info["sha256"]
                        or int(entry.get("size")) != int(info["grid_size"])):
                    raise ValueError(f"alias {lid!r} not in candidate blob")
            cand_active = cand_payload["look_identity"]["active_look"]
            expected_cand_active = (
                CANDIDATE_BUILTIN if contract_active == BUILTIN
                else aliases[contract_active]["candidate_id"])
            if cand_active != expected_cand_active:
                raise ValueError("candidate active != envelope active")
            known_cand = {CANDIDATE_BUILTIN} | {
                i["candidate_id"] for i in aliases.values()}
            for h in cand_payload["look_identity"]["look_history"]:
                if h not in known_cand:
                    raise ValueError(f"history look {h!r} unmapped")
        except Exception as exc:
            return corrupt(f"state blob corrupt: {exc}")
        # Real candidate restore (validates integrity, atomic on error).
        res = s.pipeline.restore_state_blob_b64(cand_blob)
        if not res.get("ok"):
            return corrupt(
                f"candidate restore_state_blob_b64: "
                f"{res.get('error_code')}: {res.get('message')}")
        # Adopt contract translation state only after candidate success.
        s.aliases = {lid: dict(info) for lid, info in aliases.items()}
        s.alias_order = list(alias_order)
        s.contract_active = contract_active
        s.gen_offset = gen_offset
        s.jobs.clear()
        s.imports.clear()
        st = self._state_fields(session_id, s)
        if st["state_digest"] != envelope["contract_state_digest"]:
            return _err("INVALID_REQUEST",
                        "restored contract digest != exported digest: "
                        f"{st['state_digest']} vs "
                        f"{envelope['contract_state_digest']}")
        return {"ok": True, **st}

    def resource_stats(self, session_id=None) -> dict:
        if session_id is not None and self._sess(session_id) is None:
            return _err("UNKNOWN_SESSION",
                        f"unknown session {session_id!r}")
        rss = 0
        try:
            for line in Path("/proc/self/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    rss = int(line.split()[1]) * 1024
                    break
        except OSError:
            rss = 0
        try:
            handles = len(os.listdir("/proc/self/fd"))
        except OSError:
            handles = 0
        return {"ok": True, "allocated_bytes": rss,
                "open_handles": handles, "sessions": len(self._sessions)}

    def close(self) -> None:
        for sid in list(self._sessions):
            self.close_session(sid)
