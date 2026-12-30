#!/usr/bin/env python3
import os,sys,json,csv,subprocess,shutil,hashlib
from concurrent.futures import ThreadPoolExecutor
os.environ['PYTHONDONTWRITEBYTECODE']='1'; sys.dont_write_bytecode=True
import numpy as np, rawpy
from PIL import Image, ImageOps
sys.path.insert(0,str(os.path.expanduser('~/workspace/sandbox_clear_v6_acr/tools')))
from compare_v5_vs_v6_grid import read_cube, apply_lut
# color helpers from lab run_lab (definitions only)
src=open(os.path.expanduser('~/workspace/sandbox_clear_v6_lab/run_lab.py')).read()
exec(src.split('# ---------- color ----------')[1].split('# ---------- cube ----------')[0])
CLI='/opt/hatch/bin/hatch_gws_cli'; TMP='/tmp/a7c_v6_pair_eval'
ROOT=os.path.expanduser('~/workspace/sandbox_clear_v6_acr')
FOLDERS={'loc':'1NptWHapC8XlSF-6-Fw29Oi72EBy9nkkX','jpg':'1B9_mU8Nz3v8mIGrqQ4k5HndtF_qQYnVR','finished':'167yYAE6JY7cFTW8T6NwHGdqtj_bmmQtF'}
def lst(fid):
    out=[];tok=None
    while True:
        p={"q":f"'{fid}' in parents and trashed=false","pageSize":1000,"fields":"nextPageToken,files(id,name,mimeType,size,md5Checksum)"}
        if tok:p['pageToken']=tok
        r=subprocess.run([CLI,'drive','files','list','--params',json.dumps(p)],capture_output=True,text=True)
        assert r.returncode==0,r.stdout+r.stderr
        d=json.loads(r.stdout);out+=d.get('files',[]);tok=d.get('nextPageToken')
        if not tok:break
    return out
def manifest():
    m={}
    for k,fid in FOLDERS.items():
        for f in lst(fid):
            if f['mimeType'].endswith('.folder'):continue
            m[f['id']]={'folder':k,'name':f['name'],'size':f.get('size'),'md5':f.get('md5Checksum')}
    return m
def download(fid,path):
    r=subprocess.run([CLI,'drive','files','get','--params',json.dumps({'fileId':fid,'alt':'media'}),'--output',path],capture_output=True,text=True)
    assert r.returncode==0 and os.path.getsize(path)>0,(r.stdout,r.stderr,path)
# accumulators
ACC={}
def get(key):
    return ACC.setdefault(key,dict(n=0,Lhist=np.zeros(1001),Chist=np.zeros(481),cool_n=0,coolC=0.0,
      shadow=np.zeros(2),shadow_n=0,neutral=np.zeros(2),neutral_n=0,mid=np.zeros(2),mid_n=0,mag_n=0,lab_sum=np.zeros(3)))
def add(key,rgb):
    lab=rgb2lab(rgb.reshape(-1,3));L,a,b=lab[:,0],lab[:,1],lab[:,2];C=np.hypot(a,b);h=hue(lab);A=get(key);A['n']+=len(L);A['lab_sum']+=lab.sum(0)
    A['Lhist']+=np.histogram(np.clip(L,0,100),bins=1001,range=(0,100.1))[0]
    cool=(h>=105)&(h<=320)&(C>18);A['cool_n']+=int(cool.sum());A['coolC']+=float(C[cool].sum())
    A['Chist']+=np.histogram(np.clip(C[cool],0,120),bins=481,range=(0,120.25))[0]
    for nm,m in [('shadow',L<35),('mid',(L>=35)&(L<75)),('neutral',(C<12)&(L>=35)&(L<90))]:
        A[nm]+=np.array([a[m].sum(),b[m].sum()]);A[nm+'_n']+=int(m.sum())
    A['mag_n']+=int((((h>=305)|(h<=20))&(C>15)&(L<60)).sum())
def pct(hist,p,scale):
    c=np.cumsum(hist);return float(np.searchsorted(c,p*c[-1])*scale) if c[-1] else 0.0
