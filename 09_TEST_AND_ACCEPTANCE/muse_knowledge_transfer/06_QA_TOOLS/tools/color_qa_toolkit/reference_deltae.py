"""Independent CIEDE2000 reference (stdlib only) + deliberate mutants.

Synthetic QA design aid for Phase22E. NOT an acceptance verdict on any
checkpoint. Oracle: Sharma/Wu/Dalal (2005) 34 supplementary pairs, as
republished at https://colorjs.io/tests/delta.html (accessed 2026-12-23).
kL=kC=kH=1.
"""
import math

# (L1,a1,b1, L2,a2,b2, expected_dE00) -- Sharma et al. supplementary data.
SHARMA34 = [
 (50,2.6772,-79.7751, 50,0,-82.7485, 2.0425),
 (50,3.1571,-77.2803, 50,0,-82.7485, 2.8615),
 (50,2.8361,-74.0200, 50,0,-82.7485, 3.4412),
 (50,-1.3802,-84.2814, 50,0,-82.7485, 1.0000),
 (50,-1.1848,-84.8006, 50,0,-82.7485, 1.0000),
 (50,-0.9009,-85.5211, 50,0,-82.7485, 1.0000),
 (50,0,0, 50,-1,2, 2.3669),
 (50,-1,2, 50,0,0, 2.3669),
 (50,2.4900,-0.0010, 50,-2.4900,0.0009, 7.1792),
 (50,2.4900,-0.0010, 50,-2.4900,0.0010, 7.1792),
 (50,2.4900,-0.0010, 50,-2.4900,0.0011, 7.2195),
 (50,2.4900,-0.0010, 50,-2.4900,0.0012, 7.2195),
 (50,-0.0010,2.4900, 50,0.0009,-2.4900, 4.8045),
 (50,-0.0010,2.4900, 50,0.0001,-2.4900, 4.8045),
 (50,-0.0010,2.4900, 50,0.0011,-2.4900, 4.7461),
 (50,2.5,0, 50,0,-2.5, 4.3065),
 (50,2.5,0, 73,25,-18, 27.1492),
 (50,2.5,0, 61,-5,29, 22.8977),
 (50,2.5,0, 56,-27,-3, 31.9030),
 (50,2.5,0, 58,24,15, 19.4535),
 (50,2.5,0, 50,3.1736,0.5854, 1.0000),
 (50,2.5,0, 50,3.2972,0, 1.0000),
 (50,2.5,0, 50,1.8634,0.5757, 1.0000),
 (50,2.5,0, 50,3.2592,0.3350, 1.0000),
 (60.2574,-34.0099,36.2677, 60.4626,-34.1751,39.4387, 1.2644),
 (63.0109,-31.0961,-5.8663, 62.8187,-29.7946,-4.0864, 1.2630),
 (61.2901,3.7196,-5.3901, 61.4292,2.2480,-4.9620, 1.8731),
 (35.0831,-44.1164,3.7933, 35.0232,-40.0716,1.5901, 1.8645),
 (22.7233,20.0904,-46.6940, 23.0331,14.9730,-42.5619, 2.0373),
 (36.4612,47.8580,18.3852, 36.2715,50.5065,21.2231, 1.4146),
 (90.8027,-2.0831,1.4410, 91.1528,-1.6435,0.0447, 1.4441),
 (90.9257,-0.5406,-0.9208, 88.6381,-0.8985,-0.7239, 1.5381),
 (6.7747,-0.2908,-2.4247, 5.8714,-0.0985,-2.2286, 0.6377),
 (2.0776,0.0795,-1.1350, 0.9033,-0.0636,-0.5514, 0.9082),
]
# Note: pairs 17-20 etc. above = 34 rows total (count asserted in tests).
# The 3 extra BYK yellow pairs on the source page are NOT Sharma34; excluded.

