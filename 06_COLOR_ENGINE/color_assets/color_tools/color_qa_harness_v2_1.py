#!/usr/bin/env python3
"""Phase 22C colour-QA harness v2.1 (NumPy vectorised).

Backward-compatible Level-C contract patch: field_diagnostic C01..C99,
arbitrary named variants sharing one reference, relative paths, and dynamic
Evidence A/B/C labels. DeltaE00/byte-check/preprocessing/crop math unchanged.

Offline/read-only inputs. No auto-exposure, auto-WB, histogram stretch,
resize, auto-orient or colour correction. Manifest v2 locks, per scene/look,
Target/Reference + Baseline + Candidate files, byte-verified ICC/EXIF/size/
bit-depth, split, evidence level and normalized ROIs before scoring.
"""
from __future__ import annotations
import argparse, base64, csv, hashlib, html, io, json, math, re, statistics, struct, tempfile
from pathlib import Path
import numpy as np
from PIL import Image

EVIDENCE={"A":"LEVEL A SONY IMAGING EDGE RENDER","B":"LEVEL B OFFLINE SIMULATION CANDIDATE","C":"LEVEL C REAL CAMERA ILCE-7C FW2.03 JPEG"}
EVIDENCE_DEFINITION={"A":"Sony Imaging Edge Desktop Edit render","B":"Offline engine simulation render","C":"Original JPEG from ILCE-7C FW 2.03"}
ROI_CATEGORIES=["face_skin","eyes_hair","white_dress","greenery_pine_forest","sky","backlight","highlight","shadow"]
CROP_CATEGORIES=["face_skin","eyes_hair","white_dress","sky","greenery_pine_forest"]
SPACES={"sRGB":((0.64,0.33),(0.30,0.60),(0.15,0.06),"srgb"),
"Display P3":((0.680,0.320),(0.265,0.690),(0.150,0.060),"srgb"),
"Adobe RGB (1998)":((0.64,0.33),(0.21,0.71),(0.15,0.06),"gamma2.2")}
D65=np.array([0.95047,1.0,1.08883],dtype=np.float64)
LOCK={"auto_exposure":False,"auto_wb":False,"histogram_stretch":False,"resize":False}

