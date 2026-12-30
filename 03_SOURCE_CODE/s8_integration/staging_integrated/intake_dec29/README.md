# intake_dec29 — Dec-29 intake tooling (S8-B + patch + re-judge fix)

Ready for the post-24..28/12 field test and GATE-02 supply.
All tools are VM-only, synthetic-self-checked, and claim no
body evidence: **0/18 body-verified** ILCE-7C FW 2.03,
REAL CAMERA NO-GO, `isp_sync_gate=0`, colour freeze,
ABayCine LICENSE_CONFLICT_HOLD clean-room. S8-B patch round
addressed QA BLOCKED (0H/2MED/3LOW) + Critic BLOCKED
(1HIGH/4MED); Critic re-judge then BLOCKED 0H/3MED (rollback
proof gaming, CSV semantics, pair identity/absence) and the
narrow re-judge fix addresses those 3 MEDs + the standalone
test pycache LOW. QA re-judge was INCOMPLETE (partial logs
only). Final QA/Critic re-judge pending, no PASS claimed,
no ZIP.

| Tool | Purpose | Exit |
|---|---|---|
| `verify_real_arw_jpg_pair.py PAIR.ARW PAIR.JPG [--strict] [--expected-sha256 MANIFEST]` | Real Sony A7C pair intake: SHA-256 immutable check (before/after, size/mtime; manifest must name both files or FAIL), dimensions (ARW dims required, missing = FAIL), Orientation present 1-8, structurally-validated ICC (>=1 tag + desc; 0-tag/garbage FAIL), core EXIF compare (Make exactly Sony + Model exactly ILCE-7C in both files, ILCE-7CR FAIL; Make/Model/DateTimeOriginal mismatch OR absence FAIL), ARW strip tags required with sane byte counts outside header/IFD structures, missing/fabricated MakerNote detection, corrupt-image detection (malformed segments = structured FAIL) | 0 PASS/WARN, 1 FAIL, 2 usage |
| `intake_gate02_runner.py SNAPSHOT [--out R.json] [--no-import] [--full-dry-run]` | 1-command GATE-02 intake: inventory bounds/symlink/non-regular abort before hashing or execution, `app/core.py` module-level non-stub ID03/ID07 surface + behavioural contract probe against the snapshot core, readiness CSV parsed (18 unique IDs 1..18, every status in the pinned allowed-ready set below, ID03/ID07 function affirmatively cube/EXIF without negation), streaming normalized clean-room scan (filenames + all bytes incl. UTF-16/32, >8 MiB, string-concat), dry-run merge hash-verified + rollback proof in temp copy (every applied staging file removed; declared targets add scope only, never self/trivial; any added file fails), planted `staging_integrated/` = NO-GO, GO/NO-GO report | 0 GO, 2 NO-GO, 1 usage |
| `check_liveview_playback_parity.py` | Simulator AF deviation <=1px fit/zoom; LCD Calibration preserves JPEG SHA-256 100% within a run (absolute hash differs between runs; never quote as fixed) | 0 PASS, 1 FAIL |
| `test_intake_dec29.py` | Self-checks: 8 orientations, pair negatives, GO + NO-GO snapshots incl. Critic false-GO/false-PASS shapes, CLI-level `--expected-sha256`/`--out`, parity, re-judge MED variants (30 tests) | unittest |

## Honest limits

- Pair verifier does **not** decode real ARW raw data (no
  LibRaw) and cannot prove MakerNote authenticity — a Sony-like
  header can be fabricated; only missing / non-Sony /
  placeholder MakerNote is flagged. Synthetic ARW-like fixtures
  (`--make-synthetic`) are rehearsal only, never real evidence.
- GATE-02 import probe and rollback execution run owner-supplied
  snapshot code in a temp copy with full VM privileges. The
  dangerous-pattern scan is defence-in-depth, **not a sandbox**:
  only run on an owner-supplied snapshot in this VM.
  `--no-import` skips execution and can therefore only return
  NO-GO. Rollback must prove effect: **every** applied staging
  file removed (deleting only `integrated.py` fails), declared
  `ROLLBACK_TARGETS`/`# rollback-targets:` targets only add
  scope (each pre-existing declared target must also be
  removed/changed; the rollback script itself, a directory
  containing it, and trivial targets are rejected), and **any
  file added during rollback fails** (no marker files, no
  rename-to-`.rolledback`). A no-op rollback fails. GO =
  intake-ready, **not** merge authorisation.
- Readiness CSV status vocabulary is pinned: every one of the
  18 rows must carry a status whose normalised form
  (lowercase, `-`/space -> `_`) is exactly one of `ready`,
  `intake_ready`, `intake_ready_synthetic`, `ready_synthetic`,
  `synthetic`, `offline_ready`, `ready_offline`,
  `simulator_ready`, `ready_simulator`, `pass`, `passed`,
  `pass_offline`, `offline_pass`, `ok`, `done`, `complete`,
  `completed`, `verified`, `offline_verified`, `available`,
  `implemented`, `shipped`, `go`, `green`, `yes`, `true`,
  `san_sang`, `sẵn_sàng`. Anything else (`TODO`, `not-ready`,
  `pending`, `WIP`, `in progress`, `no`, `BLOCKED`, ...) is
  NO-GO. ID03/ID07 function cells must affirmatively name
  cube/Custom Look and EXIF/MakerNote without negation
  (`no cube yet` fails even with a ready status).
- Clean-room normalized scan catches plain/UTF-16/32/filename/
  >8 MiB/simple-concat ABayCine tokens; chr()/escape/base64
  obfuscation is not detected — manual review remains backstop.
- Parity runs on the synthetic Phase20 fixture
  (`fixtures/phase20_synthetic`): simulator mechanics only,
  not body AF/LCD behaviour.
