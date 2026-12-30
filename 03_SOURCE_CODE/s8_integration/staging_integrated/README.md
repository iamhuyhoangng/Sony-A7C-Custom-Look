# VM_STAGING_UNMERGED — S0 integrated staging (builder only)

**SIMULATOR_CONTRACT_PENDING_BODY_VERIFY · 0/18 body-verified · REAL CAMERA
NO-GO · `isp_sync_gate=0` · G1 BLOCKED / Phase 22E frozen unchanged.**
VM only. No laptop/camera/client/Yichen/validator/color/LUT changes.
Baselines in `~/workspace/a7c-master/{g1_candidate,capture_ram_jpeg,
lcd_touch,critic,qa}` are immutable (SHA-256 recorded before/after in
`~/workspace/a7c-s0s3/BASELINE_BEFORE.txt` / `BASELINE_AFTER.txt`).
This tree is staging for independent QA/critic — builder does not QA itself.

## Modules

| File | Origin | S0 change |
|---|---|---|
| `shot_store.py` | G1 candidate | HIGH closures below |
| `capture_candidate.py` | capture candidate | G2 HIGH closures; render math unchanged, bit-exact |
| `input_dispatch.py` | LCD candidate | explicit `pointer_id` palm guard, closed region suffixes |
| `playback.py` | new | G4 playback/zoom/protect/delete over ShotStore, generation-bound regions, modal-flip swallow |
| `integrated.py` | new | G2 chunked render (S1 default 32 rows) → SafeExporter → G1 store → G4 playback |
| `perf_s1.py` + `perf_s1/` | S1 builder | 24MP profile/sweep/pipeline/matrix/soak/contention harness, logs + results JSON (synthetic, real frozen LUTs read-only) |
| `tests/` | new + adapted old | critic regression (11), staging HIGH, critic_s0 patch round1 (9) + round2 (15), old G1/capture/LCD adapted |

Legacy `session_storage.py` / renderer / color pipeline are **not** carried
into staging (no duplicate unsafe storage path; color/LUT locked).

## HIGH closures

### G1 (`shot_store.py`)
- `allow_nan=False` on every encode; JSON-only meta rejected pre-serialise:
  non-str dict keys (int/bool/None/float — no silent collapse), tuples,
  NaN/Inf, sets/bytes/objects → typed `Conflict` codes
  (`META_NON_STR_KEY`, `META_NOT_SERIALIZABLE`), id/version reusable.
- Caps before staging / deep parse / version allocation, all early-stop:
  manifest bytes ≤ **2 MiB** (write + read; read caps by `lstat` then a
  structural prescan before `json.loads`), meta depth ≤ **64**, breadth
  ≤ **10000** (per-container `len()` checked before pushing children and
  total expanded nodes budgeted before pushing, so the validator stack
  itself is bounded; 2M-element list rejects from `len()` alone).
  `set_protect` is strict-bool (no coercion) and re-validates meta.
- `versions` precheck: must be absent or a real non-symlink directory,
  checked before staging and rechecked before commit; typed
  `VERSIONS_NOT_DIR` / `VERSION_APPEARED`. Post-staging failure quarantines
  staged bytes by rename under a unique non-burning name, pointer untouched
  (invalid-pointer quarantine deferred until after version commit), so
  retry after `recover()` + plant removal succeeds (critic G1c).
- Zero-unlink atomic: no `unlink/remove/rmtree` calls in any staging module
  (AST-tested); delete = rename to trash, failures = rename to quarantine.

### G2 (`capture_candidate.py` SafeExporter)
- Index commit serialised across threads **and processes** by `flock` on
  `.session_index.lock` with timeout (default 10 s); timeout is fail-closed
  typed `ExportLockTimeout`, nothing committed. JPEG encode is outside the
  lock; lock hold is read/recover → duplicate check → link → index replace.
- Record rejected pre-encode if not strict JSON (NaN/Inf/non-str keys/
  tuples/depth/breadth); all encodes `allow_nan=False`.
- Strict index schema (exact keys, int `schema_version`/`next_seq`, unique
  valid shot_ids, finite numbers, no duplicate JSON keys, stat+prescan
  caps before parse). Corrupt/truncated/missing-with-captures index:
  quarantined by rename + rebuilt from complete jpeg+meta pairs only
  (S2 patch1: incomplete orphans quarantined unique, never indexed;
  seq floored from disk) with structured recovery
  report (`ExportResult.recovery`, `recover_index()`); no crash, no silent
  seq reset, no overwrite. Symlinked export/captures/quarantine dirs refused.
- Rollback/tmp disposal is rename-to-quarantine (zero unlink), so rollback
  can never delete a file someone else replaced. Tradeoff: quarantine
  accumulates tmp/rollback hardlinks; cleanup is an owner decision.
- Verified with real subprocesses: 4 processes × 3 shots same store
  (12/12 indexed, 0 lost/harm/overwrite) and same-shot race (exactly one
  winner, loser `DuplicateShot`).

### G4 (`input_dispatch.py` + `playback.py`)
- Modal-flip pointer swallow: hit regions are generation-bound; every
  mutation (modal flip by key, protect, zoom, shot change, delete) bumps
  the generation. A gesture dispatches only if generation/modal/shot/
  protect/protect_epoch are identical at render, pointer-down and pointer-up — otherwise
  swallowed whole; confirm requires a fresh down-up on freshly rendered
  regions. Actions are identity-dispatched (`pb_open_trash` can never
  confirm; `trash_confirm_delete` only inside the modal).
- Region suffixes fail-closed against closed sets (`select_look:` ∈
  {stock, clear_v5, fl_v5}, `select_param:` 0–5, `param_bar:` {0},
  `calib_select:` 0–2, `settings_row:` 0–4, `toggle_touch:` 4 toggles).
