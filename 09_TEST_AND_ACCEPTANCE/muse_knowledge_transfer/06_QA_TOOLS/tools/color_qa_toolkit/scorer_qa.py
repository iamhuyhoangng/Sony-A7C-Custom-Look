"""Synthetic scorer QA: weights 35/20/15/10/10/5/5, missing-ROI policies,
weight sensitivity, contamination checks, paired bootstrap/permutation.
Stdlib only. All data synthetic; no checkpoint is accepted/rejected here.
"""
import hashlib, itertools, math, random

WEIGHTS = [35, 20, 15, 10, 10, 5, 5]          # locked Phase22E scorer weights
assert sum(WEIGHTS) == 100

class MissingComponent(Exception):
    pass

def score(components, weights=WEIGHTS, policy="fail_closed"):
    """components: list of float|None, same length as weights, scale 0..100
    (any common scale works; margins inherit that scale).
    policy: fail_closed | renormalize | zero_fill | worst_case
    Returns (score, coverage_weight_fraction, badge).
    Badge rule (taint): any missing/placeholder input -> 'RELATIVE' at best;
    fail_closed raises instead of emitting a number that looks absolute."""
    if len(components) != len(weights):
        raise ValueError("length mismatch")
    if any(w < 0 for w in weights) or sum(weights) <= 0:
        raise ValueError("bad weights")
    for c in components:
        if c is not None and not math.isfinite(c):
            raise ValueError("non-finite component")
    present = [(c, w) for c, w in zip(components, weights) if c is not None]
    coverage = sum(w for _, w in present) / sum(weights)
    if coverage < 1.0:
        if policy == "fail_closed":
            raise MissingComponent(f"coverage={coverage:.3f} < 1.0")
        if policy == "renormalize":   # DANGEROUS: silently inflates
            s = sum(c*w for c, w in present) / sum(w for _, w in present)
            return s, coverage, "RELATIVE"
        if policy == "zero_fill":
            s = sum(c*w for c, w in present) / sum(weights)
            return s, coverage, "RELATIVE"
        if policy == "worst_case":    # missing := scale floor (NOT min observed:
            # min-observed floor collapses to renormalize when present are equal)
            s = sum(c*w for c, w in present) / sum(weights)  # floor=0 on 0..100
            return s, coverage, "RELATIVE"
        raise ValueError(policy)
    return sum(c*w for c, w in present)/sum(weights), 1.0, "ABSOLUTE_CANDIDATE"

def score_interval(components, weights=WEIGHTS, scale=(0.0, 100.0)):
    """Honest uncertainty interval when components are missing: missing
    values range over the whole scale. Width = missing_weight% of scale.
    E.g. 35-weight component missing -> 35-point interval on 0..100, which
    swallows any 0.044 margin. Ranking is decidable only if intervals of
    A and B are disjoint (or a pre-registered imputation is defended)."""
    present = sum(c*w for c, w in zip(components, weights) if c is not None)
    missing_w = sum(w for c, w in zip(components, weights) if c is None)
    tot = sum(weights)
    return {"lo": (present+scale[0]*missing_w)/tot,
            "hi": (present+scale[1]*missing_w)/tot,
            "width": (scale[1]-scale[0])*missing_w/tot,
            "coverage": 1.0-missing_w/tot,
            "badge_ceiling": "RELATIVE" if missing_w else "ABSOLUTE_CANDIDATE"}

def oat_sensitivity(comp_a, comp_b, weights=WEIGHTS, deltas=(0.05, 0.10, 0.20)):
    """One-at-a-time relative weight perturbation, others rescaled
    proportionally (sum preserved). Returns rows incl. rank flips vs base."""
    base = score(comp_a, weights)[0] - score(comp_b, weights)[0]
    rows = []
    for k in range(len(weights)):
        for d in deltas:
            for sign in (+1, -1):
                wk = weights[k]*(1+sign*d)
                rest = sum(weights)-weights[k]
                w = [wk if i == k else weights[i]*(sum(weights)-wk)/rest
                     for i in range(len(weights))]
                margin = score(comp_a, w)[0]-score(comp_b, w)[0]
                rows.append({"component": k, "rel_delta": sign*d,
                             "margin": margin,
                             "flip": (margin == 0) or (margin*base < 0)})
    return base, rows

def dirichlet_sensitivity(comp_a, comp_b, weights=WEIGHTS, n=20000,
                          concentration=50.0, seed=20261223):
    """Monte-Carlo weight perturbation: w ~ Dirichlet(alpha_i =
    concentration * w_i/100). concentration=50 ~ +-~14% rel. SD on w=35.
    Report P(flip). Seed fixed & recorded -> reproducible."""
    rng = random.Random(seed)
    base = score(comp_a, weights)[0]-score(comp_b, weights)[0]
    flips = 0; margins = []
    for _ in range(n):
        g = [rng.gammavariate(concentration*w/100.0, 1.0) for w in weights]
        tot = sum(g); w = [100.0*x/tot for x in g]
        m = score(comp_a, w)[0]-score(comp_b, w)[0]
        margins.append(m); flips += (m == 0) or (m*base < 0)
    margins.sort()
    return {"base_margin": base, "p_flip": flips/n, "n": n, "seed": seed,
            "concentration": concentration,
            "margin_q025": margins[int(0.025*n)],
            "margin_q975": margins[int(0.975*n)-1]}

