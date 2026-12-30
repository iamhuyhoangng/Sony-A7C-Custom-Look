#!/usr/bin/env python3
"""Synthetic colour audit CLEAR v5/v6 — VM only, encoded-sRGB simulation.

NOT an Adobe/ACR render: patches are invented encoded-sRGB triplets pushed
through .cube LUTs (tetrahedral interp) directly. No camera profile, no
demosaic, no Adobe Amount semantics. Amount variants are linear blends
out = in + k*(LUT(in)-in) in encoded sRGB, labelled *_sim.
v5.1 identity is UNVERIFIED (no distinct v5.1 cube found; readiness
evidence conflicts on whether v5.1 == v5 cube @75) -> only a simulated
75% blend of the v5 cube is reported, never as "v5.1 render".
Camera Light: Adobe aesthetic reference confirmed for ILCE-7C, but it has
no cube here -> UNVERIFIED numeric, excluded from simulation.
No winner, no thresholds, no v7. Seed fixed; jitter replicates are NOT
independent samples (aggregates use per-patch medians first).
"""
import csv, hashlib, json, math, os, random, statistics as st
from pathlib import Path

SEED = 20261229
HUE_CHROMA_MIN = 8.0          # dh / chroma-retention eligibility: C_in and C_out >= 8
OUT = Path(__file__).resolve().parent
WS = Path.home() / "workspace"
CUBES = {
    "v5_100":            (WS/"phase20-final-verify/repo/lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube", 1.00),
    "v5_sim75_UNVERIFIED_v51": (WS/"phase20-final-verify/repo/lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube", 0.75),
    "v6A_100":           (WS/"sandbox_clear_v6_lab/candidates/HOANG_CLEAR_v6A_SoftDecast_33.cube", 1.00),
    "v6B_100":           (WS/"sandbox_clear_v6_lab/candidates/HOANG_CLEAR_v6B_TrueNeutralClear_33.cube", 1.00),
    "v6B75_sim":         (WS/"sandbox_clear_v6_lab/candidates/HOANG_CLEAR_v6B_TrueNeutralClear_33.cube", 0.75),
    "v6C_100":           (WS/"sandbox_clear_v6_lab/candidates/HOANG_CLEAR_v6C_SkinClean_Backlight_33.cube", 1.00),
}

# ---- base patches: name -> (category, encoded sRGB 0..1) -------------------
P = {}
def add(cat, **kw):
    for k, v in kw.items(): P[k] = (cat, tuple(x/255 for x in v))
add("skin", skin_light=(242,205,182), skin_medium=(214,164,130), skin_tan=(176,124,90),
    skin_cool_shade=(206,172,158), skin_sun=(232,172,128), skin_neck=(222,178,150),
    forehead_highlight=(250,224,202), cheek_highlight=(248,214,192))
add("makeup", foundation_light=(240,206,188), foundation_medium=(224,182,152),
    foundation_cool=(232,198,190), blush_pink=(238,158,164), blush_coral=(240,150,128),
    lips_red=(176,36,44), lips_pink=(214,110,130), lips_nude=(198,138,128),
    lips_magenta_pink=(196,72,118))
add("green", pine_sun=(96,140,74), pine_shade=(52,86,58), tea_hill=(112,162,84),
    tea_bright=(140,188,102), army_olive=(104,112,70), army_dark=(74,82,52))
add("scene", sky_blue=(110,166,214), sky_pale=(178,212,236), water_teal=(86,158,164),
    water_deep=(48,104,122), white_ao_dai=(246,244,240), white_ao_dai_shade=(214,216,220),
    wedding_dress=(250,248,244), wedding_dress_shadow=(206,204,208),
    flower_red=(198,52,58), flower_pink=(240,168,190), beige_cloth=(216,196,168),
    black_hair=(34,30,30), brown_hair=(84,58,44), backlight_rim=(252,232,204),
    sunset_skin_rim=(244,196,150), neutral_18=(128,128,128), neutral_50=(64,64,64),
    neutral_75=(192,192,192), neutral_white=(242,242,242))

