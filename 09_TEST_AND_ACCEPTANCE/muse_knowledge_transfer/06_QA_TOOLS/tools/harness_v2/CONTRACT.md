# Black-box adapter contract — HOANG A7C independent QA (Dec 29), harness_v2 hardened

Contract version **1.0.0**. Stdlib-only harness; the candidate side may be any
language behind the CLI transport. Copied from the v1 harness in
`HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/harness/` and hardened (see §8); written
without candidate source and edits no Anti source, S8, LUT or XMP. No RC1
candidate adapter was supplied to the harness_v2 task. **Candidate acceptance:
BLOCKED / NOT_RUN (executed 0/35). Nothing in this harness is a candidate
PASS; harness self-test PASS is a separate verdict.**

## 1. Transports (identical semantics)

- **Python protocol**: object implementing `harness_v2.adapter.ProductAdapter`
  (duck-typed). Every method returns a JSON-serialisable `dict`.
- **CLI JSON-lines**: subprocess; stdin one JSON object per line
  `{"method": <name>, "params": {...}}`; stdout exactly one JSON object per
  line (the return dict). Strict JSON only — `NaN`/`Infinity` tokens in a
  response are a contract violation (client raises). Diagnostics go to stderr.
  Client: `harness_v2.adapter.CliAdapter(command, cwd=..., timeout_s=...)`.

## 2. Return convention (fail-closed)

- Success: `{"ok": true, ...}`. Failure: `{"ok": false, "error_code": <code>,
  "message": <str>, ...}`. Product errors are returned, never raised/thrown
  across the transport.
- **State preservation**: on any failure the session's `state_digest`
  (canonical SHA-256 of `{look_id, lut_sha256, grid_size, generation}`),
  active Look and generation are unchanged, unless a method says otherwise.
  Two missing/invalid values are never a match; missing metadata fields are
  mismatches, not assumed values.

## 3. State model

- A **session** (`create_session(expected_metadata)`) starts on builtin Look
  `builtin:none` (`lut_sha256=null`, `grid_size=null`, `generation=0`) with
  empty rollback history. `expected_metadata` =
  `{camera_model, firmware, color_space, bit_depth}` is fixed for the session.
- **Import** registers a `look_id` bound to one LUT hash and activates it,
  pushing the previous Look onto history and bumping `generation`.
  Re-importing the same `look_id` + same bytes is idempotent (no generation
  bump if already active); same `look_id` + different bytes →
  `LOOK_ID_CONFLICT`. Required grid support: **17, 32, 33, 65** (extra sizes
  in 2..65 may also be accepted; <2 or >65 must be rejected).
- **Switch** (`switch_look`) activates a known Look (history push, generation
  bump); unknown → `UNKNOWN_LOOK`.
- **Rollback** pops history: A→B→C rolls back to B, then A, then builtin,
  then `NO_PREVIOUS_LOOK`. Generation still bumps (it is monotonic).
- **Snapshot** (`capture_snapshot`, also embedded in processing/render
  results): `{snapshot_id, snapshot_digest, session_id, image_id, look_id,
  lut_sha256, grid_size, generation, metadata}` — every field from the same
  generation, captured atomically. Same state + image ⇒ same digest.
- **Processing job**: `begin_processing` freezes a snapshot for
  `(image_id, image_sha256)`; switching Look mid-processing must not leak
  into the job. `finish_processing` returns the begin snapshot. Wrong image
  id or hash → `WRONG_IMAGE` and the job is **not** consumed. A job id from
  another session → `UNKNOWN_JOB` (jobs are session-scoped, no leakage).
- **Render** (offline): `render(surface="liveview"|"jpeg", image_id, pixels,
  metadata)`, pixels = small `[[r,g,b],...]` ints 0–255, returns output
  pixels, `output_sha256`, and the snapshot used. **LiveView/JPEG sync**:
  same snapshot + input on both surfaces ⇒ identical output; after a Look
  switch both surfaces move to the new generation together; a stale snapshot
  is detectable by digest/generation comparison.
- **Metadata**: `validate_metadata` (and implicitly `begin_processing` /
  `render`) compares `{camera_model, firmware, color_space, bit_depth,
  look_id, lut_sha256}` against expected metadata + active state. Any
  mismatch or missing field → `METADATA_MISMATCH` with `mismatched_fields`.