def critical_weight_shift(comp_a, comp_b, weights=WEIGHTS):
    """Smallest single-component weight transfer (points, from component j
    to i) that zeroes the margin. margin(w) is linear in w, so exact:
    dmargin/d(transfer j->i) = ((a_i-b_i)-(a_j-b_j))/100."""
    base = score(comp_a, weights)[0]-score(comp_b, weights)[0]
    diffs = [a-b for a, b in zip(comp_a, comp_b)]
    best = None
    for i, j in itertools.permutations(range(len(weights)), 2):
        slope = (diffs[i]-diffs[j])/100.0
        if slope == 0: continue
        t = -base/slope
        if 0 < t <= weights[j] and (best is None or t < best[0]):
            best = (t, j, i)
    return {"base_margin": base,
            "min_transfer_points": None if best is None else best[0],
            "from_component": None if best is None else best[1],
            "to_component": None if best is None else best[2]}

def paired_bootstrap_ci(diffs, n_boot=10000, seed=20261223, alpha=0.05):
    """Percentile bootstrap CI for mean of paired per-scene differences.
    Resample SCENES (the independent unit), never pixels/ROIs within a scene."""
    if len(diffs) < 2: raise ValueError("need >=2 paired units")
    rng = random.Random(seed); n = len(diffs); means = []
    for _ in range(n_boot):
        means.append(sum(diffs[rng.randrange(n)] for _ in range(n))/n)
    means.sort()
    return {"mean": sum(diffs)/n, "n_units": n,
            "ci_lo": means[int(alpha/2*n_boot)],
            "ci_hi": means[int((1-alpha/2)*n_boot)-1],
            "seed": seed, "n_boot": n_boot}

def sign_flip_permutation_p(diffs):
    """Exact two-sided sign-flip permutation p for paired diffs (n<=20).
    Minimum achievable p = 2/2^n -- with n=8 scenes p>=0.0078, n=5 p>=0.0625
    (can NEVER reach 0.05: a structural false-negative/false-PASS guard)."""
    n = len(diffs)
    if n > 20: raise ValueError("use Monte-Carlo variant for n>20")
    obs = abs(sum(diffs)); cnt = 0
    for signs in itertools.product((1, -1), repeat=n):
        if abs(sum(s*d for s, d in zip(signs, diffs))) >= obs - 1e-12:
            cnt += 1
    return {"p_two_sided": cnt/2**n, "n_units": n, "min_possible_p": 2/2**n}

def contamination_audit(tuning_ids, holdout_ids, tuning_hashes=None,
                        holdout_hashes=None):
    """Exact-ID overlap + content-hash overlap (catches renamed copies).
    Near-duplicate (same scene, re-export) needs perceptual hash upstream;
    this layer only proves exact disjointness."""
    id_overlap = sorted(set(tuning_ids) & set(holdout_ids))
    hash_overlap = []
    if tuning_hashes is not None and holdout_hashes is not None:
        hash_overlap = sorted(set(tuning_hashes.values())
                              & set(holdout_hashes.values()))
    return {"id_overlap": id_overlap, "hash_overlap": hash_overlap,
            "clean_exact": not id_overlap and not hash_overlap}

def roi_placeholder_audit(rois):
    """rois: list of dicts {scene, x0,y0,x1,y1, source} in normalized coords.
    Flags: zero/negative area, out-of-frame, identical bbox across scenes
    (placeholder signature), source!='measured', coverage of frame."""
    flags = []
    boxes = {}
    for r in rois:
        w, h = r["x1"]-r["x0"], r["y1"]-r["y0"]
        if w <= 0 or h <= 0: flags.append((r["scene"], "ZERO_AREA"))
        if not (0 <= r["x0"] < r["x1"] <= 1 and 0 <= r["y0"] < r["y1"] <= 1):
            flags.append((r["scene"], "OUT_OF_FRAME"))
        if r.get("source") != "measured":
            flags.append((r["scene"], f"SOURCE_{r.get('source','MISSING')}"))
        boxes.setdefault((r["x0"], r["y0"], r["x1"], r["y1"]), []).append(r["scene"])
    for box, scenes in boxes.items():
        if len(scenes) > 1:
            flags.append(("+".join(map(str, scenes)), "IDENTICAL_BBOX_PLACEHOLDER?"))
    return {"flags": flags, "tainted": bool(flags),
            "badge_ceiling": "RELATIVE" if flags else "ABSOLUTE_CANDIDATE"}

def sha256_bytes(b): return hashlib.sha256(b).hexdigest()