def ciede2000(lab1, lab2, mutant=None):
    """mutant: None or one of MUTANTS keys -- deliberate fault injection."""
    L1,a1,b1 = lab1; L2,a2,b2 = lab2
    for v in (L1,a1,b1,L2,a2,b2):
        if not math.isfinite(v):
            raise ValueError("non-finite Lab input")
    C1 = math.hypot(a1,b1); C2 = math.hypot(a2,b2)
    Cbar = (C1+C2)/2.0
    pow25_7 = 25.0**7
    G = 0.5*(1.0 - math.sqrt(Cbar**7/(Cbar**7+pow25_7)))
    if mutant == "G_omitted": G = 0.0
    if mutant == "G_sign": G = -G
    a1p = (1.0+G)*a1; a2p = (1.0+G)*a2
    C1p = math.hypot(a1p,b1); C2p = math.hypot(a2p,b2)
    def hue(ap,b):
        if ap == 0.0 and b == 0.0: return 0.0
        h = math.degrees(math.atan2(b,ap))
        return h+360.0 if h < 0 else h
    h1p = hue(a1p,b1); h2p = hue(a2p,b2)
    dLp = L2-L1; dCp = C2p-C1p
    if C1p*C2p == 0.0:
        dhp = 0.0
    else:
        dhp = h2p-h1p
        if mutant != "hue_wrap_omitted":
            if dhp > 180.0: dhp -= 360.0
            elif dhp < -180.0: dhp += 360.0
    dHp = 2.0*math.sqrt(C1p*C2p)*math.sin(math.radians(dhp)/2.0)
    Lbarp = (L1+L2)/2.0; Cbarp = (C1p+C2p)/2.0
    if C1p*C2p == 0.0:
        hbarp = h1p+h2p
    elif abs(h1p-h2p) <= 180.0:
        hbarp = (h1p+h2p)/2.0
    elif h1p+h2p < 360.0:
        hbarp = (h1p+h2p+360.0)/2.0
    else:
        hbarp = (h1p+h2p-360.0)/2.0
    if mutant == "mean_hue_naive": hbarp = (h1p+h2p)/2.0
    T = (1.0 - 0.17*math.cos(math.radians(hbarp-30.0))
         + 0.24*math.cos(math.radians(2.0*hbarp))
         + 0.32*math.cos(math.radians(3.0*hbarp+6.0))
         - 0.20*math.cos(math.radians(4.0*hbarp-63.0)))
    if mutant == "T_sign": T = 1.0 + (T-1.0)*-1.0
    dtheta_center = 257.0 if mutant == "RT_center_257" else 275.0
    dtheta = 30.0*math.exp(-(((hbarp-dtheta_center)/25.0)**2))
    Rc = 2.0*math.sqrt(Cbarp**7/(Cbarp**7+pow25_7))
    Sl = 1.0 + (0.015*(Lbarp-50.0)**2)/math.sqrt(20.0+(Lbarp-50.0)**2)
    Sc = 1.0 + 0.045*Cbarp
    Sh = 1.0 + 0.015*Cbarp*T
    if mutant == "Sc_Sh_swap": Sc, Sh = Sh, Sc
    if mutant == "Sc_const_typo": Sc = 1.0 + 0.054*Cbarp
    Rt = -math.sin(math.radians(2.0*dtheta))*Rc
    if mutant == "RT_omitted": Rt = 0.0
    if mutant == "RT_sign": Rt = -Rt
    xL = dLp/Sl; xC = dCp/Sc; xH = dHp/Sh
    if mutant == "dH_sign": xH = -xH  # only matters via RT cross term
    val = xL*xL + xC*xC + xH*xH + Rt*xC*xH
    if mutant == "cross_term_omitted": val = xL*xL + xC*xC + xH*xH
    if mutant == "sqrt_omitted": return val
    if mutant == "abs_dC": xC = abs(xC); val = xL*xL+xC*xC+xH*xH+Rt*xC*xH
    return math.sqrt(max(val, 0.0))

MUTANTS = ["G_omitted","G_sign","hue_wrap_omitted","mean_hue_naive","T_sign",
           "RT_center_257","RT_omitted","RT_sign","Sc_Sh_swap",
           "Sc_const_typo","dH_sign","cross_term_omitted","sqrt_omitted",
           "abs_dC"]

def mutant_report(tol=5e-5):
    """A mutant is 'killed' if any Sharma pair deviates > tol from expected.
    tol=5e-5: expected values are given to 4 decimals (rounding +-5e-5)."""
    rows = []
    for m in [None]+MUTANTS:
        errs = [abs(ciede2000((r[0],r[1],r[2]),(r[3],r[4],r[5]),mutant=m)-r[6])
                for r in SHARMA34]
        rows.append({"mutant": m or "REFERENCE", "max_err": max(errs),
                     "killed_at_tol": max(errs) > tol,
                     "pairs_over_tol": sum(e > tol for e in errs)})
    return rows

if __name__ == "__main__":
    for r in mutant_report():
        print(f"{r['mutant']:20s} max_err={r['max_err']:.6f} "
              f"pairs>{5e-5}: {r['pairs_over_tol']}/34 killed={r['killed_at_tol']}")
