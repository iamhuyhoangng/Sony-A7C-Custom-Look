"""Synthetic property/mutation/false-PASS tests. Run: python3 -m unittest -v
Stdlib only, fixed seeds. These test the QA harness design itself; they do
not accept/reject any Anti checkpoint (none is READY per task context)."""
import math, random, unittest
from reference_deltae import ciede2000, SHARMA34, mutant_report
import scorer_qa as sq

class TestDeltaE(unittest.TestCase):
    def test_sharma34_oracle(self):
        self.assertEqual(len(SHARMA34), 34)
        for r in SHARMA34:
            got = ciede2000(r[0:3], r[3:6])
            self.assertLessEqual(abs(got-r[6]), 5e-5, r)  # 4-dec rounding

    def test_all_mutants_killed_by_sharma(self):
        for row in mutant_report():
            if row["mutant"] != "REFERENCE":
                self.assertTrue(row["killed_at_tol"], row)

    def test_properties_random_lab(self):
        rng = random.Random(20261223)
        for _ in range(20000):
            lab1 = (rng.uniform(0,100), rng.uniform(-128,127), rng.uniform(-128,127))
            lab2 = (rng.uniform(0,100), rng.uniform(-128,127), rng.uniform(-128,127))
            d = ciede2000(lab1, lab2)
            self.assertTrue(math.isfinite(d) and d >= 0)
            self.assertAlmostEqual(d, ciede2000(lab2, lab1), places=9)  # symmetry
            self.assertEqual(ciede2000(lab1, lab1), 0.0)                # identity

    def test_neutral_and_extremes(self):
        self.assertAlmostEqual(ciede2000((100,0,0),(0,0,0)), 100.0, places=9)
        # achromatic pair: dE00 = |dL|/Sl only; Sl>=1 so <= |dL|
        d = ciede2000((20,0,0),(80,0,0)); self.assertTrue(0 < d <= 60)

    def test_discontinuity_neighbourhood_is_flagged_not_smoothed(self):
        # Sharma pairs 9-12: tiny b perturbation crosses hue-mean branch.
        a = ciede2000((50,2.49,-0.001),(50,-2.49,0.0010))
        b = ciede2000((50,2.49,-0.001),(50,-2.49,0.0011))
        self.assertGreater(abs(b-a), 0.03)  # real discontinuity; QA must not
        # 'fix' it by smoothing -- downstream thresholds need a guard band.

    def test_rejects_nonfinite(self):
        with self.assertRaises(ValueError):
            ciede2000((float('nan'),0,0),(50,0,0))

class TestScorerFalsePass(unittest.TestCase):
    def test_weights_locked(self):
        self.assertEqual(sq.WEIGHTS, [35,20,15,10,10,5,5])

    def test_missing_renormalize_inflates(self):
        # Worst component (35-weight) missing: renormalize hides it.
        comp = [None, 90, 90, 90, 90, 90, 90]
        s_renorm, cov, badge = sq.score(comp, policy="renormalize")
        s_zero, _, _ = sq.score(comp, policy="zero_fill")
        self.assertEqual((s_renorm, badge), (90.0, "RELATIVE"))
        self.assertAlmostEqual(s_zero, 58.5)
        self.assertAlmostEqual(cov, 0.65)
        with self.assertRaises(sq.MissingComponent):
            sq.score(comp, policy="fail_closed")

    def test_monotonicity_and_bounds(self):
        rng = random.Random(7)
        for _ in range(5000):
            comp = [rng.uniform(0,100) for _ in range(7)]
            s = sq.score(comp)[0]
            self.assertTrue(min(comp)-1e-9 <= s <= max(comp)+1e-9)
            k = rng.randrange(7); comp2 = comp[:]; comp2[k] += 1.0
            self.assertGreater(sq.score(comp2)[0], s)  # strictly monotone

    def test_margin_0044_is_fragile_synthetic(self):
        # Construct A-B margin exactly 0.044 (scale 0..100) with opposing
        # component diffs, then ask how little weight change flips it.
        a = [80.0]*7; b = [80.0]*7
        a[0] += 2.0; b[1] += 2.0            # diffs: +2 @35, -2 @20
        # base margin = (70-40)/100 = 0.30; scale diffs to hit 0.044:
        f = 0.044/0.30; a[0] = 80+2*f; b[1] = 80+2*f
        crit = sq.critical_weight_shift(a, b)
        self.assertAlmostEqual(crit["base_margin"], 0.044, places=9)
        # transfer ~0.044/((2f+2f)/100) points flips ranking:
        self.assertLess(crit["min_transfer_points"], 10.0)
        mc = sq.dirichlet_sensitivity(a, b, n=4000)
        self.assertGreater(mc["p_flip"], 0.05)  # not a stable win

    def test_oat_no_flip_when_dominant(self):
        a = [90.0]*7; b = [80.0]*7
        base, rows = sq.oat_sensitivity(a, b)
        self.assertEqual(base, 10.0); self.assertFalse(any(r["flip"] for r in rows))

class TestStatsAndContamination(unittest.TestCase):
    def test_bootstrap_paired_and_seed_reproducible(self):
        diffs = [0.5, -0.2, 0.9, 0.1, 0.4, -0.1, 0.7, 0.3]
        r1 = sq.paired_bootstrap_ci(diffs, n_boot=2000)
        r2 = sq.paired_bootstrap_ci(diffs, n_boot=2000)
        self.assertEqual(r1, r2)
        self.assertLess(r1["ci_lo"], r1["mean"]); self.assertGreater(r1["ci_hi"], r1["mean"])

    def test_permutation_min_p_small_n(self):
        self.assertAlmostEqual(sq.sign_flip_permutation_p([1]*5)["min_possible_p"], 0.0625)
        self.assertLess(sq.sign_flip_permutation_p([1]*8)["p_two_sided"], 0.05)

    def test_contamination_exact_and_hash(self):
        clean = sq.contamination_audit(["S01","S02"], ["S03"],
                                       {"S01":"h1","S02":"h2"}, {"S03":"h3"})
        self.assertTrue(clean["clean_exact"])
        dirty = sq.contamination_audit(["S01"], ["S09"], {"S01":"h1"}, {"S09":"h1"})
        self.assertFalse(dirty["clean_exact"])  # renamed copy caught by hash

    def test_roi_placeholder_taint(self):
        good = [{"scene":"S01","x0":.1,"y0":.1,"x1":.4,"y1":.5,"source":"measured"},
                {"scene":"S02","x0":.2,"y0":.15,"x1":.6,"y1":.7,"source":"measured"}]
        self.assertFalse(sq.roi_placeholder_audit(good)["tainted"])
        bad = [dict(good[0]), dict(good[0], scene="S02", source="placeholder")]
        out = sq.roi_placeholder_audit(bad)
        self.assertTrue(out["tainted"]); self.assertEqual(out["badge_ceiling"], "RELATIVE")

if __name__ == "__main__":
    unittest.main(verbosity=2)