# ---- variation model (applied to encoded patch BEFORE LUT) -----------------
def lin(c): return tuple((x/12.92 if x <= 0.04045 else ((x+0.055)/1.055)**2.4) for x in c)
def enc(c): return tuple((12.92*x if x <= 0.0031308 else 1.055*x**(1/2.4)-0.055) for x in c)
def clip(c): return tuple(min(1.0, max(0.0, x)) for x in c)
def vary(rgb, name):
    r, g, b = rgb
    if name == "base": return rgb
    if name in ("exp_p05", "exp_m05"):   # exposure in linear light
        f = 2**(0.5 if name == "exp_p05" else -0.5); return clip(enc(tuple(x*f for x in lin(rgb))))
    if name == "wb_warm":  return clip((r*1.08, g, b*0.90))
    if name == "wb_cool":  return clip((r*0.92, g, b*1.10))
    if name == "tint_magenta": return clip((r*1.04, g*0.94, b*1.04))
    if name == "tint_green":   return clip((r*0.96, g*1.06, b*0.96))
    if name in ("sat_p20", "sat_m20"):
        y = 0.2126*r+0.7152*g+0.0722*b; f = 1.2 if name == "sat_p20" else 0.8
        return clip(tuple(y+(x-y)*f for x in rgb))
    if name == "highlight_soft":  # soft shoulder above 0.75 encoded
        return tuple(x if x <= 0.75 else 0.75+0.25*(1-math.exp(-(x-0.75)/0.25)) for x in rgb)
    if name == "shadow_lift": return tuple(x+0.06*(1-x)**2 for x in rgb)
    raise ValueError(name)
VARIATIONS = ["base","exp_p05","exp_m05","wb_warm","wb_cool","tint_magenta",
              "tint_green","sat_p20","sat_m20","highlight_soft","shadow_lift"]

# ---- cube + tetrahedral ----------------------------------------------------
def load_cube(path):
    size, data = None, []
    for line in Path(path).read_text().splitlines():
        t = line.split()
        if not t or t[0].startswith("#"): continue
        if t[0] == "LUT_3D_SIZE": size = int(t[1])
        elif t[0][0].isdigit() or t[0][0] in "-.":
            try: data.append(tuple(float(x) for x in t[:3]))
            except ValueError: pass
    assert size and len(data) == size**3, (path, size, len(data))
    return size, data  # .cube order: R fastest
def lut_apply(lut, rgb):
    n, d = lut; s = n-1
    x, y, z = (min(0.999999, max(0.0, c))*s for c in rgb)
    i, j, k = int(x), int(y), int(z); fx, fy, fz = x-i, y-j, z-k
    def node(a, b, c): return d[(c*n+b)*n+a]
    c000, c111 = node(i,j,k), node(i+1,j+1,k+1)
    if fx >= fy >= fz:   pts = [(c000,1-fx),(node(i+1,j,k),fx-fy),(node(i+1,j+1,k),fy-fz),(c111,fz)]
    elif fx >= fz >= fy: pts = [(c000,1-fx),(node(i+1,j,k),fx-fz),(node(i+1,j,k+1),fz-fy),(c111,fy)]
    elif fz >= fx >= fy: pts = [(c000,1-fz),(node(i,j,k+1),fz-fx),(node(i+1,j,k+1),fx-fy),(c111,fy)]
    elif fy >= fx >= fz: pts = [(c000,1-fy),(node(i,j+1,k),fy-fx),(node(i+1,j+1,k),fx-fz),(c111,fz)]
    elif fy >= fz >= fx: pts = [(c000,1-fy),(node(i,j+1,k),fy-fz),(node(i,j+1,k+1),fz-fx),(c111,fx)]
    else:                pts = [(c000,1-fz),(node(i,j,k+1),fz-fy),(node(i,j+1,k+1),fy-fx),(c111,fx)]
    return tuple(sum(p[m]*w for p, w in pts) for m in range(3))