def row(key,A):
    p01,p05,p95=pct(A['Lhist'],.01,.1),pct(A['Lhist'],.05,.1),pct(A['Lhist'],.95,.1)
    r=dict(variant=key,pixels=A['n'],mean_L=round(A['lab_sum'][0]/A['n'],2),mean_a=round(A['lab_sum'][1]/A['n'],2),mean_b=round(A['lab_sum'][2]/A['n'],2),
      p01=p01,p05=p05,p95=p95,contrast_p95_p05=round(p95-p05,2),cool_frac_pct=round(100*A['cool_n']/A['n'],2),
      cool_C_mean=round(A['coolC']/max(A['cool_n'],1),2),cool_C_p95=pct(A['Chist'],.95,.25),magenta_frac_pct=round(100*A['mag_n']/A['n'],2))
    for nm in ['shadow','neutral','mid']:
        r[nm+'_a']=round(A[nm][0]/max(A[nm+'_n'],1),2);r[nm+'_b']=round(A[nm][1]/max(A[nm+'_n'],1),2);r[nm+'_frac_pct']=round(100*A[nm+'_n']/A['n'],1)
    return r

before=manifest(); json.dump(before,open('/tmp/manifest_before.json','w'))
loc={v['name'][:-4]:k for k,v in before.items() if v['folder']=='loc' and v['name'].endswith('.ARW')}
jpg={v['name'][:-4]:k for k,v in before.items() if v['folder']=='jpg' and v['name'].startswith('DSC') and v['name'].upper().endswith('.JPG')}
pairs=sorted(set(loc)&set(jpg)); print('ARW loc',len(loc),'OOC jpg DSC',len(jpg),'matched',len(pairs),flush=True)
finished=[(k,v['name']) for k,v in before.items() if v['folder']=='finished']
print('finished files',len(finished),flush=True)
luts={'v5':read_cube(os.path.expanduser('~/workspace/sandbox_gate02_unblock/full_repo_mirror/lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube'))}
for k,n in [('v6A','HOANG_CLEAR_v6A_SoftDecast_33'),('v6B','HOANG_CLEAR_v6B_TrueNeutralClear_33'),('v6C','HOANG_CLEAR_v6C_SkinClean_Backlight_33')]:
    luts[k]=read_cube(f'{ROOT}/cubes/{n}.cube')