- **Recovery**: `export_state` → opaque `state_blob_b64` + `state_digest`;
  `restore_state` into any session reproduces that digest exactly (including
  history). Truncated/flipped/garbage/empty blob → `STATE_CORRUPT`, current
  state preserved.
- **Resources**: `resource_stats(session_id?)` → `{allocated_bytes,
  open_handles, sessions}` (global when no session). A real candidate adapter
  must back this with real allocator/RSS/handle sampling; the harness checks
  cycles return to baseline within `max(1 MiB, 10%)` and handles do not grow.

## 4. LUT import validation precedence

Single-shot `import_lut(session, look_id, data_b64, declared_sha256,
declared_grid)` and two-phase `begin_import` / `write_chunk` /
`commit_import` / `abort_import` share validation. Order is contractual so
error codes are deterministic:

1. Unknown session → `UNKNOWN_SESSION`.
2. Two-phase only: staged offset rewritten with **different** bytes →
   `SOURCE_MUTATED_DURING_READ` at commit (identical rewrite is idempotent);
   chunk outside declared `total_bytes` → `IMPORT_OUT_OF_RANGE` at write;
   commit with bytes missing → `PARTIAL_FILE`. Import handle is consumed by
   commit either way.
3. Empty bytes → `PARTIAL_FILE`. SHA-256 of received bytes ≠ declared →
   `HASH_MISMATCH` (covers source mutated between hashing and reading).
4. Parse `.cube`: missing/bad `LUT_3D_SIZE`, data before header, wrong column
   count, non-numeric token, row count ≠ grid³ → `MALFORMED_LUT`; grid
   outside 2..65 → `GRID_SIZE_UNSUPPORTED` (checked at header, before rows).
5. Per value, in row order: NaN/±Inf → `NON_FINITE_VALUE`; outside [0,1] →
   `VALUE_OUT_OF_RANGE`. (Per-row checks precede the row-count check, so a
   NaN in a truncated file reports `NON_FINITE_VALUE`.)
6. Header grid ≠ declared grid → `GRID_MISMATCH`.
7. `look_id` already bound to a different LUT → `LOOK_ID_CONFLICT`.

Every failure above preserves state (§2). A wrapper for a candidate that only
exposes file-path import must translate: hash the file, stage its bytes
through this contract (or emulate the two-phase semantics), and map candidate
errors onto these codes — never invent a success.

## 5. Error codes (closed set, v1.0.0)

`MALFORMED_LUT, NON_FINITE_VALUE, VALUE_OUT_OF_RANGE, GRID_SIZE_UNSUPPORTED,
GRID_MISMATCH, HASH_MISMATCH, SOURCE_MUTATED_DURING_READ, PARTIAL_FILE,
IMPORT_OUT_OF_RANGE, UNKNOWN_SESSION, UNKNOWN_LOOK, UNKNOWN_JOB,
UNKNOWN_IMPORT, LOOK_ID_CONFLICT, NO_PREVIOUS_LOOK, WRONG_IMAGE,
METADATA_MISMATCH, STATE_CORRUPT, INVALID_REQUEST`

## 6. Coverage map (case → requirement)

| Requirement | Cases |
|---|---|
| LUT import 17/32/33/65 | LUT-VALID-17/32/33/65 |
| Malformed LUT | LUT-MALFORMED-TOKEN/COLUMNS/HEADER/EXTRA/SHORT |
| NaN/Inf | LUT-NAN, LUT-INF, LUT-NEG-INF (+ LUT-OUT-OF-RANGE) |
| Mutate-during-read | LUT-MUTATE-DURING-READ (+ LUT-HASH-MISMATCH) |
| Hash/grid mismatch | LUT-HASH-MISMATCH, LUT-GRID-MISMATCH, LUT-GRID-UNSUPPORTED-66/1 |
| Failed import preserves old state | LUT-FAILED-PRESERVES + every negative import case |
| Rollback Look | LOOK-ROLLBACK |
| Switch Look during processing | LOOK-SWITCH-DURING-PROCESSING (+ LOOK-SWITCH) |
| Capture snapshot consistency | SNAPSHOT-CONSISTENCY |
| Cross-session wrong image | CROSS-SESSION-WRONG-IMAGE |
| State recovery | STATE-RECOVERY, STATE-RECOVERY-CORRUPT |
| Partial file | LUT-PARTIAL-TRUNCATED/EMPTY/TWO-PHASE |
| RAM cycles | RAM-CYCLES |
| Metadata mismatch | METADATA-MISMATCH |
| LiveView–JPEG offline sync | LIVEVIEW-JPEG-SYNC |
| Contract basics | HELLO-01, SESSION-UNKNOWN, LUT-LOOK-ID-CONFLICT |