# ---- Lab / CIEDE2000 -------------------------------------------------------
def lab(rgb):
    r, g, b = lin(clip(rgb))
    X = (0.4124*r+0.3576*g+0.1805*b)/0.95047; Y = 0.2126*r+0.7152*g+0.0722*b
    Z = (0.0193*r+0.1192*g+0.9505*b)/1.08883
    f = lambda t: t**(1/3) if t > 0.008856 else 7.787*t+16/116
    fx, fy, fz = f(X), f(Y), f(Z)
    return (116*fy-16, 500*(fx-fy), 200*(fy-fz))
def de00(l1, l2):
    L1,a1,b1 = l1; L2,a2,b2 = l2
    C1, C2 = math.hypot(a1,b1), math.hypot(a2,b2); Cb = (C1+C2)/2
    G = 0.5*(1-math.sqrt(Cb**7/(Cb**7+25**7)))
    a1p, a2p = a1*(1+G), a2*(1+G)
    C1p, C2p = math.hypot(a1p,b1), math.hypot(a2p,b2)
    h = lambda ap,b: (math.degrees(math.atan2(b,ap)) % 360) if (ap or b) else 0.0
    h1p, h2p = h(a1p,b1), h(a2p,b2)
    dLp, dCp = L2-L1, C2p-C1p
    dhp = 0.0 if C1p*C2p == 0 else ((h2p-h1p+180) % 360)-180
    dHp = 2*math.sqrt(C1p*C2p)*math.sin(math.radians(dhp/2))
    Lbp, Cbp = (L1+L2)/2, (C1p+C2p)/2
    hbp = (h1p+h2p)/2 if abs(h1p-h2p) <= 180 else (h1p+h2p+360)/2 % 360
    if C1p*C2p == 0: hbp = h1p+h2p
    T = 1-0.17*math.cos(math.radians(hbp-30))+0.24*math.cos(math.radians(2*hbp)) \
        +0.32*math.cos(math.radians(3*hbp+6))-0.20*math.cos(math.radians(4*hbp-63))
    dt = 30*math.exp(-((hbp-275)/25)**2); Rc = 2*math.sqrt(Cbp**7/(Cbp**7+25**7))
    Sl = 1+0.015*(Lbp-50)**2/math.sqrt(20+(Lbp-50)**2); Sc = 1+0.045*Cbp; Sh = 1+0.015*Cbp*T
    Rt = -math.sin(math.radians(2*dt))*Rc
    return math.sqrt((dLp/Sl)**2+(dCp/Sc)**2+(dHp/Sh)**2+Rt*(dCp/Sc)*(dHp/Sh))