os.makedirs(TMP,exist_ok=True)
verifier=[]; de_rows=[]; ooc_times={}
try:
    for i in range(0,len(pairs),4):
        batch=pairs[i:i+4]
        with ThreadPoolExecutor(8) as ex:
            list(ex.map(lambda c:(download(loc[c],f'{TMP}/{c}.ARW'),download(jpg[c],f'{TMP}/{c}.JPG')),batch))
        for code in batch:
            # verifier
            r=subprocess.run([sys.executable,os.path.expanduser('~/workspace/sandbox_gate02_unblock/intake_sandbox/verify_real_arw_jpg_pair.py'),f'{TMP}/{code}.ARW',f'{TMP}/{code}.JPG'],capture_output=True,text=True)
            try: v=json.loads(r.stdout)
            except Exception: v={'verdict':'ERROR','checks':[],'meta':{},'stderr':r.stderr[-500:]}
            checks=v.get('checks',[])
            verifier.append(dict(code=code,verdict=v.get('verdict'),
              warn=[c.get('name') for c in checks if c.get('status')=='WARN'],
              fail=[c.get('name') for c in checks if c.get('status')=='FAIL'],
              info=[c.get('name') for c in checks if c.get('status')=='INFO'],
              meta={k:v.get('meta',{}).get(k) for k in ('arw_orientation','jpg_orientation','arw_makernote_entries','jpg_makernote_entries','arw_subifd_count','jpg_subifd_count','orientation','datetime_original') if k in v.get('meta',{})}))
            # OOC
            with Image.open(f'{TMP}/{code}.JPG') as im:
                ex=im.getexif(); ooc_times[code]=str(ex.get(36867) or ex.get(306) or '')
                ooc=np.asarray(ImageOps.exif_transpose(im).convert('RGB')).astype(float)/255
            ooc_s=ooc[::8,::8]; add('OOC_JPG',ooc_s)
            ooc_lab=rgb2lab(ooc_s.reshape(-1,3))
            for wb,camera in [('AsShot',True),('Daylight',False)]:
                with rawpy.imread(f'{TMP}/{code}.ARW') as raw:
                    img=raw.postprocess(use_camera_wb=camera,use_auto_wb=False,half_size=True,output_bps=8,no_auto_bright=True)
                base=(img[::6,::6].astype(float)/255)
                # align OOC sample to base shape for dE
                with Image.fromarray((ooc*255).astype('uint8')) as oi:
                    ooc_al=np.asarray(oi.resize((base.shape[1],base.shape[0]),Image.BILINEAR)).astype(float)/255
                ooc_al_lab=rgb2lab(ooc_al.reshape(-1,3))
                add(f'RAW_input_{wb}',base)
                names=list(luts) if wb=='AsShot' else ['v5','v6B','v6C']
                for name in names:
                    out=apply_lut(luts[name],base,1.0)
                    for s in ([75,100] if wb=='AsShot' else [100]):
                        var=base+(out-base)*s/100
                        add(f'{name}_{s}_{wb}',var)
                        de=deltaE00(rgb2lab(var[::2,::2].reshape(-1,3)),rgb2lab(ooc_al[::2,::2].reshape(-1,3)))
                        de_rows.append(dict(code=code,wb=wb,variant=name,amount=s,dE00_mean_vs_OOC=round(float(de.mean()),3),dE00_median_vs_OOC=round(float(np.median(de)),3),dE00_p95_vs_OOC=round(float(np.percentile(de,95)),3)))
            print(code,verifier[-1]['verdict'],flush=True)
        for code in batch:
            os.remove(f'{TMP}/{code}.ARW');os.remove(f'{TMP}/{code}.JPG')
    # finished aggregate + EXIF time match attempt
    fin_times={}
    for i in range(0,len(finished),6):
        batch=finished[i:i+6]
        with ThreadPoolExecutor(6) as ex: list(ex.map(lambda fn:download(fn[0],f'{TMP}/fin_{fn[1]}'),batch))
        for fid,name in batch:
            p=f'{TMP}/fin_{name}'
            with Image.open(p) as im:
                ex=im.getexif(); fin_times[name]=str(ex.get(36867) or ex.get(306) or '')
                arr=np.asarray(ImageOps.exif_transpose(im).convert('RGB')).astype(float)/255
            add('FINISHED_HoanChinh',arr[::8,::8]); os.remove(p)
        print('finished batch',i//6+1,flush=True)
finally:
    shutil.rmtree(TMP,ignore_errors=True)
after=manifest()
read_ids=[loc[c] for c in pairs]+[jpg[c] for c in pairs]+[k for k,_ in finished]
md5_ok=sum(1 for i in read_ids if before[i]['md5']==after.get(i,{}).get('md5') and before[i]['size']==after.get(i,{}).get('size'))
rows=[row(k,ACC[k]) for k in ACC]
# aggregate dE of mean Lab vs OOC / finished
means={r['variant']:np.array([r['mean_L'],r['mean_a'],r['mean_b']]) for r in rows}
for r in rows:
    r['dE00_meanLab_vs_OOC']=round(float(deltaE00(means[r['variant']],means['OOC_JPG'])),3)
    r['dE00_meanLab_vs_FINISHED']=round(float(deltaE00(means[r['variant']],means['FINISHED_HoanChinh'])),3)
with open(f'{ROOT}/tables/pair20261224_metrics.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
with open(f'{ROOT}/tables/pair20261224_dE00_vs_OOC.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(de_rows[0]));w.writeheader();w.writerows(de_rows)
# per-variant dE summary
summ={}
for d in de_rows:
    summ.setdefault((d['wb'],d['variant'],d['amount']),[]).append(d)
de_summ=[dict(wb=k[0],variant=k[1],amount=k[2],pairs=len(v),
  dE00_mean=round(float(np.mean([x['dE00_mean_vs_OOC'] for x in v])),3),
  dE00_median_of_pair_medians=round(float(np.median([x['dE00_median_vs_OOC'] for x in v])),3)) for k,v in sorted(summ.items())]
with open(f'{ROOT}/tables/pair20261224_dE00_summary.csv','w',newline='') as f:
    w=csv.DictWriter(f,fieldnames=list(de_summ[0]));w.writeheader();w.writerows(de_summ)
json.dump(verifier,open(f'{ROOT}/logs/verifier_pairs.json','w'),indent=1,ensure_ascii=False)
meta=dict(arw_loc=len(loc),ooc_dsc=len(jpg),matched=len(pairs),finished_files=len(finished),
  finished_same_dsc_code=0,finished_exif_time_matches=sum(1 for t in fin_times.values() if t and t in set(ooc_times.values())),
  read_files=len(read_ids),md5_size_before_after_match=f'{md5_ok}/{len(read_ids)}',
  tmp_cleaned=not os.path.exists(TMP),verifier_counts={v:sum(1 for x in verifier if x['verdict']==v) for v in sorted(set(x['verdict'] for x in verifier))},
  de_summary=de_summ,metrics=rows)
json.dump(meta,open(f'{ROOT}/logs/pair_eval_summary.json','w'),indent=1,ensure_ascii=False)
print(json.dumps({k:meta[k] for k in meta if k not in ('metrics',)},indent=1,ensure_ascii=False))
for r in rows: print(r)