- Explicit `pointer_id` palm guard (required keyword): every active pointer
  tracked; any second distinct pointer cancels; cancelled until **all**
  pointers release; still-down re-press is a duplicate, never a new tap.
- Label `SIMULATOR_CONTRACT_PENDING_BODY_VERIFY` in every module.

### Integrated flow
`IntegratedSession.capture`: chunked `render_chunked` (S1 default 32 rows, accepted set {32, 64, 128, 256}; injected LUT/tone
callables, candidate math unchanged) → `SafeExporter.export` →
`ShotStore.capture` (same JPEG bytes, sha-verified) → `PlaybackController`
playback/zoom (1:1 crop box)/protect/delete. Exporter and store are two
stores: everything deterministic is prevalidated before export (patch
round 1 above); if a store commit still failed after export (race/plant),
bytes are preserved and `adopt_exported()` recovers explicitly.
No cross-store atomicity is claimed.

## Tests (builder-run; logs in `~/workspace/a7c-s0s3/logs/`)

`./run_tests.sh` runs everything and writes logs. Suites: critic regression
11 (V1/V2 pin the validator-locked residual + staging exclusion — validator
is **not** fixed or integrated), staging-new HIGH/integrated, old capture
adapted (synthetic per-pixel fake cube/tone; corrupt-index case adapted to
quarantine+recovery contract), old LCD adverse adapted (explicit
pointer_id; playback equivalents), old G1 suites (test48, JSON fuzz,
candidate-new 9, probes 74, probes 36 — R27/R33 adapted to the S0
JSON-only/strict-bool contract, N05 breadth code `META_TOO_BROAD`,
exact-cap cases now at 2 MiB via imported `_MAX_JSON`; `CUBE_cut_staging_quarantine_pointer_intact` and probes Q44/Q47 adapted: retry after recover now succeeds per no-burn contract).

## S0 patch round 1 (critic_s0: 10 HIGH probes / 7 clusters)

Builder patch after adversarial critic (`../critic_s0/CRITIC_S0_REPORT.md`).
Critic probes after patch: **0 HIGH VULN** (6 HIGH PASS, 5 HIGH typed
fail-closed rejections the probe harness records as ERROR: subclass
meta/record, symlinked subdir/cube-parent, >2 MiB record), 11 MED PASS,
1 MED VULN residual (below), LOW PASS/OBSERVE/fail-closed. Locks
unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`.

1. **Exact-type validation** (G1 meta + exporter record): `type(x) is
   dict/list/str/int/float/bool` only; subclass `__len__`/`items()`
   lies rejected pre-staging, id reusable. Huge ints typed-capped.
2. **Symlink refusal** (G1): root + all subdirs must be real dirs at
   init and rechecked before mutating ops; `cubes/<id>`/`versions`
   symlinked parent refused in adopt/current/rollback/import.
   `recover()` still never raises: symlinked/missing/non-dir paths are
   recorded in `last_recovery_errors`, nothing swept through them.
3. **ShotStore flock** (`.store.lock`, inode-verified, timeout typed
   `STORE_LOCK_TIMEOUT`, same-thread nesting `STORE_BUSY`): short
   commit critical sections with revalidation inside -- delete
   re-reads protect under lock (protect-vs-delete race closed),
   capture commit rechecks case-insensitive existence (case-variant
   race: one wins, loser typed Conflict), cube pointer `previous`
   recomputed from disk under lock (parallel imports chain, no
   orphan), set_protect read->tmp->replace under lock (nested delete
   refused False). Dest-planted capture now quarantines staged bytes
   immediately instead of leaving them in staging.
4. **Exporter cap accounting**: user record depth<=64 / breadth<=10000
   preserved exactly; committed form (+6 fields, index +2 depth) is
   what read-side caps account for, so exact-cap records read back
   (`recover action=none`). New committed-meta byte cap **2 MiB**
   (aligns G1 manifest); index bytes/prescan checked before commit --
   the exporter never writes an index its own reader would quarantine.
   Case-duplicate shot_ids and `next_seq`>999,999,999 are corrupt.
5. **Scan RAM**: meta `lstat`-capped at 2 MiB before any read, bounded
   `O_NOFOLLOW` read, duplicate-key strict (384 MiB planted meta:
   recovery RSS ~43-80 MiB, was 411-426 MiB).
6. **Integrated prevalidation**: shot_id (both contracts incl.
   reserved), display_name, look_id and the exact store manifest
   (record + 5 integrated fields, depth/breadth/bytes) validated
   before exporter commit; invalid input commits nothing, retry works.
7. **Integrated protect/delete both stores**: protect moves exporter
   copy `captures/` -> `protected/` (meta+index mirrored) plus store
   flag; delete quarantines exporter copy, drops its index record,
   and trashes the store copy. Protected in either store blocks delete.

MED/LOW also closed: exporter `lock_timeout_s` NaN/Inf/negative refused
(and revalidated on acquire), flock split-brain (lock inode + index
snapshot verified mid-commit, commit retries against fresh index),
valid-index corrupt/missing/mismatched meta reported as
`report_corrupt_meta` (index record preserved), record deep-snapshot
(no meta/index divergence), cancel at `index_commit` honoured with
rollback, lock-path symlink typed `CorruptIndex`; G4 `key_protect`
modal-gated, stale playback refreshes instead of `TypeError`, confirm
delete `Conflict` -> banner/modal-kept, `zoom_crop_box` exact-int
dimension validation, invalid second pointer cancels the gesture,
float touch coords rejected; `adopt_exported` strict (index record +
regular non-symlink jpeg/meta, meta==index, width/height/sha carried);
exact-cap `protect=true` manifest unprotectable fixed via compact
re-encode fallback in `set_protect` only.

Residual MED (owner decision, not silently changed): dest-planted
capture still burns the shot_id via `quarantine/<shot_id>` after plant
removal + recover (bytes preserved; cube versions are no-burn, shots
have been burn-on-quarantine by contract, old probes R20/Q40 pin it).
Stage-left half is fixed. Changing to no-burn needs owner sign-off.

## S0 patch round 2 (critic_rerun: 2 new HIGH + feasible MED)

Builder patch after critic rerun (`../critic_rerun/CRITIC_RERUN_REPORT.md`).
Locks unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`.

