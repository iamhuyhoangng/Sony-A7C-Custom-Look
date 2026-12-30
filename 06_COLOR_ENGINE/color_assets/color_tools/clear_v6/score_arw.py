#!/usr/bin/env python3
import os,glob,json,csv,itertools
os.environ['PYTHONDONTWRITEBYTECODE']='1'
import numpy as np, rawpy
exec(open(os.path.expanduser('~/workspace/sandbox_clear_v6_lab/run_lab.py')).read().split('# ---------- synthetic patches')[0].split("cands={'v5':v5}")[0])
# load candidates from written cubes (exact shipped values)
cands={'v5':v5}
for k,name in [('v6A','HOANG_CLEAR_v6A_SoftDecast_33'),('v6B','HOANG_CLEAR_v6B_TrueNeutralClear_33'),('v6C','HOANG_CLEAR_v6C_SkinClean_Backlight_33')]:
    cands[k]=read_cube(f'{ROOT}/candidates/{name}.cube')
files=sorted(glob.glob('/tmp/a7c_v6_lab/*.ARW')); print('files',len(files),flush=True)
# accumulator per (wb,lut,strength): hist L 0-100 .1, hist coolC 0-120 .25, sums
import pickle
STATE='/tmp/a7c_v6_lab/acc.pkl'
acc=pickle.load(open(STATE,'rb')) if os.path.exists(STATE) else {}
def get(key):
    if key not in acc: acc[key]=dict(n=0,Lhist=np.zeros(1001),Chist=np.zeros(481),cool_n=0,
      shadow=np.zeros(3),shadow_n=0,mid=np.zeros(3),mid_n=0,coolC_sum=0.0,mag_n=0,mag_a=0.0)
    return acc[key]
def add(key,rgb):
    lab=rgb2lab(rgb); L,a,b=lab[:,0],lab[:,1],lab[:,2]; C=np.hypot(a,b); h=hue(lab)
    A=get(key); A['n']+=len(L)
    A['Lhist']+=np.histogram(np.clip(L,0,100),bins=1001,range=(0,100.1))[0]
    cool=(h>=105)&(h<=320)&(C>18)
    A['cool_n']+=int(cool.sum()); A['coolC_sum']+=float(C[cool].sum())
    A['Chist']+=np.histogram(np.clip(C[cool],0,120),bins=481,range=(0,120.25))[0]
    for nm,m in [('shadow',L<35),('mid',(L>=35)&(L<75))]:
        A[nm]+=np.array([a[m].sum(),b[m].sum(),C[m].sum()]); A[nm+'_n']+=int(m.sum())
    mag=((h>=305)|(h<=20))&(C>15)&(L<60); A['mag_n']+=int(mag.sum()); A['mag_a']+=float(a[mag].sum())
def pct(hist,p,scale):
    c=np.cumsum(hist); return float(np.searchsorted(c,p*c[-1])*scale)
for fi,path in enumerate(files):
    for wb,camera in [('AsShot',True),('Daylight',False)]:
        with rawpy.imread(path) as raw:
            img=raw.postprocess(use_camera_wb=camera,use_auto_wb=False,half_size=True,output_bps=8,no_auto_bright=True)
        pix=(img[::6,::6].reshape(-1,3).astype(float)/255)
        add((wb,'input',100),pix)
        for name,lut in cands.items():
            out=apply_lut(lut,pix)
            for s in [75,100]:
                add((wb,name,s),pix+(out-pix)*s/100)
    print(fi+1,os.path.basename(path),flush=True)
pickle.dump(acc,open(STATE,'wb'))
rows=[]
for (wb,name,s),A in sorted(acc.items()):
    p01,p05,p95=pct(A['Lhist'],.01,.1),pct(A['Lhist'],.05,.1),pct(A['Lhist'],.95,.1)
    rows.append(dict(wb=wb,lut=name,strength=s,pixels=A['n'],p01=round(p01,2),p05=round(p05,2),p95=round(p95,2),
      contrast_p95_p05=round(p95-p05,2),cool_frac_pct=round(100*A['cool_n']/A['n'],2),
      cool_C_mean=round(A['coolC_sum']/max(A['cool_n'],1),2),cool_C_p95=round(pct(A['Chist'],.95,.25),2),
      shadow_a=round(A['shadow'][0]/max(A['shadow_n'],1),2),shadow_b=round(A['shadow'][1]/max(A['shadow_n'],1),2),
      mid_a=round(A['mid'][0]/max(A['mid_n'],1),2),mid_b=round(A['mid'][1]/max(A['mid_n'],1),2),
      magenta_frac_pct=round(100*A['mag_n']/A['n'],2),magenta_a_mean=round(A['mag_a']/max(A['mag_n'],1),2)))
with open(f'{ROOT}/tables/arw30_scores.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
print(json.dumps(rows,indent=1))
