#!/bin/sh
# S0-S8 builder tests. Logs to ${S7_LOGDIR:-./logs_s7}. Exit 1 on any FAIL.
# Locks: 0/18 body-verified; REAL CAMERA NO-GO; isp_sync_gate=0.
set -u
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1
export SHOT_STORE_DIR="$PWD"
LOGDIR="${S7_LOGDIR:-$PWD/logs_s7}"
mkdir -p "$LOGDIR"
fail=0
run() {
  name="$1"; shift
  echo "== $name"
  if "$@" > "$LOGDIR/$name.log" 2>&1; then
    tail -2 "$LOGDIR/$name.log"
  else
    echo "FAIL $name (see $LOGDIR/$name.log)"; tail -5 "$LOGDIR/$name.log"; fail=1
  fi
}
run critic_regression python3 -m unittest discover -s tests -p 'test_critic_regression.py' -v
run critic_s0_patch python3 -m unittest discover -s tests -p 'test_critic_s0_patch.py' -v
run critic_s0_patch2 python3 -m unittest discover -s tests -p 'test_critic_s0_patch2.py' -v
run s1_perf python3 -m unittest discover -s tests -p 'test_s1_perf.py' -v
run s1_patch1 python3 -m unittest discover -s tests -p 'test_s1_patch1.py' -v
run staging_new python3 -m unittest discover -s tests -p 'test_staging_new.py' -v
run old_capture_adapted python3 -m unittest discover -s tests -p 'test_old_capture_adapted.py' -v
run old_lcd_adapted python3 -m unittest discover -s tests -p 'test_old_lcd_adapted.py' -v
run old_g1_test48 python3 tests/old_g1/test_shot_store.py
run old_g1_fuzz python3 tests/old_g1/test_json_fuzz.py
run old_g1_new9 python3 tests/old_g1/test_candidate_new.py "$PWD"
run old_g1_probes74 python3 tests/old_g1/qa_probes_v2_adapted.py
run old_g1_probes36 python3 tests/old_g1/qa_probes_new_g1.py
run s2_builder python3 -m unittest discover -s tests -p 'test_s2_builder.py' -v
run s2_patch1 python3 -m unittest discover -s tests -p 'test_s2_patch1.py' -v
run s2_patch2 python3 -m unittest discover -s tests -p 'test_s2_patch2.py' -v
run s2_fault_injection python3 fault_injection.py
run s2_recovery_drill python3 recovery_drill.py
run s2_rollback_verifier python3 rollback_staging_verifier.py
run app_core_contract python3 -m unittest discover -s tests -p 'test_app_core_contract.py' -v
run s2_3 python3 -m unittest discover -s tests -p 'test_s2_3.py' -v
run s4 python3 -m unittest discover -s tests -p 'test_s4.py' -v
run s5 python3 -m unittest discover -s tests -p 'test_s5.py' -v
run s5_patch1 python3 -m unittest discover -s tests -p 'test_s5_patch1.py' -v
run s5_patch2 python3 -m unittest discover -s tests -p 'test_s5_patch2.py' -v
run s7 python3 -m unittest discover -s tests -p 'test_s7.py' -v
run s8a python3 -m unittest discover -s tests -p 'test_s8a.py' -v
run s8b python3 -m unittest discover -s tests -p 'test_s8b.py' -v
run intake_dec29 python3 -m unittest discover -s intake_dec29 -p 'test_intake_dec29.py' -v
run phase20_smoke_fixture python3 fixtures/phase20_synthetic/run_smoke_phase20.py
exit $fail