1. **Integrated common ordering/lock (HIGH delete-vs-protect)**: one
   flock (`.integrated.lock`, realpath pair key) serialises
   protect/delete/capture-commit/adopt across threads/processes;
   same-thread nesting is refused busy (`False` for protect/delete)
   instead of interleaving. Inside the lock, protect stays
   exporter-first with revert; delete prechecks exporter
   protect/corruption (nothing moved on refusal), trashes the store
   copy first, then quarantines the exporter copy, restoring the
   store copy from trash if the exporter half fails. Delete is
   idempotent for an already-deleted shot; `NotFound` only when it
   never existed in either store. Reserved record keys
   (`protect`/`protect_epoch`/`shot_id`/rel/width/height) are stripped from store
   meta so the two stores cannot diverge.
2. **`next_seq` cap (HIGH self-corruption)**: index commits are
   full-schema-validated pre-commit (`_validate_index_schema`, incl.
   `next_seq` ≤ 999,999,999), not just bytes/prescan. Seq allocation,
   scan floor, complete-pair merge and `next_seq_floor` clamp at the cap:
   `SIM_999999999_x` exports, `next_seq` stays 999,999,999 (sequence
   exhausted; duplicate checks still guard reuse), recovery is
   `none`, no quarantine loop.
3. **Lock timeout MEDs**: ShotStore revalidates `lock_timeout_s` on
   acquire (mutated NaN → typed `STORE_LOCK_TIMEOUT`, no hang, same
   as exporter); capture/import stage is quarantined under a unique
   non-burning name on lock failure (retry succeeds, bytes kept);
   nesting key is `realpath` (alias `st/../st` → `STORE_BUSY`→False,
   not a full timeout). Integrated lock timeout is likewise
   revalidated.
4. **Modal crash / snapshot MEDs**: trash modal binds displayed
   shot_id + protect state + protect_epoch (S2 patch1 ABA); an
   external protect change mid-modal
   refuses the first confirm, refreshes the banner, and requires a
   fresh confirm. Confirm/protect catch every store/exporter
   exception → banner, modal kept, shot kept (e.g. symlinked
   `protected/` → `DELETE FAILED - SHOT KEPT`, no UI crash).
5. **Surrogate MED**: lone surrogates in record/meta keys, values,
   `display_name` and `look_id` are typed-rejected in exporter,
   ShotStore and integrated prevalidation alike (no untyped
   `UnicodeEncodeError`, no orphan, id reusable).
6. **Lock-inode MEDs (hostile writer, feasible subset)**: store
   delete/capture verify the lock inode after the commit rename and
   roll back on replacement; exporter set_protected/delete/recover/
   export reconcile the index after a replaced-lock stale overwrite
   (concurrent shot merged back, `recover=none`); export recognises
   its own orphan-merged record instead of quarantining indexed
   files into `DuplicateShot`. Exact-cap exporter meta is
   protectable via compact-encoding fallback; `quality`/
   `subsampling`/JPEG dimensions and mutated `zoom_center` are
   typed/fail-closed.

Still residual: dest-planted shot_id burn (owner decision, above);
index prescan capacity ceiling (~99 breadth-10000 shots, typed
refusal, no corruption); protect revert-failure half-state remains
fail-safe (delete blocked, shot kept); modal physical-key/slop
semantics unchanged (OBSERVE). Direct store/exporter mutation
bypassing the integrated lock during an integrated operation is
outside the ordering contract (ordering inside the lock is chosen
to fail safe for the common bypass interleavings, but no cross-store
atomicity is claimed against a hostile local writer).

## Residuals (not claimed)

- Validator V1/V2 and all validator HIGHs: locked, unchanged, not integrated.
- RAM/24MP/LUT equivalence: re-measured in S1 (below) on synthetic
  6000x4000 with real frozen LUTs; still simulator-only, no body verify.
- Renderer/session_storage/full 9-screen sim: not carried into staging;
  G4 contract is the playback surface only. Toggle→surface mapping remains
  a simulator design decision pending body verify.
- Crash/power-loss atomicity, FAT/exFAT, TOCTOU vs hostile local writer,
  EXIF thumbnail/metadata equivalence, cancel during JPEG encode: unchanged
  candidate residuals.
- Quarantine growth from zero-unlink tmp/rollback disposal needs an owner
  cleanup policy before any real use.
- Depth 64 / breadth 10000 / 2 MiB are new API contracts for owner/QA confirm.
- Dest-planted shot_id burn (above) awaits owner decision; quarantine
  growth now also includes deleted exporter copies (zero-unlink).

## S1 builder — 24MP perf (no color change)

