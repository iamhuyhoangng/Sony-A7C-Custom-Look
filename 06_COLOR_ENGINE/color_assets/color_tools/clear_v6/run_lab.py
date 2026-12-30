#!/usr/bin/env python3
import os, json, math, hashlib, csv, itertools
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import numpy as np
ROOT=os.path.expanduser('~/workspace/sandbox_clear_v6_lab')
V5=os.path.expanduser('~/workspace/phase20-final-verify/repo/lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube')
N=33
# ---------- color ----------
def srgb2lin(x):
    x=np.clip(x,0,1); return np.where(x<=0.04045,x/12.92,((x+0.055)/1.055)**2.4)
def lin2srgb(x):
    x=np.clip(x,0,None); return np.where(x<=0.0031308,12.92*x,1.055*np.power(x,1/2.4)-0.055)
M=np.array([[0.4124564,0.3575761,0.1804375],[0.2126729,0.7151522,0.0721750],[0.0193339,0.1191920,0.9503041]])
Mi=np.linalg.inv(M); W=np.array([0.95047,1.0,1.08883])
def rgb2lab(rgb):
    rgb=np.asarray(rgb,dtype=float); xyz=srgb2lin(rgb)@M.T; t=xyz/W
    f=np.where(t>0.008856,np.cbrt(np.maximum(t,0)),7.787*t+16/116)
    return np.stack([116*f[...,1]-16,500*(f[...,0]-f[...,1]),200*(f[...,1]-f[...,2])],axis=-1)
def lab2rgb(lab):
    lab=np.asarray(lab,dtype=float); fy=(lab[...,0]+16)/116; fx=fy+lab[...,1]/500; fz=fy-lab[...,2]/200
    def inv(f): return np.where(f**3>0.008856,f**3,(f-16/116)/7.787)
    xyz=np.stack([inv(fx),inv(fy),inv(fz)],axis=-1)*W
    return lin2srgb(xyz@Mi.T)
def deltaE00(l1,l2):
    L1,a1,b1=l1[...,0],l1[...,1],l1[...,2]; L2,a2,b2=l2[...,0],l2[...,1],l2[...,2]
    C1=np.hypot(a1,b1);C2=np.hypot(a2,b2);Cb=(C1+C2)/2
    G=.5*(1-np.sqrt(Cb**7/(Cb**7+25**7))); a1p=(1+G)*a1;a2p=(1+G)*a2
    C1p=np.hypot(a1p,b1);C2p=np.hypot(a2p,b2)
    h1p=np.degrees(np.arctan2(b1,a1p))%360;h2p=np.degrees(np.arctan2(b2,a2p))%360
    dLp=L2-L1;dCp=C2p-C1p
    dhp=np.where(C1p*C2p==0,0,np.where(np.abs(h2p-h1p)<=180,h2p-h1p,np.where(h2p-h1p>180,h2p-h1p-360,h2p-h1p+360)))
    dHp=2*np.sqrt(C1p*C2p)*np.sin(np.radians(dhp)/2)
    Lbp=(L1+L2)/2;Cbp=(C1p+C2p)/2
    hbp=np.where(C1p*C2p==0,h1p+h2p,np.where(np.abs(h1p-h2p)<=180,(h1p+h2p)/2,np.where(h1p+h2p<360,(h1p+h2p+360)/2,(h1p+h2p-360)/2)))
    T=1-.17*np.cos(np.radians(hbp-30))+.24*np.cos(np.radians(2*hbp))+.32*np.cos(np.radians(3*hbp+6))-.20*np.cos(np.radians(4*hbp-63))
    dt=30*np.exp(-(((hbp-275)/25)**2)); Rc=2*np.sqrt(Cbp**7/(Cbp**7+25**7))
    Sl=1+.015*(Lbp-50)**2/np.sqrt(20+(Lbp-50)**2);Sc=1+.045*Cbp;Sh=1+.015*Cbp*T
    Rt=-np.sin(np.radians(2*dt))*Rc
    return np.sqrt((dLp/Sl)**2+(dCp/Sc)**2+(dHp/Sh)**2+Rt*(dCp/Sc)*(dHp/Sh))
def hue(lab): return np.degrees(np.arctan2(lab[...,2],lab[...,1]))%360
def angdiff(a,b): return (a-b+180)%360-180
def smoothstep(a,b,x):
    t=np.clip((x-a)/(b-a),0,1); return t*t*(3-2*t)
def sector_weight(h,centers,width):
    w=np.zeros_like(h)
    for c in centers: w=np.maximum(w,np.exp(-0.5*(angdiff(h,c)/width)**2))
    return w
# ---------- cube ----------
def read_cube(path):
    vals=[]
    for line in open(path):
        p=line.split()
        if len(p)==3:
            try: vals.append([float(x) for x in p])
            except: pass
    a=np.array(vals); assert a.shape==(N**3,3),a.shape
    return a.reshape(N,N,N,3) # B,G,R ; R fastest
