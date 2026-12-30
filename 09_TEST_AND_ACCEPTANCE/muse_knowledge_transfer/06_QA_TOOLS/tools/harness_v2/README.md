# Independent product QA harness_v2 (hardened) — HOANG A7C (Dec 29)

Reusable black-box QA harness, copied from
`HOANG_A7C_MUSE_INDEPENDENT_QA_DEC29/harness/` (35 cases) and hardened.
VM only, Python stdlib only, no candidate / Anti / S8 / LUT / XMP source
touched.

> **Candidate acceptance: BLOCKED / NOT_RUN (executed 0/35).** No RC1
> candidate adapter was supplied to this task. **No candidate PASS is
> claimed.** The reference mock, adversarial suite and mutants below
> validate the harness only; harness self-test PASS is a strictly
> separate verdict from candidate acceptance.

## Files

| Path | What |
|---|---|
| `CONTRACT.md` | Adapter contract + §8 harness_v2 hardening rules |
| `checks.py` | Explicit `check()`/`require_*` raising `CheckFailure` (no assert statements anywhere) |
| `adapter.py` | `ProductAdapter` protocol, `CliAdapter` (real per-call timeout, crash/malformed-JSON detection), `ValidatingAdapter` proxy (fields/capabilities/digests/side effects) |
| `cases.py` | 35 black-box cases (fresh adapter per case, exact error-code + state-preservation + side-effect oracle) |
| `fixtures.py`, `fixtures/` | Deterministic `.cube` fixtures, pinned SHA-256 manifest |
| `expected_results.json` | Per-case expected outcome (contract oracle, not candidate results) |
| `reference_mock.py` | **HARNESS-VALIDATION ONLY** in-memory mock + CLI; mutant faults. Not a candidate |
| `runner.py` | `run_cases` (refuses `-O`/`PYTHONOPTIMIZE`), `acceptance_gate` (executed-count gate) |
| `adversarial.py` | Dishonest/broken adapter scenarios that must be detected |
| `mutants.py` | Mutation testing by functional group; killed/survived reported |
| `envelope.py` | Result envelope (run_id/timestamp/source+payload hash) + stale-result verification |
| `selftest.py` | Direct mock (35) + CLI subset (12) + adversarial + mutants; writes `results.json` |
| `make_fixtures.py` | Regenerates `expected_results.json`, fixture manifest and `.cube` files |
| `results.json` | Self-test evidence envelope (harness-validation only; candidate BLOCKED/NOT_RUN inside) |
| `HARNESS_AUDIT_VI.md` | Audit report (Vietnamese): v1 findings, v2 fixes, evidence |

## Run

From the QA root (`HOANG_A7C_QA_CONTINUE_DEC29/`):

```bash
python3 -m harness_v2.make_fixtures   # regenerate derived artifacts
python3 -m harness_v2.selftest        # validate harness; write results.json
python3 -O -m harness_v2.selftest     # must print BLOCKED, exit 3, touch nothing
```

Self-test PASS requires: direct mock 35/35 executed+PASS, CLI subset
12/12, every adversarial scenario detected, and every mutant killed.
Candidate acceptance remains BLOCKED/NOT_RUN until an RC1 adapter is
supplied and run through `run_cases` + `acceptance_gate` under its own
label with candidate id/artifact hash attached. Never report mock
results as candidate results.