Harness `perf_s1.py`, logs/results in `perf_s1/` (`S1_REPORT.md` there is
the full builder report). Synthetic 6000x4000 fixture (same construction
as P1), real frozen CLEAR/FL LUTs + baseline tone callable read-only.
Profile (CLEAR 75, before): wall 14.532 s = render 14.040 + exporter
0.381 + store 0.085 + playback 0.014 + other 0.012; histogram 0.144 s.
Chunk sweep render-only (median of 2, peak RSS): 32 rows 11.725 s /
226.8 MB, 64 rows 14.357 s / 264.2 MB, 128 rows 13.826 s / 339.3 MB,
256 rows 13.224 s / 490.5 MB; identical output SHA all chunks. So the
default chunk is now **32 rows** and the integrated flow accepts
{32, 64, 128, 256} (meta records the actual chunk). `render_chunked`
reuses float32/uint8 scratch and post-processes in place (same
multiply/rint/clip order); histogram uses exact integer bincount;
`BufferPool` is checkout-safe. Pooling the integrated full-res output
was measured and rejected (+~62 MB trimmed RSS, no latency gain).
After: pipeline n=5 CLEAR 75 min/median/P95/max =
11.922/12.195/12.572/12.572 s (before 14.489/14.569/14.592/14.592;
prior P1 candidate 12.518 median / 17.427 P95, different source path),
peak RSS 281.7 MB, trimmed RSS flat-to-down. Matrix orientations 1-8 x
looks {stock, clear_v5, fl_v5} x strengths {0, 50, 100} with tone
deltas: 72/72 maxdiff 0 and SHA-identical before/after. Soak 20 look
changes at 24MP + mid-render cancel + 2-subprocess contention: PASS
(details in `perf_s1/S1_REPORT.md`). Locks unchanged: 0/18, REAL
CAMERA NO-GO, `isp_sync_gate=0`.

## S1 patch1 builder — 3 HIGH clusters (staging only)

Builder patch after S1 (no color/LUT/tone math change; valid-input
output bit-exact, verified by the S1 matrix + full suite). Locks
unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`. Report:
`perf_s1/S1_PATCH1_REPORT.md`; tests: `tests/test_s1_patch1.py` (20).

1. **Integrated freeze/cancel (HIGH)**: `IntegratedSession.capture`
   previously read a live mutable source/LUT/params over the whole
   seconds-long render (torn shot / later chunks retconned), had no
   cancel at all, silently dropped tone deltas when `tone_fn=None`,
   and accepted NaN strength. Now: writeable source snapshot-copied
   read-only before render (read-only source shared — no second
   72 MB at 24MP), writeable LUT copied read-only, params
   deep-copied, EXIF/ICC copied to bytes, record snapshotted by
   prevalidation, strength/callables validated up front.
   `cancel_event` + `progress_cb` added; cancel is honoured during
   snapshot copy, per render chunk, before the commit lock and
   inside the exporter — before the exporter commits, a cancelled
   capture commits nothing in either store and the shot_id is
   retryable; after the exporter commits the store commit always
   finishes (cancel too late), so the stores cannot diverge.
   `CaptureCore` enforces the same freeze (source/LUT/params/record/
   EXIF/ICC) instead of only documenting it.
2. **Callable shape (HIGH)**: `render_chunked` previously broadcast
   wrong-shape cube/tone returns silently into the output, cast
   float/int tone returns, and turned NaN graded values into
   undefined uint8. Now every return is validated per chunk: exact
   chunk shape, exact dtype (float32 cube / uint8 tone), finite;
   tone returns sharing source/LUT/output memory are refused;
   in-place postprocess only for C-contiguous float32 sharing no
   memory with source/LUT/output/tone-scratch (strided/self-
   overlapping views take the original expression, never scaled
   repeatedly); `out_buffer` aliasing source/LUT or read-only is
   refused; LUT shape/dtype/finiteness and params contract checked
   before the first chunk.
3. **Pool poison (HIGH)**: `BufferPool` previously freed the pooled
   buffer on any release of the same object, so a stale holder's
   release after re-acquire aliased the current owner's buffer, and
   a base poisoned via a retained reference (read-only/resized) was
   handed out again. Now each checkout is a unique lease view;
   release frees only the exact current lease (stale/double/foreign
   = no-op), the released lease is frozen read-only, a poisoned
   base is dropped and replaced, and shapes are validated/capped
   before allocation. API note: re-acquired buffers share pooled
   memory but are no longer identical objects (`assertIs` in two
   adapted tests updated to `shares_memory`).
4. **Histogram validation**: `chunked_histogram_stats` previously
   allocated unbounded bins (allocation DoS), returned wrong-length
   smoothed hists for bins<3, and raised untyped errors / garbage
   for bad step/chunk/dtype. Now exact (H,W,3) uint8, positive-int
   step/chunk_rows and bins in [3, 4096] are validated before any
   allocation, and scratch planes are element-bounded at any
   step/width. Valid-input values unchanged (exactness tests).

Residuals: a read-only source/LUT is shared, so a caller who
re-enables writeable on a retained reference can still mutate it
(same contract as `load_oriented_rgb`/CaptureCore); snapshot copy
narrows but cannot atomically close the tear window against a
concurrent writer during the copy itself; same-process hostile
code retaining pool base references can still write pooled memory
(lease identity/freeze stops accidental stale/double-release
aliasing, not deliberate same-process writes). Concurrent
integrated captures remain allowed (distinct buffers); bounding
concurrency/RAM is the caller's contract, as in S1.

## S2 builder — fault injection / LCD fuzz / recovery (staging only)

Harnesses `fault_injection.py`, `lcd_fuzz.py`, `recovery_drill.py`,
`rollback_staging_verifier.py`; results/logs/screenshots in `s2/`
(report `s2/S2_REPORT.md`); tests `tests/test_s2_builder.py` (18).
Locks unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`.

1. **ENOSPC at every integrated write boundary** (139 boundaries
   after S2 patch1: capture 37, index-recover 15, protect 21,
   unprotect 21, trash 21,
   delete-protected 2, adopt-protected 15, store-recover 7; boundary
   kinds open/write/fsync/rename/replace/link/mkdir + semantic
   tmp-write with partial bytes). Invariants after fault, after
   recover/index/playback (never crash), and after the documented
   completion path: RAW + source hash unchanged, committed protected
   shot accessible in both stores with equal JPEG hash, protect never
   lost / never trashed, meta/index/store coherence. Fixes found by
   the matrix: store staging ENOSPC now quarantines non-burning so an
   exporter-committed shot stays adoptable (S2 patch1: recover()
   staging quarantine is unique/non-burning too, so a kill stage
   also stays adoptable/retryable); exporter protect rollback
   restores original meta
   content; exporter delete rollback restores quarantined files
   before index commit; no rollback after an index/manifest commit
   point — integrated protect/delete/capture/adopt reconcile by
   re-reading instead of reverting into divergence; adopt lands
   protect atomically in the staged manifest
   (`ShotStore.capture(protect=...)`); partial protect tmp files are
   quarantined, not littered. Capture ENOSPC in the store half still
   leaves an exporter-only shot by design (two stores, no cross-store
   atomicity) — now always strictly adoptable.