def main():
    rng = random.Random(SEED)
    luts, hashes = {}, {}
    for name, (path, amt) in CUBES.items():
        if path not in hashes: hashes[path] = hashlib.sha256(path.read_bytes()).hexdigest()
        luts[name] = (load_cube(path), amt)
    rows = []
    for pname, (cat, base) in P.items():
        for var in VARIATIONS:
            varied = vary(base, var)
            for rep in range(3):  # jitter replicates, NOT independent
                inp = varied if rep == 0 else clip(tuple(c+rng.uniform(-0.01,0.01) for c in varied))
                li = lab(inp); Ci = math.hypot(li[1], li[2]); hi = math.degrees(math.atan2(li[2], li[1])) % 360
                for vname, (lut, amt) in luts.items():
                    raw = lut_apply(lut, inp)
                    out = tuple(inp[m]+amt*(raw[m]-inp[m]) for m in range(3))
                    lo = lab(out); Co = math.hypot(lo[1], lo[2]); ho = math.degrees(math.atan2(lo[2], lo[1])) % 360
                    elig = Ci >= HUE_CHROMA_MIN and Co >= HUE_CHROMA_MIN
                    rows.append(dict(patch=pname, category=cat, variation=var, replicate=rep,
                        variant=vname, r_in=round(inp[0],4), g_in=round(inp[1],4), b_in=round(inp[2],4),
                        r_out=round(out[0],4), g_out=round(out[1],4), b_out=round(out[2],4),
                        L_in=round(li[0],2), a_in=round(li[1],2), b_lab_in=round(li[2],2),
                        L_out=round(lo[0],2), a_out=round(lo[1],2), b_lab_out=round(lo[2],2),
                        dE00=round(de00(li,lo),3), dL=round(lo[0]-li[0],2),
                        da=round(lo[1]-li[1],2), db=round(lo[2]-li[2],2),
                        dC=round(Co-Ci,2),
                        dh_deg=round(((ho-hi+180)%360)-180,2) if elig else "",
                        chroma_retention=round(Co/Ci,3) if Ci >= HUE_CHROMA_MIN else "",
                        clip_channels=sum(1 for c in out if c >= 0.999 or c <= 0.001),
                        boundary_channels=sum(1 for c in out if c >= 0.99 or c <= 0.01),
                        neutral_C_out=round(Co,2) if cat == "scene" and pname.startswith("neutral") else ""))
    with open(OUT/"synthetic_results.csv","w",newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    # makeup / green regression: base variation, rep0, delta vs v5_100
    base_rows = {(r["patch"],r["variant"]): r for r in rows if r["variation"]=="base" and r["replicate"]==0}
    reg = []
    for pname,(cat,_) in P.items():
        if cat not in ("skin","makeup","green"): continue
        v5 = base_rows[(pname,"v5_100")]
        for vname in CUBES:
            r = base_rows[(pname,vname)]
            reg.append(dict(patch=pname, category=cat, variant=vname, dE00=r["dE00"], dL=r["dL"],
                da=r["da"], db=r["db"], dC=r["dC"], dh_deg=r["dh_deg"],
                a_out=r["a_out"], b_lab_out=r["b_lab_out"],
                chroma_retention=r["chroma_retention"], clip_channels=r["clip_channels"],
                ddE00_vs_v5=round(r["dE00"]-v5["dE00"],3), dda_vs_v5=round(r["da"]-v5["da"],2),
                ddh_vs_v5=(round(r["dh_deg"]-v5["dh_deg"],2) if r["dh_deg"]!="" and v5["dh_deg"]!="" else "")))
    with open(OUT/"makeup_green_regression.csv","w",newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(reg[0])); w.writeheader(); w.writerows(reg)

    # gradients: hue continuity / smoothness / local contrast pairs
    ramps = {"skin_ramp":(P["skin_tan"][1],P["forehead_highlight"][1]),
             "green_ramp":(P["pine_shade"][1],P["tea_bright"][1]),
             "sky_ramp":(P["sky_blue"][1],P["sky_pale"][1]),
             "neutral_ramp":((0.05,)*3,(0.95,)*3),
             "lip_skin_ramp":(P["lips_red"][1],P["skin_light"][1])}
    grad = {}
    for rname,(c0,c1) in ramps.items():
        pts = [tuple(c0[m]+(c1[m]-c0[m])*t/16 for m in range(3)) for t in range(17)]
        for vname,(lut,amt) in luts.items():
            labs = [lab(tuple(p[m]+amt*(lut_apply(lut,p)[m]-p[m]) for m in range(3))) for p in pts]
            steps = [de00(labs[i],labs[i+1]) for i in range(16)]
            second = [math.dist([labs[i][m]-2*labs[i+1][m]+labs[i+2][m] for m in range(3)],[0,0,0]) for i in range(15)]
            grad.setdefault(vname,{})[rname] = dict(max_step=round(max(steps),2),
                step_ratio_max_median=round(max(steps)/st.median(steps),2) if st.median(steps)>0 else None,
                max_second_diff=round(max(second),2))
    pairs = [("lips_red","skin_light"),("lips_pink","skin_medium"),("blush_pink","skin_light"),
             ("foundation_light","skin_neck"),("wedding_dress","wedding_dress_shadow"),
             ("pine_sun","pine_shade"),("black_hair","skin_light"),("flower_pink","tea_hill")]
    contrast = {}
    for a,b in pairs:
        din = de00(lab(P[a][1]), lab(P[b][1]))
        for vname,(lut,amt) in luts.items():
            outs = [lab(tuple(p[m]+amt*(lut_apply(lut,p)[m]-p[m]) for m in range(3))) for p in (P[a][1],P[b][1])]
            contrast.setdefault(vname,{})[f"{a}__{b}"] = round(de00(*outs)/din,3)

    # aggregates: per-patch median over variations+replicates first (no pseudo-n)
    def agg(variant, cats=None):
        per = {}
        for r in rows:
            if r["variant"]!=variant or (cats and r["category"] not in cats): continue
            per.setdefault(r["patch"],[]).append(r)
        med = lambda key, rs: st.median([r[key] for r in rs if r[key]!=""]) if any(r[key]!="" for r in rs) else None
        out = {}
        for key in ("dE00","dL","da","db","dC","dh_deg","chroma_retention"):
            vals = [med(key,rs) for rs in per.values()]; vals=[v for v in vals if v is not None]
            out[key] = dict(median=round(st.median(vals),2),
                            p90=round(sorted(vals)[int(0.9*(len(vals)-1))],2)) if vals else None
        out["n_patches"] = len(per)
        out["clip_row_pct"] = round(100*sum(1 for r in rows if r["variant"]==variant and r["clip_channels"]>0)
                                    / max(1,sum(1 for r in rows if r["variant"]==variant)),2)
        out["boundary_row_pct"] = round(100*sum(1 for r in rows if r["variant"]==variant and r["boundary_channels"]>0)
                                    / max(1,sum(1 for r in rows if r["variant"]==variant)),2)
        return out
    summary = {v: {"all": agg(v), "skin_makeup": agg(v,{"skin","makeup"}), "green": agg(v,{"green"})}
               for v in CUBES}
    neutral = {v: round(st.median([r["neutral_C_out"] for r in rows if r["variant"]==v
                 and r["neutral_C_out"]!="" and r["variation"]=="base" and r["replicate"]==0]),3) for v in CUBES}
    meta = dict(seed=SEED, hue_chroma_min=HUE_CHROMA_MIN, n_patches=len(P), variations=VARIATIONS,
                rows=len(rows), cube_sha256={str(k):v for k,v in hashes.items()},
                summary=summary, neutral_C_out_median=neutral, gradients=grad, local_contrast_retention=contrast)
    (OUT/"synthetic_summary.json").write_text(json.dumps(meta,indent=1,ensure_ascii=False))
    print(json.dumps({v:{"all_dE00":summary[v]["all"]["dE00"],"skin_makeup_dE00":summary[v]["skin_makeup"]["dE00"],
        "skin_makeup_dh":summary[v]["skin_makeup"]["dh_deg"],"green_dh":summary[v]["green"]["dh_deg"],
        "green_dC":summary[v]["green"]["dC"],"clip_pct":summary[v]["all"]["clip_row_pct"],
        "neutral_C":neutral[v]} for v in CUBES},indent=1))
    print("rows",len(rows),"patches",len(P))
    write_md(meta, reg)

def write_md(m, reg):
    S = m["summary"]; V = list(CUBES)
    def t(v, grp, key): 
        x = S[v][grp][key]; return f"{x['median']} / {x['p90']}" if x else "—"
    lines = ["# Kiểm định màu tổng hợp CLEAR v5/v6 — VM only (29/12/2026)","",
      "> **Mô hình:** patch sRGB mã hoá tự chế → cube 33³ (nội suy tứ diện). **KHÔNG phải render Adobe/ACR**,",
      "> không profile máy, không Amount thật của Adobe. `*_sim75` = trộn tuyến tính 75% trong sRGB mã hoá.",
      "> **v5.1: UNVERIFIED** — không tìm thấy cube v5.1 riêng; evidence readiness còn mâu thuẫn danh tính",
      "> v5.1, nên chỉ báo `v5_sim75_UNVERIFIED_v51`, không gọi là render v5.1.",
      "> **Camera Light:** tham chiếu thẩm mỹ Adobe đã xác nhận cho ILCE-7C, nhưng không có cube →",
      "> **UNVERIFIED về số**, không nằm trong mô phỏng này. Không tuyên bố bản thắng, không ngưỡng thắng, không v7.","",
      f"Seed {m['seed']}; {m['n_patches']} patch gốc × {len(m['variations'])} biến thể × 3 replicate jitter (±0,01,",
      "**không** tính là mẫu độc lập — tổng hợp lấy median theo patch trước).",
      f"Δh và chroma retention chỉ tính khi C_in ≥ {m['hue_chroma_min']} và C_out ≥ {m['hue_chroma_min']} (CIELAB).",
      "Biến thể: exposure ±0,5EV (linear), WB ấm/lạnh, tint magenta/xanh, saturation ±20%, highlight shoulder, shadow lift — tất cả áp trước LUT.","",
      "## Tổng hợp (median / p90 theo patch)","",
      "| variant | ΔE00 all | ΔE00 da+makeup | Δh da+makeup (°) | ΔC da+makeup | Δh xanh (°) | ΔC xanh | clip % hàng | C trục trung tính |",
      "|---|---|---|---|---|---|---|---|---|"]
    for v in V:
        lines.append(f"| {v} | {t(v,'all','dE00')} | {t(v,'skin_makeup','dE00')} | {t(v,'skin_makeup','dh_deg')} | "
                     f"{t(v,'skin_makeup','dC')} | {t(v,'green','dh_deg')} | {t(v,'green','dC')} | "
                     f"{S[v]['all']['clip_row_pct']} | {m['neutral_C_out_median'][v]} |")
    lines += ["","ΔE00 nhỏ chỉ nghĩa gần patch gốc hơn, không nghĩa đẹp hơn. Δh âm trên da = xoay về phía đỏ/magenta;",
      "Δh dương trên xanh = xoay về phía xanh lá/cyan. Đọc kèm `makeup_green_regression.csv` (base, so v5_100).","",
      "## Gradient / liên tục hue (17 bước/ramp; max step ΔE00, tỉ lệ max/median, max đạo hàm bậc 2 Lab)","",
      "| variant | " + " | ".join(m["gradients"][V[0]]) + " |","|---|"+"---|"*5]
    for v in V:
        lines.append(f"| {v} | " + " | ".join(
            f"{g['max_step']} ({g['step_ratio_max_median']}×, {g['max_second_diff']})"
            for g in m["gradients"][v].values()) + " |")
    lines += ["","## Tương phản cục bộ (ΔE00 cặp sau/trước LUT, base)","",
      "| variant | " + " | ".join(m["local_contrast_retention"][V[0]]) + " |","|---|"+"---|"*8]
    for v in V:
        lines.append(f"| {v} | " + " | ".join(str(x) for x in m["local_contrast_retention"][v].values()) + " |")
    lines += ["","## Cube đã dùng (SHA-256)","","| file | sha256 |","|---|---|"]
    for p,h in m["cube_sha256"].items(): lines.append(f"| `{p}` | `{h}` |")
    lines += ["","## Giới hạn","",
      "- Patch tự chế, không phải ROI ảnh thật (không dùng ROI đã rút lại); không suy ra da/môi thật trên RAW.",
      "- Amount Adobe thật, base profile (Camera Portrait/Standard/Light) và render ACR vẫn UNVERIFIED ở đây;",
      "  gate Adobe trên PC + mắt anh chấm mù mới quyết, số này chỉ để sàng lọc hồi quy.",
      "- File: `synthetic_color_audit.py`, `synthetic_results.csv`, `makeup_green_regression.csv`, `synthetic_summary.json`."]
    (OUT/"COLOR_AUDIT_VI.md").write_text("\n".join(lines)+"\n")

if __name__ == "__main__":
    main()