Oracle per case: `expected_results.json`. Fixtures: `fixtures.py` +
`fixtures/manifest.json` (deterministic generation, pinned SHA-256).

## 7. Plugging in a real candidate (when it exists)

1. Write a thin adapter (Python object or CLI subprocess) mapping product
   operations onto §3–§4. It must report the real `candidate_id` in `hello`.
2. Run `harness_v2.runner.run_cases(factory)` with that factory; label results
   with the candidate id/artifact hash. Only then may candidate rows leave
   BLOCKED. The reference mock must never be substituted for the candidate.
3. Known limits of this harness: render checks use tiny pixel lists (sync and
   Look application, not colour accuracy); `resource_stats` is adapter-reported
   (pair with external RSS sampling for a real RAM claim); no camera, Adobe,
   firmware or on-device behaviour is exercised — VM/offline only.

## 8. harness_v2 hardening (fail-closed, on top of §§1–7)

- **No optimisable checks.** Every oracle check is an explicit
  `checks.check()` / `require_ok()` / `require_fail()` / `require_fields()`
  call raising `CheckFailure` (AST scan: zero assert statements in
  `harness_v2/*.py`). The runner and self-test additionally **refuse to
  run under `python -O` / `PYTHONOPTIMIZE`** (`__debug__` False or
  optimize flag set): BLOCKED, nonzero exit, `results.json` untouched.
- **Validating proxy.** `run_cases` wraps every adapter in
  `ValidatingAdapter`: required methods must exist; `hello` must report
  contract `1.0.0` and all required capabilities (`lut_import`,
  `two_phase_import`, `rollback`, `snapshot`, `processing_jobs`,
  `render_liveview_jpeg`, `state_recovery`, `resource_stats`); every
  response must carry its required fields with sane types (missing field
  = failure, never assumed); `state_digest` must equal the canonical
  digest of the reported state fields; snapshot fields/metadata must
  match current state; `render` `output_sha256` is defined as SHA-256 of
  the canonical JSON pixel list (`separators=(",", ":")`) and must match
  the returned pixels; `import_lut` must echo the hash/grid/look of the
  actual input bytes (fixed-fixture returns fail).
- **Side-effect verification.** After a successful import/commit/switch/
  rollback/restore the proxy re-reads `get_state` and requires it to
  match the claimed look/hash/grid/generation/digest; after
  `close_session` the session must be unreadable. Returning `ok`
  without executing fails.
- **CLI transport.** Per-call `timeout_s` is enforced (child killed,
  `TransportTimeout`); process crash/EOF is `TransportCrash`; malformed
  JSON, `NaN`/`Infinity`, non-object responses, non-bool `ok`, unknown
  `error_code` or missing `message` are `TransportError`. None of these
  can PASS or hang the harness.
- **Executed-count gate.** Results record `executed` per case;
  `acceptance_gate` returns PASS only when executed == expected > 0 with
  no missing/duplicate/extra case ids and every case PASS. Zero or
  subset runs are BLOCKED/NOT_RUN, never PASS.
- **Stale-result envelope.** `results.json` carries `run_id`, UTC
  start/finish, harness source SHA-256 and payload SHA-256;
  `envelope.verify_envelope` rejects missing fields, run-id mismatch,
  source-hash mismatch, payload tampering and results older than the
  caller's `max_age_s`.
- **Adversarial + mutation evidence.** `adversarial.py` (missing
  capability/method, success-no-execute, metadata-ok/data-wrong,
  fixed-fixture return, missing fields, CLI timeout/crash/malformed
  JSON, not-run, stale result, optimised mode) and `mutants.py`
  (meaningful reference-mock faults by functional group, killed/survived
  reported) run as part of the self-test; any undetected scenario or
  survived mutant makes the harness self-test FAIL.
- **Verdict separation.** `harness_selftest` (mock/adversarial/mutants)
  and `candidate_acceptance` are separate fields. Without an RC1
  adapter, candidate acceptance stays BLOCKED/NOT_RUN at 0/35 executed
  regardless of the self-test verdict.