2. **Corrupt / orientation / EXIF / symlink / special names**:
   orientations 1–8 dims + corner mapping + EXIF reset, invalid
   orientation 0/9/255 and corrupt EXIF fail-soft, corrupt/truncated
   JPEG typed refusal, corrupt index/meta/manifest recovery,
   `load_oriented_rgb` refuses symlink/fifo/dir/RAW-alias, symlinked
   store/exporter dirs and index symlink quarantined with the outside
   target untouched, traversal/reserved/unicode shot_ids rejected
   with no escape, display_name is metadata only.
3. **LCD fuzz**: 2200 deterministic sequences / 27000 events
   (pointer/palm/invalid, keys, toggles, external protect flips,
   calibration aspect/region/zoom checks); protected shots never
   deleted, disappearance only via modal confirm, JPEG hashes stable,
   modal/generation/guard invariants, cross-store coherence.
   Screenshots in `s2/screenshots/` are PIL renderings labelled
   SIMULATION / NOT A REAL CAMERA on-image.
4. **Deterministic tools**: `recovery_drill.py` (damaged session ->
   recover -> adopt -> idempotent second pass, byte-identical JSON
   across runs) and `rollback_staging_verifier.py` (manifest
   completeness/hashes, zero-unlink AST, labels/locks, optional
   rollback-copy simulation + re-verify).

## S2 patch1 — critic_s2 HIGH-1..3 + modal ABA (staging only)

Report `s2/S2_PATCH1_REPORT.md`; tests `tests/test_s2_patch1.py`
(15). Locks unchanged: VM_STAGING_UNMERGED,
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY, 0/18 body-verified, REAL
CAMERA NO-GO, `isp_sync_gate=0`, G1 BLOCKED / Phase 22E frozen.

- **HIGH-1 split protect reconcile**: `recover_index()` (and every
  exporter op, under flock) reconciles captures<->protected split
  state toward protected — completing an interrupted protect,
  rolling back an interrupted unprotect, healing meta from the
  index (corrupt/mismatched meta quarantined, bytes preserved),
  monotonic `protect_epoch`. Delete is blocked on any protected
  evidence; retry protect/unprotect converges both stores. A
  reconciled index is persisted immediately, so direct retry (not
  only explicit recover) leaves index/meta/files coherent.
- **HIGH-2 staging non-burning**: `ShotStore.recover()` quarantines
  staging under unique `__recovered-<token>` names (like
  staging_cubes); SIGKILL/multi-fault/persistent-ENOSPC capture or
  adopt stages no longer burn the shot_id. Committed-corrupt
  captures, trash and exact quarantine still burn.
- **HIGH-3 no orphan index**: an orphan JPEG or meta without its
  pair is never indexed (no dangling `recovered_orphan` record);
  explicit `recover_index()` quarantines incomplete orphans
  unique, bytes preserved, id retryable, seq floored (a direct
  export of a preexisting orphan id still refuses DuplicateShot,
  file untouched). Complete jpeg+meta pairs still merge and
  stay adoptable; legacy `recovered_orphan` records are dropped and
  their files quarantined. Symlink/non-regular and duplicate-copy
  states are left untouched and reported corrupt.
- **Modal epoch ABA**: store manifest + exporter record carry
  monotonic `protect_epoch` (legacy manifests/records read as 0);
  the trash modal snapshot and pointer-gesture context bind it, so
  an external protect->unprotect ABA flip refuses the first confirm
  (`PROTECT CHANGED - CONFIRM AGAIN`) and swallows in-flight
  gestures. Fresh confirm then deletes.
- **Critic probes re-run** (`critic_s2/probes.py`, logs in
  `~/workspace/a7c-s0s3/logs/s2_patch1_critic_*.log`): multi
  HARD 0/2412 (was 137/2327), kill HARD 0/278 (was 78/268),
  symlink HARD 0/17, modal HARD 0 / SOFT 0 (ABA fixed; fuzz 400
  seqs, 0 violations). Immediate divergence under multi-fault/kill
  remains SOFT and converges within recover + completion rounds.

## S2 patch2 — protected tombstone / modal exporter / epoch / dangling

Report `s2/S2_PATCH2_REPORT.md`; tests `tests/test_s2_patch2.py`
(14). Locks unchanged: VM_STAGING_UNMERGED,
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY, 0/18 body-verified, REAL
CAMERA NO-GO, `isp_sync_gate=0`, G1 BLOCKED / Phase 22E frozen.

- **HIGH protected orphan/legacy tombstone**: an incomplete orphan
  or legacy `recovered_orphan` record carrying protected evidence
  (file in `protected/`, meta/record protect) is no longer
  quarantined/dropped by recovery — it becomes a
  `protected_tombstone` index record (report
  `protected_tombstones`), files stay/move into `protected/`, a
  missing meta is healed, a corrupt meta is preserved in place, and
  delete/export/adopt all refuse. Only an explicit unprotect exits
  a tombstone. Unprotected orphans keep the patch1 contract
  (quarantine unique, id retryable).
- **MED modal exporter epoch/existence**: integrated trash modal
  binds exporter existence/protect/epoch/tombstone/file presence in
  its snapshot and pointer context; an exporter-only
  protect->unprotect ABA flip, exporter delete, or tombstone
  mid-modal refuses the first confirm
  (`EXPORTER CHANGED - CONFIRM AGAIN`) and swallows in-flight
  gestures.