def write_cube(path,lut,title):
    with open(path,'w') as f:
        f.write(f'TITLE "{title}"\n# Sandbox candidate derived in Lab from HOANG CLEAR v5; not frozen S8/v5. Encoded sRGB 33^3.\nLUT_3D_SIZE 33\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n')
        for rgb in lut.reshape(-1,3): f.write('%.7f %.7f %.7f\n'%tuple(np.clip(rgb,0,1)))
def apply_lut(lut,rgb):
    rgb=np.clip(np.asarray(rgb,dtype=float),0,1); shape=rgb.shape; x=rgb.reshape(-1,3)*(N-1)
    i0=np.floor(x).astype(int); i0=np.minimum(i0,N-2); fr=x-i0
    # lut axes B,G,R ; input channels R,G,B
    out=np.zeros((len(x),3))
    for db,dg,dr in itertools.product([0,1],repeat=3):
        w=((fr[:,2] if db else 1-fr[:,2])*(fr[:,1] if dg else 1-fr[:,1])*(fr[:,0] if dr else 1-fr[:,0]))[:,None]
        out+=w*lut[i0[:,2]+db,i0[:,1]+dg,i0[:,0]+dr]
    return out.reshape(shape)
# input grid
ax=np.linspace(0,1,N); BB,GG,RR=np.meshgrid(ax,ax,ax,indexing='ij'); GRID=np.stack([RR,GG,BB],axis=-1)
v5=read_cube(V5)
lab_in=rgb2lab(GRID); lab_v5=rgb2lab(v5)
# ---------- candidate transform ----------
def build(kind):
    lab=lab_v5.copy(); Li,ai,bi=lab_in[...,0],lab_in[...,1],lab_in[...,2]
    Lo,ao,bo=lab[...,0],lab[...,1],lab[...,2]
    Ci=np.hypot(ai,bi); Co=np.hypot(ao,bo); hi=hue(lab_in); ho=hue(lab)
    # distance-from-gray gate: exact gray untouched, smooth onset
    gate=smoothstep(1.5,10,Ci)
    # blue/cyan/green sector (Lab hue: green~140 cyan~200 blue~285)
    cool=sector_weight(ho,[135,175,205,250,290],38)
    midhigh=smoothstep(18,45,Co)*(1-0.35*smoothstep(85,110,Co))
    lightw=0.45+0.55*smoothstep(25,65,Lo)
    if kind=='A': cool_cut=0.15; negb_keep=0.55; pink=0.35; purple=0.25
    elif kind=='B': cool_cut=0.27; negb_keep=0.27; pink=0.62; purple=0.45
    else: cool_cut=0.27; negb_keep=0.30; pink=0.68; purple=0.78
    scale=1-cool_cut*cool*midhigh*lightw*gate
    # v6B/C: also compress chroma excess over input in cool sector (natural, not electric)
    if kind in 'BC':
        excess=np.maximum(Co-Ci*1.08,0); target=Co-excess*0.55*cool*gate
        scale=np.minimum(scale,target/np.maximum(Co,1e-9))
    ao2=ao*scale; bo2=bo*scale
    # negative delta-b (cool pull) reduction, strongest low/mid chroma midtones; brings -3.7 toward -1.0 in B
    db=bo2-bi; neg=np.minimum(db,0)
    bw=gate*(1-smoothstep(35,70,Ci))*smoothstep(12,35,Lo)*(1-smoothstep(82,96,Lo))
    bo2=bo2-neg*bw*(1-negb_keep)
    # pink/magenta: reduce positive delta-a in skin/red/magenta hues; warm skin slightly (+b)
    skin=sector_weight(ho,[35,50],26)*smoothstep(20,40,Lo)*(1-smoothstep(88,97,Lo))
    mag=sector_weight(ho,[330,350,315],30)
    da=ao2-ai; pos=np.maximum(da,0)
    ao2=ao2-pos*gate*(pink*skin+purple*mag*(0.4+0.6*(1-smoothstep(25,60,Lo))))
    # if v5 pushed skin hue toward magenta (hue below input), rotate a/b back partway toward input direction
    warm=skin*gate*(0.010 if kind=='A' else 0.018)
    ao2=ao2*(1-warm); bo2=bo2+np.abs(ao)*warm*0.8
    lab2=np.stack([Lo,ao2,bo2],axis=-1)
    rgb=lab2rgb(lab2)
    # gamut: scale chroma toward neutral same L where needed (few iterations)
    for _ in range(8):
        bad=np.any((rgb<-1e-6)|(rgb>1+1e-6),axis=-1)
        if not bad.any(): break
        lab2[bad,1]*=0.92; lab2[bad,2]*=0.92; rgb=lab2rgb(lab2)
    rgb=np.clip(rgb,0,1)
    # enforce own-channel monotonicity along each input axis (tiny Lab-roundtrip reversals)
    for _ in range(4):
        rgb[...,2]=np.maximum.accumulate(rgb[...,2],axis=0)
        rgb[...,1]=np.maximum.accumulate(rgb[...,1],axis=1)
        rgb[...,0]=np.maximum.accumulate(rgb[...,0],axis=2)
    rgb=np.clip(rgb,0,1)
    # exact gray axis = v5 gray
    gray=(GRID[...,0]==GRID[...,1])&(GRID[...,1]==GRID[...,2])
    rgb[gray]=v5[gray]; rgb[0,0,0]=0
    return rgb