def sha256(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def _matrix(space):
 prim,transfer=SPACES[space][:3],SPACES[space][3]
 cols=[]
 for x,y in prim:cols.append([x/y,1.0,(1-x-y)/y])
 cols=np.array(cols).T; scales=np.linalg.solve(cols,D65)
 return cols*scales[None,:],transfer

def rgb_to_lab(rgb,space="sRGB"):
 """Vectorised RGB float array [...,3] 0..1 -> CIELAB D65."""
 a=np.asarray(rgb,dtype=np.float64)
 m,transfer=_matrix(space)
 lin=np.power(a,2.2) if transfer=="gamma2.2" else np.where(a<=0.04045,a/12.92,((a+0.055)/1.055)**2.4)
 xyz=(lin@m.T)/D65
 f=np.where(xyz>216/24389,np.cbrt(np.maximum(xyz,0)),(24389/27*xyz+16)/116)
 return np.stack([116*f[...,1]-16,500*(f[...,0]-f[...,1]),200*(f[...,1]-f[...,2])],axis=-1)

def delta_e00(l1,l2):
 """Vectorised CIEDE2000 for Lab arrays [...,3]."""
 l1=np.asarray(l1,dtype=np.float64);l2=np.asarray(l2,dtype=np.float64)
 L1,a1,b1=np.moveaxis(l1,-1,0);L2,a2,b2=np.moveaxis(l2,-1,0)
 C1=np.hypot(a1,b1);C2=np.hypot(a2,b2);Cb=(C1+C2)/2
 G=.5*(1-np.sqrt(Cb**7/(Cb**7+25**7)))
 a1p=(1+G)*a1;a2p=(1+G)*a2;C1p=np.hypot(a1p,b1);C2p=np.hypot(a2p,b2)
 h1=np.degrees(np.arctan2(b1,a1p))%360;h2=np.degrees(np.arctan2(b2,a2p))%360
 h1=np.where((a1p==0)&(b1==0),0,h1);h2=np.where((a2p==0)&(b2==0),0,h2)
 dLp=L2-L1;dCp=C2p-C1p
 dhp=np.where(C1p*C2p==0,0,np.where(np.abs(h2-h1)<=180,h2-h1,np.where(h2-h1>180,h2-h1-360,h2-h1+360)))
 dHp=2*np.sqrt(C1p*C2p)*np.sin(np.radians(dhp/2));Lbp=(L1+L2)/2;Cbp=(C1p+C2p)/2
 hbp=np.where(C1p*C2p==0,h1+h2,np.where(np.abs(h1-h2)<=180,(h1+h2)/2,np.where(h1+h2<360,(h1+h2+360)/2,(h1+h2-360)/2)))
 T=1-.17*np.cos(np.radians(hbp-30))+.24*np.cos(np.radians(2*hbp))+.32*np.cos(np.radians(3*hbp+6))-.20*np.cos(np.radians(4*hbp-63))
 dtheta=30*np.exp(-((hbp-275)/25)**2);Rc=2*np.sqrt(Cbp**7/(Cbp**7+25**7))
 Sl=1+.015*(Lbp-50)**2/np.sqrt(20+(Lbp-50)**2);Sc=1+.045*Cbp;Sh=1+.015*Cbp*T
 Rt=-np.sin(np.radians(2*dtheta))*Rc
 return np.sqrt((dLp/Sl)**2+(dCp/Sc)**2+(dHp/Sh)**2+Rt*(dCp/Sc)*(dHp/Sh))

def inspect_image_bytes(p):
 """Read actual embedded ICC, dimensions, EXIF orientation, bit depth."""
 p=Path(p);data=p.read_bytes();icc=None;orientation=None;bit_depth=None;fmt=None
 if data[:8]==b'\x89PNG\r\n\x1a\n':
  fmt='PNG';i=8
  while i+12<=len(data):
   ln=struct.unpack('>I',data[i:i+4])[0];typ=data[i+4:i+8];chunk=data[i+8:i+8+ln]
   if typ==b'IHDR':bit_depth=chunk[8]
   elif typ==b'iCCP':
    z=chunk.find(b'\x00');icc=chunk[z+2:] if z>=0 else chunk
    try:
     import zlib;icc=zlib.decompress(icc)
    except Exception:pass
   elif typ==b'eXIf':orientation=_exif_orientation(chunk)
   i+=12+ln
   if typ==b'IEND':break
 elif data[:2]==b'\xff\xd8':
  fmt='JPEG';i=2;parts={}
  while i+4<=len(data):
   if data[i]!=0xff:i+=1;continue
   marker=data[i+1]
   if marker in (0xd8,0xd9) or 0xd0<=marker<=0xd7:i+=2;continue
   ln=struct.unpack('>H',data[i+2:i+4])[0];seg=data[i+4:i+2+ln]
   if marker==0xe2 and seg.startswith(b'ICC_PROFILE\x00'):parts[seg[12]]=seg[14:]
   elif marker==0xe1 and seg.startswith(b'Exif\x00\x00'):orientation=_exif_orientation(seg[6:])
   elif marker in range(0xc0,0xd0) and marker not in (0xc4,0xc8,0xcc):bit_depth=seg[0]
   i+=2+ln
   if marker==0xda:break
  if parts:icc=b''.join(parts[k] for k in sorted(parts))
 with Image.open(p) as im:
  w,h=im.size;fmt=fmt or im.format
  if icc is None:icc=im.info.get('icc_profile')
  if orientation is None:
   try:orientation=im.getexif().get(274)
   except Exception:orientation=None
  if bit_depth is None:
   bit_depth={'1':1,'L':8,'P':8,'RGB':8,'RGBA':8,'CMYK':8,'I;16':16,'I':32,'F':32}.get(im.mode,8)
 return {'format':fmt,'width':w,'height':h,'bit_depth':int(bit_depth),
  'exif_orientation':int(orientation) if orientation else 1,
  'icc_present':bool(icc),'icc_sha256':hashlib.sha256(icc).hexdigest() if icc else None,
  'icc_bytes':len(icc) if icc else 0}

def _exif_orientation(tiff):
 try:
  endian='<' if tiff[:2]==b'II' else '>'
  ifd=struct.unpack(endian+'I',tiff[4:8])[0];n=struct.unpack(endian+'H',tiff[ifd:ifd+2])[0]
  for k in range(n):
   e=tiff[ifd+2+12*k:ifd+14+12*k];tag,typ,cnt=struct.unpack(endian+'HHI',e[:8])
   if tag==274:return struct.unpack(endian+'H',e[8:10])[0]
 except Exception:return None
 return None

def load_rgb(p):
 with Image.open(p) as im:
  if im.mode not in ('RGB','RGBA','L'):
   raise ValueError(f'unsupported mode {im.mode} in {p}; no conversion performed')
  a=np.asarray(im)
 if a.ndim==2:a=np.repeat(a[...,None],3,axis=2)
 if a.shape[2]==4:a=a[...,:3]
 return a

def roi_box(w,h,roi):
 if roi is None:return 0,0,w,h
 x0,y0,x1,y1=roi
 if not(0<=x0<x1<=1 and 0<=y0<y1<=1):raise ValueError(f'invalid ROI {roi}')
 return int(x0*w),int(y0*h),max(int(x0*w)+1,math.ceil(x1*w)),max(int(y0*h)+1,math.ceil(y1*h))

def _grad_mean(a):
 a=a.astype(np.float32)/255.0;vals=[]
 if a.shape[1]>1:vals.append(np.sqrt(np.sum(np.diff(a,axis=1)**2,axis=2)).ravel())
 if a.shape[0]>1:vals.append(np.sqrt(np.sum(np.diff(a,axis=0)**2,axis=2)).ravel())
 return float(np.mean(np.concatenate(vals))) if vals else float('nan')

def metrics(ref,cand,space,roi=None):
 h,w=ref.shape[:2];x0,y0,x1,y1=roi_box(w,h,roi)
 r=ref[y0:y1,x0:x1];c=cand[y0:y1,x0:x1]
 # Row chunks bound Lab/DE temporary memory on large frames.
 des=[];dls=[];dcs=[];dhs=[]
 for yy in range(0,r.shape[0],256):
  rl=rgb_to_lab(r[yy:yy+256].astype(np.float64)/255,space)
  cl=rgb_to_lab(c[yy:yy+256].astype(np.float64)/255,space)
  des.append(delta_e00(rl,cl).ravel().astype(np.float32))
  dls.append((cl[...,0]-rl[...,0]).ravel().astype(np.float32))
  dcs.append((np.hypot(cl[...,1],cl[...,2])-np.hypot(rl[...,1],rl[...,2])).ravel().astype(np.float32))
  dh=(np.degrees(np.arctan2(cl[...,2],cl[...,1]))-np.degrees(np.arctan2(rl[...,2],rl[...,1]))+180)%360-180
  dhs.append(dh.ravel().astype(np.float32))
 de=np.concatenate(des);dl=np.concatenate(dls);dc=np.concatenate(dcs);dh=np.concatenate(dhs)
 q=lambda a,p:float(np.percentile(a,p))
 rg=_grad_mean(r);cg=_grad_mean(c)
 return {'pixels':int(r.shape[0]*r.shape[1]),'roi_box_px':f'{x0},{y0},{x1},{y1}',
 'delta_e00_median':q(de,50),'delta_e00_mean':float(np.mean(de)),'delta_e00_p95':q(de,95),'delta_e00_max':float(np.max(de)),
 'delta_l_median':q(dl,50),'delta_l_mean':float(np.mean(dl)),'delta_l_p95_abs':q(np.abs(dl),95),
 'delta_c_median':q(dc,50),'delta_c_p95_abs':q(np.abs(dc),95),
 'delta_h_deg_median':q(dh,50),'delta_h_deg_p95_abs':q(np.abs(dh),95),
 'highlight_clip_ref_pct':100*float(np.mean(np.max(r,axis=2)>=254)),
 'highlight_clip_tested_pct':100*float(np.mean(np.max(c,axis=2)>=254)),
 'shadow_clip_ref_pct':100*float(np.mean(np.min(r,axis=2)<=1)),
 'shadow_clip_tested_pct':100*float(np.mean(np.min(c,axis=2)<=1)),
 'detail_gradient_ratio_tested_over_ref':cg/rg if rg else float('nan')}

def _entry_path(entry,label):
 p=entry.get('relative_path',entry.get('path'))
 if not isinstance(p,str) or not p:raise ValueError(f'{label}: relative_path required')
 if re.match(r'^[A-Za-z]:[\\/]',p) or p.startswith(('/','\\')) or '://' in p:
  raise ValueError(f'{label}: absolute/non-relative path forbidden: {p}')
 return p

def _look_entries(files,label):
 if not isinstance(files,dict) or 'reference' not in files:raise ValueError(f'{label}: reference required')
 if 'variants' in files:
  variants=files['variants']
  if not isinstance(variants,dict) or not variants:raise ValueError(f'{label}: variants must be a non-empty object')
 else:
  # Backward compatibility with locked Phase 22C manifests.
  variants={k:files[k] for k in ('baseline','candidate') if k in files}
  if set(variants)!={'baseline','candidate'}:raise ValueError(f'{label}: legacy manifest requires baseline+candidate or variants object')
 for name in variants:
  if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*',str(name)) or name=='reference':
   raise ValueError(f'{label}: invalid variant name {name!r}')
 return files['reference'],variants

def _validate_entry(entry,base,label,structural_only=False):
 if not isinstance(entry,dict):raise ValueError(f'{label}: entry must be an object')
 rel=_entry_path(entry,label)
 for k in ('sha256','icc_profile','icc_present','icc_sha256','color_space','exif_orientation','width','height','bit_depth'):
  if k not in entry:raise ValueError(f'{label}: missing {k}')
 if entry['color_space'] not in SPACES:raise ValueError(f'{label}: unsupported color_space')
 if structural_only:
  return {k:entry.get(k) for k in ('width','height','bit_depth','exif_orientation','icc_sha256','icc_present')}
 p=(base/rel).resolve()
 try:
  digest=sha256(p);actual=inspect_image_bytes(p)
 except Exception as e:
  raise ValueError(f'{label}: unreadable/corrupt image {rel}: {e}') from e
 if digest!=entry['sha256']:raise ValueError(f'{label}: SHA-256 mismatch')
 for k in ('width','height','bit_depth','exif_orientation','icc_sha256'):
  if entry.get(k)!=actual[k]:raise ValueError(f'{label}: manifest {k}={entry.get(k)} actual={actual[k]}')
 if entry.get('icc_present')!=actual['icc_present']:raise ValueError(f'{label}: ICC presence mismatch')
 return actual

def validate_manifest(m,base,structural_only=False):
 if m.get('schema')!='phase22c-manifest-v2':raise ValueError('schema must be phase22c-manifest-v2')
 if m.get('preprocessing')!=LOCK:raise ValueError('preprocessing lock missing/altered')
 if m.get('evidence_level') not in EVIDENCE:raise ValueError('evidence_level A/B/C required')
 scenes=m.get('scenes',[])
 if not isinstance(scenes,list) or not scenes:raise ValueError('scenes must be a non-empty list')
 ids=[s.get('scene_id') for s in scenes]
 if len(ids)!=len(set(ids)):raise ValueError('scene_id values must be unique')
 splits={s.get('split') for s in scenes}
 if splits=={'field_diagnostic'}:
  if any(not re.fullmatch(r'C(?:0[1-9]|[1-9][0-9])',str(x)) for x in ids):
   raise ValueError('field_diagnostic scenes must be C01..C99')
 elif ids==[f'S{i:02d}' for i in range(1,9)]:
  if not splits<= {'tuning','holdout'}:raise ValueError('standard S01..S08 split must be tuning/holdout')
 else:
  raise ValueError('scenes must be exactly S01..S08 (tuning/holdout) or unique C01..C99 (field_diagnostic)')
 for s in scenes:
  if set(s.get('rois',{}))!=set(ROI_CATEGORIES):raise ValueError(f"{s['scene_id']} ROI coverage")
  for roi in s['rois'].values():
   if roi is not None:roi_box(1000,1000,roi)
  if not isinstance(s.get('looks'),dict) or not s['looks']:raise ValueError(f"{s['scene_id']} looks required")
  for look,files in s['looks'].items():
   reference,variants=_look_entries(files,f"{s['scene_id']} {look}")
   entries={'reference':reference,**variants};metas={}
   for role,e in entries.items():
    metas[role]=_validate_entry(e,base,f"{s['scene_id']} {look} {role}",structural_only)
   for k in ('width','height','bit_depth','exif_orientation','icc_sha256','icc_present'):
    if len({metas[r][k] for r in metas})!=1:raise ValueError(f"{s['scene_id']} {look}: {k} mismatch across reference/variants")
   if len({entries[r]['color_space'] for r in entries})!=1:raise ValueError(f"{s['scene_id']} {look}: color_space mismatch")
 return True

def _crop_png(a,roi):
 h,w=a.shape[:2];x0,y0,x1,y1=roi_box(w,h,roi);crop=a[y0:y1,x0:x1]
 buf=io.BytesIO();Image.fromarray(crop).save(buf,format='PNG',optimize=True);return buf.getvalue(),crop.shape[1],crop.shape[0]

def run(manifest_path,outdir):
 mp=Path(manifest_path).resolve();m=json.loads(mp.read_text());validate_manifest(m,mp.parent)
 out=Path(outdir);out.mkdir(parents=True,exist_ok=True);crops=out/'crops_1to1';crops.mkdir(exist_ok=True)
 rows=[];html_crops=[]
 for s in m['scenes']:
  for look,files in s['looks'].items():
   reference,variants=_look_entries(files,f"{s['scene_id']} {look}")
   entries={'reference':reference,**variants}
   arrays={role:load_rgb((mp.parent/_entry_path(e,role)).resolve()) for role,e in entries.items()}
   ref=arrays['reference'];space=reference['color_space']
   for variant in variants:
    for region,roi in {'full_frame':None,**s['rois']}.items():
     row={'scene_id':s['scene_id'],'split':s['split'],'look':look,'variant':variant,
      'evidence_level':m['evidence_level'],'evidence_definition':EVIDENCE_DEFINITION[m['evidence_level']],
      'evidence_label':EVIDENCE[m['evidence_level']],
      'reference_mode':m.get('reference_mode',''), 'region':region,
      'status':'MEASURED' if roi is not None or region=='full_frame' else 'ROI_NOT_APPLICABLE_OR_UNLOCKED',
      'icc_profile':reference.get('icc_profile'),'icc_sha256':reference.get('icc_sha256'),
      'color_space':space,'exif_orientation':reference['exif_orientation'],
      'width':reference['width'],'height':reference['height'],'bit_depth':reference['bit_depth'],
      'reference_relative_path':_entry_path(reference,'reference'),
      'tested_relative_path':_entry_path(variants[variant],variant),
      'reference_sha256':reference['sha256'],'tested_sha256':variants[variant]['sha256']}
     if row['status']=='MEASURED':row.update(metrics(ref,arrays[variant],space,roi))
     rows.append(row)
   for region in CROP_CATEGORIES:
    roi=s['rois'][region]
    if roi is None:continue
    cells=[]
    for role in entries:
     png,cw,ch=_crop_png(arrays[role],roi)
     name=f"{s['scene_id']}_{look}_{region}_{role}.png";(crops/name).write_bytes(png)
     cells.append((role,name,base64.b64encode(png).decode(),cw,ch))
    html_crops.append((s,look,region,cells))
 fields=[]
 for r in rows:
  for k in r:
   if k not in fields:fields.append(k)
 with (out/'color_qa_metrics.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 summary=[]
 for look in sorted({r['look'] for r in rows}):
  for variant in sorted({r['variant'] for r in rows if r['look']==look}):
   for split in sorted({r['split'] for r in rows}):
    for region in ['full_frame']+ROI_CATEGORIES:
     vals=[r['delta_e00_median'] for r in rows if r['status']=='MEASURED' and r['look']==look and r['variant']==variant and r['split']==split and r['region']==region]
     means=[r['delta_e00_mean'] for r in rows if r['status']=='MEASURED' and r['look']==look and r['variant']==variant and r['split']==split and r['region']==region]
     if vals:summary.append({'look':look,'variant':variant,'split':split,'evidence_level':m['evidence_level'],
      'evidence_label':EVIDENCE[m['evidence_level']],'region':region,'scenes':len(vals),
      'delta_e00_median_mean':statistics.fmean(vals),'delta_e00_mean_mean':statistics.fmean(means),
      'cross_scene_variance_median':statistics.pvariance(vals) if len(vals)>1 else 0.0,
      'cross_scene_sd_median':statistics.pstdev(vals) if len(vals)>1 else 0.0})
 with (out/'cross_scene_summary.csv').open('w',newline='') as f:
  w=csv.DictWriter(f,fieldnames=list(summary[0]));w.writeheader();w.writerows(summary)
 cols=['scene_id','split','look','variant','evidence_level','region','status','delta_e00_median','delta_e00_mean','delta_e00_p95','delta_e00_max','delta_l_median','delta_c_median','delta_h_deg_median','highlight_clip_tested_pct','shadow_clip_tested_pct','detail_gradient_ratio_tested_over_ref']
 table=''.join('<tr>'+''.join(f'<td>{html.escape(str(r.get(c,"")))}</td>' for c in cols)+'</tr>' for r in rows)
 crop_html=[]
 for s,look,region,cells in html_crops:
  imgs=''.join(f'<figure><figcaption>{html.escape(role)} — {html.escape(name)} ({cw}×{ch}, 1:1 crop)</figcaption><img alt="{s["scene_id"]} {look} {region} {html.escape(role)}" src="data:image/png;base64,{b64}"></figure>' for role,name,b64,cw,ch in cells)
  crop_html.append(f'<section><h3>{s["scene_id"]} ({s["split"]}) · {look} · {region} · {html.escape(EVIDENCE[m["evidence_level"]])}</h3><div class="triple">{imgs}</div></section>')
 label=EVIDENCE[m['evidence_level']]
 (out/'comparison_table.html').write_text('<!doctype html><html lang="vi"><meta charset="utf-8"><title>Phase 22C comparison — '+html.escape(label)+'</title>'
 '<style>body{font-family:system-ui,sans-serif}table{border-collapse:collapse;font-size:12px}td,th{border:1px solid #999;padding:3px}.triple{display:flex;gap:8px;align-items:flex-start;overflow-x:auto}figure{margin:0}img{image-rendering:auto;max-width:none}figcaption{font-size:12px}</style>'
 '<h1>Phase 22C — Reference | named variants (1:1 crops)</h1>'
 '<p>Evidence: '+html.escape(label)+'. Real camera deployment: NO-GO. No auto-exposure/WB/histogram stretch/resize. ROI coordinates are stored-frame normalized coordinates.</p>'
 +''.join(crop_html)+'<h2>Metrics</h2><table><tr>'+''.join(f'<th>{c}</th>' for c in cols)+'</tr>'+table+'</table></html>')
 return rows,summary

def template():
 scenes=[]
 for i in range(1,9):
  entry=lambda role:{'relative_path':f'S{i:02d}_{role}.png','sha256':'REPLACE','icc_profile':'ABSENT','icc_present':False,'icc_sha256':None,'color_space':'sRGB','exif_orientation':1,'width':0,'height':0,'bit_depth':8}
  scenes.append({'scene_id':f'S{i:02d}','split':'holdout' if i>6 else 'tuning','rois':{k:None for k in ROI_CATEGORIES},
   'looks':{'CLEAR':{'reference':entry('reference'),'variants':{'baseline_william':entry('baseline_william'),'clear_22e_c1':entry('clear_22e_c1')}}}})
 return {'schema':'phase22c-manifest-v2','evidence_level':'B','preprocessing':LOCK,'scenes':scenes}

def _selftest_entry(base,name,arr,orientation=1):
 p=base/name;icc=b'PHASE22E3-SELFTEST-SRGB-ICC'
 exif=Image.Exif();exif[274]=orientation
 Image.fromarray(arr).save(p,format='PNG',icc_profile=icc,exif=exif.tobytes())
 actual=inspect_image_bytes(p)
 return {'relative_path':name,'sha256':sha256(p),'icc_profile':'sRGB IEC61966-2.1',
  'icc_present':actual['icc_present'],'icc_sha256':actual['icc_sha256'],'color_space':'sRGB',
  'exif_orientation':actual['exif_orientation'],'width':actual['width'],'height':actual['height'],
  'bit_depth':actual['bit_depth']}

def _selftest_manifest(base,scene_ids,split,evidence,variant_names):
 scenes=[];rng=np.random.default_rng(22)
 for sid in scene_ids:
  ref=np.clip(90+rng.normal(0,8,(18,24,3)),0,255).astype(np.uint8)
  looks={}
  for look in ('CLEAR','FL'):
   entries={'reference':_selftest_entry(base,f'{sid}_{look}_reference.png',ref)}
   variants={}
   for j,name in enumerate(variant_names):
    arr=np.clip(ref.astype(int)+(j+1)*3,0,255).astype(np.uint8)
    variants[name]=_selftest_entry(base,f'{sid}_{look}_{name}.png',arr)
   entries['variants']=variants;looks[look]=entries
  scenes.append({'scene_id':sid,'split':split,
   'rois':{k:[0.1,0.1,0.9,0.9] for k in ROI_CATEGORIES},'looks':looks})
 return {'schema':'phase22c-manifest-v2','evidence_level':evidence,
  'reference_mode':'C1_SAME_SHOT_RAW_TARGET' if evidence=='C' else 'SIMULATION_REFERENCE',
  'preprocessing':LOCK,'scenes':scenes}

def self_test():
 de=float(delta_e00(np.array([[50,2.6772,-79.7751]]),np.array([[50,0,-82.7485]]))[0])
 assert abs(de-2.0425)<0.0002,de
 a=np.array([[[0,0,0],[255,255,255]],[[128,51,26],[51,128,51]]],dtype=np.uint8)
 m=metrics(a,a,'sRGB');assert m['delta_e00_max']==0 and m['detail_gradient_ratio_tested_over_ref']==1
 with tempfile.TemporaryDirectory() as td:
  base=Path(td)
  # Standard S01..S08, arbitrary variants, Evidence B.
  std=_selftest_manifest(base,[f'S{i:02d}' for i in range(1,9)],'tuning','B',
   ['baseline_william','clear_22e_c1'])
  for sc in std['scenes'][5:]:sc['split']='holdout'
  std_path=base/'standard.json';std_path.write_text(json.dumps(std))
  validate_manifest(std,base);rows,summary=run(std_path,base/'out_std')
  assert {r['variant'] for r in rows}=={'baseline_william','clear_22e_c1'}
  assert 'LEVEL B OFFLINE SIMULATION CANDIDATE' in (base/'out_std/comparison_table.html').read_text()
  # Field C01..C02, Evidence C, arbitrary FL variant names.
  field=_selftest_manifest(base,['C01','C02'],'field_diagnostic','C',
   ['baseline_william','fl_22e_c1','fl_aux_m15'])
  field_path=base/'field.json';field_path.write_text(json.dumps(field))
  validate_manifest(field,base);frows,fsummary=run(field_path,base/'out_field')
  assert {r['split'] for r in frows}=={'field_diagnostic'}
  assert {r['variant'] for r in frows}=={'baseline_william','fl_22e_c1','fl_aux_m15'}
  fhtml=(base/'out_field/comparison_table.html').read_text()
  assert 'LEVEL C REAL CAMERA ILCE-7C FW2.03 JPEG' in fhtml and 'evidence B only' not in fhtml
  # Orientation mismatch must fail closed.
  bad=json.loads(json.dumps(field));arr=np.full((18,24,3),100,dtype=np.uint8)
  bad['scenes'][0]['looks']['CLEAR']['variants']['fl_22e_c1']=_selftest_entry(
   base,'C01_CLEAR_fl_22e_c1_orient6.png',arr,orientation=6)
  try:
   validate_manifest(bad,base)
  except ValueError as e:
   assert 'exif_orientation mismatch' in str(e),e
  else:
   raise AssertionError('orientation mismatch was not fail-closed')
 print(f'SELF_TEST_PASS delta_e00_sharma1={de:.6f} identical_max=0 standard_S01_S08=1 field_C01_C02_evidenceC=1 arbitrary_variants=1 orientation_mismatch_fail_closed=1 numpy={np.__version__}')

def main():
 ap=argparse.ArgumentParser(description=__doc__);sub=ap.add_subparsers(dest='cmd',required=True)
 sub.add_parser('self-test');t=sub.add_parser('init-manifest');t.add_argument('output')
 v=sub.add_parser('validate');v.add_argument('manifest');v.add_argument('--structural-only',action='store_true')
 r=sub.add_parser('run');r.add_argument('manifest');r.add_argument('--out',required=True)
 a=ap.parse_args()
 if a.cmd=='self-test':self_test()
 elif a.cmd=='init-manifest':Path(a.output).write_text(json.dumps(template(),indent=2)+'\n');print(a.output)
 elif a.cmd=='validate':
  p=Path(a.manifest).resolve();validate_manifest(json.loads(p.read_text()),p.parent,a.structural_only);print('MANIFEST_STRUCTURAL_VALID' if a.structural_only else 'MANIFEST_VALID')
 else:
  rows,summary=run(a.manifest,a.out);print(f'RUN_COMPLETE rows={len(rows)} summary_rows={len(summary)} out={a.out}')
if __name__=='__main__':main()