- **MED epoch poisoning**: a meta `protect_epoch` far ahead of the
  index record is not adopted (real split state is index+1), and
  epoch wrap-resets to 0 at exhaustion in exporter and ShotStore
  instead of refusing forever — a planted epoch can no longer brick
  protect/unprotect; the jump still mismatches modal snapshots.
- **MED dangling exit**: explicit unprotect exits a dangling
  protected record (record/meta only when no JPEG survives), after
  which delete drops it; a trash modal whose shot vanished
  externally closes on refresh/render
  (`SHOT GONE - MODAL CLOSED`) instead of dangling over another
  shot.


## S3 patch1 (contract test only, no product-code change)

`tests/test_app_core_contract.py` (11 tests, wired into `run_tests.sh`
as step `app_core_contract`, suite now 20 steps) pins the APP_CORE
contract surface: labels/locks, public symbols, caps/chunk constants,
strict-JSON rejection, cube import/rollback (ID03 mechanism),
chunk-row bit-exactness, EXIF sanitisation (ID07 mechanism),
integrated capture/protect/delete, cancel-commits-nothing,
corrupt-index recovery, touch-region fail-closed. It does not
describe or replace `app/core.py` (absent on VM) and lifts no lock:
S2 BLOCKED HIGH dangling-exit, 0/18 body-verified, REAL CAMERA
NO-GO, `isp_sync_gate=0`.

## S2.3 — dangling convergence / modal identity / tombstone (Neon)

Tests `tests/test_s2_3.py` (12, suite step `s2_3`, 21 steps).
Locks unchanged: VM_STAGING_UNMERGED,
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY, 0/18 body-verified, REAL
CAMERA NO-GO, `isp_sync_gate=0`, G1 BLOCKED / Phase 22E frozen,
color/firmware frozen, S1 untouched. Builder only — independent
QA/critic rerun still required; no merge claim.

- **Dangling-exit convergence (was S2 BLOCKED HIGH)**:
  `set_protected(False)` is idempotent-success on an
  already-unprotected dangling record (jpeg absent, meta
  regular/absent, no protected-location file, no tombstone
  marker), and `_exporter_protect_is(False)` recognises that
  dangling-exited half state. ENOSPC/SIGKILL between the exporter
  exit and the store half now converges via
  `_set_protect_both(False)` / `_delete_both` retry (critic probes:
  ENOSPC 18/38 bad -> 0/40, SIGKILL 19/38 -> 0/40; boundaries
  19 -> 20 from the tombstone pre-read). Protecting a dangling
  record still refuses; protected evidence still blocks delete.
- **Modal ABA identity**: the trash modal binds actual target
  identity — inode/size/hash/file type of store `image.jpg` +
  `manifest.json` and exporter captures/protected jpeg+meta, plus
  the canonical exporter record hash — rechecked before
  confirm-delete and in the pointer context. Delete+re-export
  same-id, regular->symlink swap and store-target swap mid-modal
  refuse the first confirm and require a fresh confirm.
- **Store-absent tombstone (MED4)**: `_set_protect_both` on an
  exporter-only tombstone converges exporter-only; a failed-exit
  revert preserves the tombstone marker+protection (never a normal
  adoptable record), and a same-value protect-again never reverts
  into an exit. Corrupt-but-present store dir is not "absent".
- **Prescan separation**: metadata caps are per metadata
  (depth <= 64, breadth <= 10000, bytes <= 2 MiB); the session
  index prescan counts tokens per shot (reset per shot object,
  overhead + shot-count capped), so individually-valid records no
  longer aggregate against the breadth cap. Design >= 1000
  normal-metadata shots/session (builder evidence: 1000 exporter
  shots, index 242,955 B, recover `none`); breadth-large sessions
  are bounded by the 32 MiB index byte cap with typed refusal,
  never a self-corrupt index (>150 breadth-9990 shots tested).
- **Decisions recorded (Neon, no ask)**: dest-planted shot_id burn
  is FAIL-SAFE BY DESIGN (contract only, bytes preserved in
  quarantine); zero-unlink quarantine everywhere (cleanup policy
  still owner decision before real use).
- Residuals unchanged: protected-rel evidence ignored for
  complete/indexed pairs (MED), store manifest epoch > MAX
  quarantine class (SOFT), symlink/duplicate tombstone no-exit,
  quarantine growth, FAT/power-loss/hostile-writer TOCTOU.

## S4 — protected-rel / epoch / tombstone exit (builder, VM-only)

Tests `tests/test_s4.py` (suite step `s4`, 22 steps). Locks
unchanged: VM_STAGING_UNMERGED,
SIMULATOR_CONTRACT_PENDING_BODY_VERIFY, 0/18 body-verified, REAL
CAMERA NO-GO, `isp_sync_gate=0`, G1 BLOCKED / Phase 22E frozen,
color/firmware frozen, S1 untouched (no render/color/LUT/perf code
changed). Decisions kept: dest-planted shot_id burn FAIL-SAFE BY
DESIGN, metadata caps per metadata (>=1000 normal shots/session),
zero-unlink everywhere. Builder only — independent QA/critic rerun
required; no merge/final-package claim (S6).

- **Protected-rel MED closed**: `jpeg_rel` OR `meta_rel` =
  `protected/...` in the index record or the meta is protected
  evidence exactly like `protect=True` or a file in `protected/`.
  Inconsistent records (`protect=False` + protected rel, complete/
  indexed/orphan/dangling) reconcile into `protected/` with an
  epoch bump, block delete/adopt-unprotected, and exit only via
  explicit unprotect. Previously reconcile rewrote the rels to
  `captures/` and made the shot deletable.