cands={'v5':v5}
for k,name in [('A','HOANG_CLEAR_v6A_SoftDecast_33'),('B','HOANG_CLEAR_v6B_TrueNeutralClear_33'),('C','HOANG_CLEAR_v6C_SkinClean_Backlight_33')]:
    lut=build(k); cands['v6'+k]=lut
    write_cube(f'{ROOT}/candidates/{name}.cube',lut,name+' sandbox candidate')
# ---------- verification ----------
def verify(lut):
    gray=np.stack([ax,ax,ax],axis=-1); gout=apply_lut(lut,gray); glab=rgb2lab(gout)
    mono=0; worst=0
    for axis in range(3):
        d=np.diff(lut,axis=axis)
        # channel corresponding to axis: axes B,G,R -> channels 2,1,0; count decreases in own channel
        own=d[...,2-axis]; mono+=int((own<-1e-7).sum()); worst=min(worst,float(own.min()))
    neigh=max(float(np.abs(np.diff(lut,axis=a)).max()) for a in range(3))
    return dict(gray_max_abs_a=float(np.abs(glab[:,1]).max()),gray_max_abs_b=float(np.abs(glab[:,2]).max()),
      black=[float(x) for x in lut[0,0,0]],white=[float(x) for x in lut[-1,-1,-1]],
      finite=bool(np.isfinite(lut).all()),range=[float(lut.min()),float(lut.max())],
      own_channel_mono_violations=mono,worst_own_step=worst,max_neighbor_delta=neigh,
      clipped_nodes=int(((lut<=0)|(lut>=1)).any(axis=-1).sum()))
ver={k:verify(v) for k,v in cands.items()}
# ---------- synthetic patches ----------
checker=[('Dark Skin',(115,82,68)),('Light Skin',(194,150,130)),('Blue Sky',(98,122,157)),('Foliage',(87,108,67)),('Blue Flower',(133,128,177)),('Bluish Green',(103,189,170)),('Orange',(214,126,44)),('Purplish Blue',(80,91,166)),('Moderate Red',(193,90,99)),('Purple',(94,60,108)),('Yellow Green',(157,188,64)),('Orange Yellow',(224,163,46)),('Blue',(56,61,150)),('Green',(70,148,73)),('Red',(175,54,60)),('Yellow',(231,199,31)),('Magenta',(187,86,149)),('Cyan',(8,133,161)),('White',(243,243,243)),('Neutral 8',(200,200,200)),('Neutral 6.5',(160,160,160)),('Neutral 5',(122,122,122)),('Neutral 3.5',(85,85,85)),('Black',(52,52,52))]
skin=[]
for temp,mult in [('cool_shade',(0.92,0.98,1.10)),('warm_sun',(1.08,1.0,0.88))]:
    for lvl,base in [('shadow',(128,88,70)),('mid',(198,146,116)),('highlight',(238,190,158))]:
        skin.append((f'Asian skin {lvl} {temp}',tuple(min(255,round(c*m)) for c,m in zip(base,mult))))
sweep=[]
for hname,rgb0 in [('green',(40,160,60)),('cyan-green',(30,170,130)),('cyan',(20,150,180)),('blue',(45,85,190)),('violet-blue',(90,70,180))]:
    base=np.array(rgb0)/255; gray=np.array([base.mean()]*3)
    for s in [0.35,0.65,1.0]:
        for v in [0.55,0.9]:
            c=np.clip((gray+(base-gray)*s)*v/ max(base.max(),1e-9)*0.9,0,1)
            sweep.append((f'{hname} sat{s} val{v}',tuple(round(x*255) for x in c)))
