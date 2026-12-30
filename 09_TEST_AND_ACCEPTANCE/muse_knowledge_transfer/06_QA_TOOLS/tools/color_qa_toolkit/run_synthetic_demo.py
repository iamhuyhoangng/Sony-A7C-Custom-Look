"""Emit synthetic demo numbers cited in 04_INDEPENDENT_QA_ENGINEERING.md.
Deterministic (fixed seeds). Usage: python3 run_synthetic_demo.py"""
import json, platform, sys
from reference_deltae import mutant_report
import scorer_qa as sq

a = [80.0]*7; b = [80.0]*7; f = 0.044/0.30
a[0] = 80+2*f; b[1] = 80+2*f   # synthetic margin exactly 0.044, opposing diffs
out = {
 "env": {"python": sys.version.split()[0], "platform": platform.platform()},
 "mutants": mutant_report(),
 "missing_35weight_component": {
   "renormalize": sq.score([None]+[90]*6, policy="renormalize"),
   "zero_fill": sq.score([None]+[90]*6, policy="zero_fill"),
   "worst_case": sq.score([None]+[90]*6, policy="worst_case"),
   "interval": sq.score_interval([None]+[90]*6)},
 "margin_0044_synthetic": {
   "critical": sq.critical_weight_shift(a, b),
   "dirichlet_conc50": sq.dirichlet_sensitivity(a, b, n=20000),
   "dirichlet_conc200": sq.dirichlet_sensitivity(a, b, n=20000, concentration=200.0)},
 "small_n_permutation_floor": {str(n): 2/2**n for n in (5, 6, 8, 10, 12)},
}
print(json.dumps(out, indent=1))