- **Epoch MAX+1/invalid explicit**: an invalid `protect_epoch`
  (MAX+1, negative, bool, float, str) in the store manifest or the
  exporter index/meta sanitises to 0 on read — protect flag and
  sha identity still validated, so a protected shot stays
  protected and delete-blocked instead of being excluded/
  quarantined/burned. `recover()`/`recover_index()` heal it on
  disk explicitly (store: original manifest bytes quarantined
  copy-first; exporter: `epoch_sanitized` report field + healed
  index/meta persisted, second recover `none`). Write paths stay
  strict (`EPOCH_INVALID` / index schema). Modal ABA remains bound
  by file identity.
- **Tombstone corrupt/missing/symlink/duplicate**: duplicate/
  other entries with any protected evidence become a protected
  tombstone (delete blocked). Explicit `recover_index()`
  quarantines redundant extras only (captures duplicate when the
  protected regular copy survives; captures symlink/other when a
  regular copy survives) — sole protected evidence is never
  quarantined away by recover. Explicit `set_protected(False)` is
  the deterministic public exit: protected regular JPEG wins (else
  captures regular, else dangling meta-only), every duplicate/
  symlink/directory/corrupt-meta extra is quarantined by rename
  (link targets untouched), healed meta+index commit last, ENOSPC
  before commit rolls every rename back, SIGKILL intermediates
  converge via recover+retry. Duplicate index records salvage
  protected evidence into a tombstone on rebuild. Unprotected
  orphan symlink/directory entries quarantine on explicit recover
  and the id is retryable.
- Residuals: quarantine-growth cleanup policy, FAT/power-loss/
  hostile-writer TOCTOU, modal identity hashing cost. 0/18.

## S5 — 24MP breakdown + bit-exact tetra_fast + LCD headless (builder, VM-only)