def patch_rows(patches,group):
    rows=[]; rgb=np.array([p[1] for p in patches])/255; li=rgb2lab(rgb)
    for name,lut in cands.items():
        lo=rgb2lab(apply_lut(lut,rgb))
        for i,(pname,_) in enumerate(patches):
            Ci,Co=np.hypot(*li[i,1:]),np.hypot(*lo[i,1:])
            rows.append(dict(group=group,patch=pname,lut=name,L_in=round(li[i,0],2),dL=round(lo[i,0]-li[i,0],2),
              da=round(lo[i,1]-li[i,1],2),db=round(lo[i,2]-li[i,2],2),dC=round(Co-Ci,2),
              dC_pct=round(100*(Co-Ci)/max(Ci,1e-9),1),dh=round(float(angdiff(hue(lo[i]),hue(li[i]))),2),
              dE00=round(float(deltaE00(li[i],lo[i])),2),C_out=round(Co,2),h_out=round(float(hue(lo[i])),1)))
    return rows
rows=patch_rows(checker,'ColorChecker24')+patch_rows(skin,'AsianSkin')+patch_rows(sweep,'CoolSweep')
with open(f'{ROOT}/tables/synthetic_patches.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
# node anatomy: where v5 boosts cool chroma / pink
Ci=np.hypot(lab_in[...,1],lab_in[...,2]);Co=np.hypot(lab_v5[...,1],lab_v5[...,2]);ho=hue(lab_v5)
def node_stats(mask,label):
    if mask.sum()==0: return dict(band=label,nodes=0)
    dC=(Co-Ci)[mask]; da=(lab_v5[...,1]-lab_in[...,1])[mask]; db=(lab_v5[...,2]-lab_in[...,2])[mask]
    return dict(band=label,nodes=int(mask.sum()),dC_mean=round(float(dC.mean()),2),dC_p90=round(float(np.percentile(dC,90)),2),
      dC_max=round(float(dC.max()),2),da_mean=round(float(da.mean()),2),db_mean=round(float(db.mean()),2),db_min=round(float(db.min()),2))
anatomy=[]
for label,h0,h1 in [('green 110-170',110,170),('cyan-green 170-205',170,205),('cyan/blue 205-270',205,270),('blue/violet 270-320',270,320),('magenta/purple 320-360',320,360),('red/skin 0-70',0,70)]:
    m=(ho>=h0)&(ho<h1)&(Ci>15)&(lab_in[...,0]>20)&(lab_in[...,0]<90)
    anatomy.append(node_stats(m,label))
    m2=m&(Ci>35); anatomy.append(node_stats(m2,label+' C>35'))
# midtone negative db worst nodes summary by L band low chroma
for l0,l1 in [(20,40),(40,60),(60,80)]:
    m=(lab_in[...,0]>=l0)&(lab_in[...,0]<l1)&(Ci>3)&(Ci<35)
    anatomy.append(node_stats(m,f'low-mid chroma L{l0}-{l1}'))
with open(f'{ROOT}/tables/v5_node_anatomy.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(anatomy[0]));w.writeheader();w.writerows(anatomy)
# sunset/pine synthetic weighted patches
scene=[('warm sky peach',(246,178,128),3),('sunset orange',(232,128,72),2),('warm skin',(214,158,124),3),('white dress warm',(244,236,226),2),('pine dark',(48,82,54),3),('pine sunlit',(96,138,74),3),('blue sky',(104,150,196),2),('shade neutral',(150,152,154),2),('magenta flower',(188,92,150),1)]
srgb=np.array([s[1] for s in scene])/255; wts=np.array([s[2] for s in scene],dtype=float); wts/=wts.sum()
scene_rows=[]
v5lab=rgb2lab(apply_lut(v5,srgb))
for name,lut in cands.items():
    lo=rgb2lab(apply_lut(lut,srgb)); li=rgb2lab(srgb)
    scene_rows.append(dict(lut=name,weighted_dE00_vs_input=round(float((deltaE00(li,lo)*wts).sum()),2),
      weighted_dE00_vs_v5=round(float((deltaE00(v5lab,lo)*wts).sum()),2),
      warm_chroma_retention_pct=round(100*float(np.hypot(lo[0,1],lo[0,2])/np.hypot(v5lab[0,1],v5lab[0,2])),1),
      pine_chroma_retention_pct=round(100*float(np.hypot(lo[5,1],lo[5,2])/np.hypot(v5lab[5,1],v5lab[5,2])),1),
      skin_da=round(float(lo[2,1]-li[2,1]),2),skin_db=round(float(lo[2,2]-li[2,2]),2)))
with open(f'{ROOT}/tables/sunset_pine_synthetic.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(scene_rows[0]));w.writeheader();w.writerows(scene_rows)
json.dump(dict(verify=ver,anatomy=anatomy,scene=scene_rows),open(f'{ROOT}/tables/synthetic_summary.json','w'),indent=1)
print(json.dumps(dict(verify=ver,anatomy=anatomy,scene=scene_rows),indent=1))
# key patch comparison print
for r in rows:
    if r['patch'] in ('Blue Sky','Foliage','Bluish Green','Cyan','Green','Blue','Magenta','Purple','Light Skin','Dark Skin') or 'Asian skin mid' in r['patch']:
        print(r)