Harness `perf_s5.py`, evidence `perf_s5/results_s5_*.json`,
report `perf_s5/S5_REPORT.md`, tests `tests/test_s5.py` (7, suite
step `s5`). Baseline238 238/238 verified untouched; **S4 BLOCKED
(3 HIGH recorded) not patched here**; no color/LUT/tone math change;
locks unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`.
Breakdown of the S1 12.195 s pipeline (re-measured interleaved,
load ~0.5-1.1): cube/LUT 11.016 s of 11.894 s wall (92.6%),
chunk glue 0.234, exporter encode+commit 0.457 (encode alone
0.256, ICC embed delta ~0, ICC 588 B), store 0.087, playback
0.043, other 0.014; decode 0.630, histogram 0.123 (separate).
New `tetra_fast.py`: bit-exact drop-in for the injected baseline
tetrahedral callable (same float64 fraction accumulation/tie
chain; 3-bit comparison code + flat take gathers + reused
thread-local scratch). Matrix72 72/72 maxdiff 0; all 16.7M u8
RGB triples float32-bitwise identical (clear/fl x strengths);
render/JPEG SHA identical before/after. Pipeline n=5 interleaved:
12.056 -> **3.926 s median (3.07x)**, peak RSS <=325.5 MB.
Chunk sweep 16/32/48/64 after = 2.774/2.871/2.807/2.941 s
render-only; default 32 and ALLOWED {32,64,128,256} kept
(16/48 widening = owner/QA contract residual). Soak 20 after:
median 3.697, P95 5.710 (tone cycles; tone callable ~1.9 s
unchanged), peak RSS 331.4 MB, VmHWM 482.2, cancel clean.
LCD headless 1000 frames / 8 screens: median 2.320 ms, P95
10.710 (trash modal ~10 ms), RSS peak 61.7 MB, calibration/
AF/hitmap/region-centre/zoom checks 0 failures, JPEG hashes
unchanged. Caller must inject `apply_cube_tetrahedral_fast`
to get the speedup; capture API unchanged.

## S5 patch1 — critic HIGH1/HIGH2/MED (builder, VM-only)

Report `perf_s5/S5_PATCH1_REPORT.md`, harness `perf_s5_patch1.py`
(chunks/lcd_modal) + `perf_s5.py` label `s5patch1`, tests
`tests/test_s5_patch1.py` (10, suite step `s5_patch1`).
Baseline238 238/238 before+after; **S4 BLOCKED 3 HIGH still not
patched**; no color/LUT/tone math change; locks unchanged: 0/18,
REAL CAMERA NO-GO, `isp_sync_gate=0`.
HIGH1: `tetra_fast` LUT cache removed entirely — a detached
non-contiguous read-only view of a writeable base went stale
(0.2 after base mutated to 0.8); every call now re-reads via
`ascontiguousarray` (zero-copy contiguous, fresh 431 KB copy
non-contiguous), so base mutation/writeable-toggle is seen exactly
as baseline. HIGH2: internal tiling caps scratch at 192000 px
(chunk32x6000, 47.0 MB) for any chunk; chunk128/256 scratch
188/376 MB -> 47 MB, direct-call RSS 232/429 -> 99/117 MB,
24MP render RSS peak 242/254/275 MB (32/128/256), SHA identical
`387e19c3...`, scratch shrinks after a much smaller call.
MED: trash-modal render/pointer-context use stat identity
(kind/dev/inode/size/mtime_ns/ctime_ns/mode) + light manifest
(`ShotStore.manifest_stat`, no JPEG hash, no index scan);
modal open/confirm keep full hash identity + full manifest, so
stat-forged ABA swaps still refuse the first confirm. LCD modal
8/16 MB: render median 40.7/80.5 -> 0.72/0.75 ms, cancel tap
62.2/121.8 -> 1.37/1.38 ms; open/confirm full hash once
44/88 ms at 8/16 MB (residual). Matrix72 72/72 maxdiff 0;
pipeline n=5 before/after median 11.886/3.509 s, JPEG hash
equal, RSS peak 334.8 MB; soak20 median 3.514, P95 5.253,
RSS peak 334.0, VmHWM 495.3, cancel clean; LCD 1000 frames
0 check failures, JPEG hashes unchanged.

## S5 patch2 — freeze/scratch/modal-symlink (builder, VM-only)

Report `perf_s5/S5_PATCH2_REPORT.md`, harness `perf_s5_patch2.py`
(widths/modal_symlink/threads) + `perf_s5.py` label `s5patch2`
(matrix/pipeline/soak/lcd) + `perf_s5_patch1.py chunks`, tests
`tests/test_s5_patch2.py` (10, suite step `s5_patch2`).
**S4 BLOCKED 3 HIGH still not patched**; no color/LUT/tone math
change; locks unchanged: 0/18, REAL CAMERA NO-GO, `isp_sync_gate=0`.
Freeze: `freeze_lut` always copies (431 KB); `freeze_source` shares
only a truly immutable base chain (every ndarray node read-only
non-owning, terminal `bytes` or read-only-mmap via readonly
memoryview) and copies everything else -- a read-only view of a
writeable base, an owning-array writeable toggle, or a bytearray
alias previously tore the capture mid-render. Cost at 24MP: the
owning read-only source now copies (+72 MB transient, pipeline RSS
peak 334.8 -> 404.9 MB, still <=512; wall median unchanged
3.509 -> 3.469 s interleaved n=5, JPEG hash before == after).
Scratch: global idle pool, one retained set across threads
(concurrent checkouts distinct, excess dropped), sized once per
total call with balanced hysteresis (grow exact; shrink to 2x
target only after 4 consecutive calls with capacity >4x target).
Remainder tiles/chunks no longer realloc: chunk32 width 6720
(215040 px) and 7008 (224256 px) 0 allocations over repeated
calls, ~24MP renders at both widths 1 allocation total, idle
192000 px/47.0 MB; 8 threads x 3 calls identical SHA, 1 idle set.
Modal: symlink identity binds the followed target -- stat on
render/context, bounded (<=64 MiB regular-file) hash on
open/confirm, FIFO/dir/oversize/dangling/loop targets stat-only
and never opened. Target swap behind an unchanged link at 8/16 MB
banners `EXPORTER CHANGED - CONFIRM AGAIN`, first confirm refused,
shot intact; render median 0.82/0.85 ms, cancel 1.47/1.44 ms.
Matrix72 72/72 maxdiff 0; LCD 1000 frames/8 screens median
2.428 ms, 0 check failures, JPEG hashes unchanged; soak20 RSS
peak 403.2 MB, VmHWM 495.6 MB, cancel clean.

## S7 — rearchitecture (builder, VM-only, QA/Critic pending)

One rearchitecture, not a patch round. S5 class: mmap/shared
aliasing removed; source + frozen `.cube` always owned contiguous
private copies `writeable=False`; `tetra_fast` + tone internal
(`tone_internal.py`), no caller callback/buffer/override
injection, plain-data tone params; local lifecycle scratch, no
shared pool, retained scratch 0; chunk rows {16,32,48,64} default
32, typed `InvalidChunkRows`. S4 class: salvage parsing removed;
one strict JSON parser (`strict_json.py`, duplicate keys all
depths, NaN/Infinity/bool-as-int/string-epoch/overflow rejected,
epoch 0..10^18, size bounds); strict-invalid ⇒ FAIL-SAFE PROTECT,
delete refused, structured quarantine event, zero-unlink; epoch
sanitize never crashes. Evidence: `perf_s7/`, `tests/test_s7.py`,
`builder/BUILDER_S7_REPORT.md` (package root). Locks: 0/18,
REAL CAMERA NO-GO, `isp_sync_gate=0`.
## S8-A — stat fail-safe (builder, VM-only, QA/Critic pending)

Only ENOENT/ENOTDIR prove absence; any other lstat/iterdir OSError
(EACCES/EPERM/EIO/ELOOP/...) is typed `stat_error`/`scan_error`
(`StatUnreadable`) ⇒ FAIL-SAFE PROTECT tombstone: no orphan
quarantine, no shot_id release, no delete=True, live/protected
until the error clears + explicit unprotect. Scan error =
record-only tombstones, zero moves; store index returns last-good
on scan error so protected shots are not swallowed. Record-only
ids in a strict-invalid index tombstone (fail-safe-only
enumeration). Tetra pts private-copied; fault_hook test-flag only;
chunk exact int {16,32,48,64}; modal identity stat+bounded hash,
oversize stat-only, unreadable identity refuses confirm.
Evidence: `tests/test_s8a.py`, `builder/BUILDER_S8A_REPORT.md`,
`builder/logs_s8_a/`. Locks: 0/18, REAL CAMERA NO-GO,
`isp_sync_gate=0`; Astra CHƯA GỬI — CHỜ NEON PHÁT SAU 28/12.

## S8-B — fixture / intake / soak (builder, QA/Critic pending)

Synthetic Phase20 fixture (`fixtures/phase20_synthetic/`) makes
the baseline smoke runnable without baseline edits or real
photos (synthetic LUTs, no colour claim). Dec-29 intake
(`intake_dec29/`): ARW+JPG pair verifier, GATE-02 runner,
liveview/playback parity checker, all synthetic-self-checked.
Event soak (`tests/test_event_soak_2000.py`, standalone):
2000 shots incl. 25x24MP, 5000 LCD/touch, mixed faults,
checkpoint latencies, RSS/VmHWM. Enumeration hardened for
UTF-16/32 + chunk-gap; trash-collision delete is typed False;
stale dead-pid tmp quarantined on recover. Evidence:
`tests/test_s8b.py`, `builder/BUILDER_S8B_REPORT.md`,
`builder/logs_s8_b/`. Locks: 0/18, REAL CAMERA NO-GO,
`isp_sync_gate=0`; Astra CHƯA GỬI — CHỜ NEON PHÁT SAU 28/12.
