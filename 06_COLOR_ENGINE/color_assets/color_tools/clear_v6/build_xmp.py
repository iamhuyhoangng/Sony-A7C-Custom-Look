#!/usr/bin/env python3
import os,sys,json,hashlib
os.environ['PYTHONDONTWRITEBYTECODE']='1'; sys.dont_write_bytecode=True
from pathlib import Path
MIRROR=Path.home()/'workspace/sandbox_gate02_unblock/full_repo_mirror'
sys.path.insert(0,str(MIRROR))
from tools.cube_to_xmp import cube_to_xmp, verify_xmp_against_cube, parse_xmp_profile
ROOT=Path.home()/'workspace/sandbox_clear_v6_acr'
SPECS=[
 ('v6A','HOANG_CLEAR_v6A_SoftDecast_33.cube','HOANG_CLEAR_v6A_SoftDecast_CamPortrait.xmp','Camera Portrait',1.0,'HOANG CLEAR v6A SoftDecast [Cam Portrait]','CLEAR6A CP'),
 ('v6B','HOANG_CLEAR_v6B_TrueNeutralClear_33.cube','HOANG_CLEAR_v6B_TrueNeutral_CamPortrait.xmp','Camera Portrait',1.0,'HOANG CLEAR v6B TrueNeutral [Cam Portrait]','CLEAR6B CP'),
 ('v6B','HOANG_CLEAR_v6B_TrueNeutralClear_33.cube','HOANG_CLEAR_v6B_TrueNeutral_CamPortrait_75.xmp','Camera Portrait',0.75,'HOANG CLEAR v6B TrueNeutral 75 [Cam Portrait]','CLEAR6B CP75'),
 ('v6C','HOANG_CLEAR_v6C_SkinClean_Backlight_33.cube','HOANG_CLEAR_v6C_SkinClean_CamPortrait.xmp','Camera Portrait',1.0,'HOANG CLEAR v6C SkinClean [Cam Portrait]','CLEAR6C CP'),
 ('v6A','HOANG_CLEAR_v6A_SoftDecast_33.cube','HOANG_CLEAR_v6A_SoftDecast_CamStandard.xmp','Camera Standard',1.0,'HOANG CLEAR v6A SoftDecast [Cam Standard]','CLEAR6A CS'),
 ('v6B','HOANG_CLEAR_v6B_TrueNeutralClear_33.cube','HOANG_CLEAR_v6B_TrueNeutral_CamStandard.xmp','Camera Standard',1.0,'HOANG CLEAR v6B TrueNeutral [Cam Standard]','CLEAR6B CS'),
 ('v6C','HOANG_CLEAR_v6C_SkinClean_Backlight_33.cube','HOANG_CLEAR_v6C_SkinClean_CamStandard.xmp','Camera Standard',1.0,'HOANG CLEAR v6C SkinClean [Cam Standard]','CLEAR6C CS'),
]
HIDDEN=['Temperature','Tint','ToneCurve','ToneCurveName','Blacks','Blacks2012','SplitToningShadowHue','SplitToningHighlightHue','RedHue','GreenHue','BlueHue','ShadowTint','Vibrance','Saturation','Contrast2012','Exposure2012']
rows=[]
for tag,cube,xmp,base,amount,name,short in SPECS:
    out=ROOT/'xmp'/xmp
    res=cube_to_xmp(ROOT/'cubes'/cube,out,name,short_name=short,group='Hoang CLEAR v6 Lab',
      description=f'Sandbox R&D {tag} decast candidate (33^3 cube tetrahedral-resampled to 32^3 Adobe RGBTable). Inherits {base} base for Sony ILCE-7C RAW. Default RGBTableAmount={amount}. No hidden sliders. Not frozen S8/v5; eye-test only.',
      uuid_seed=f'HOANG-CLEAR-V6-LAB|{xmp}|{base}|{amount}',
      camera_profile=base,camera_model_restriction='Sony ILCE-7C',
      supports_output_referred=False,supports_monochrome=False,supports_scene_referred=True,supports_amount=True)
    # inject explicit default amount attr (Neon convention, cf. v5.1 RGBTableAmount=0.75)
    txt=out.read_text(encoding='utf-8')
    assert 'crs:RGBTableAmount=' not in txt
    txt=txt.replace('crs:HasSettings="True">',f'crs:RGBTableAmount="{amount:g}"\n   crs:HasSettings="True">',1)
    out.write_text(txt,encoding='utf-8',newline='\n')
    ver=verify_xmp_against_cube(out,ROOT/'cubes'/cube)
    meta=parse_xmp_profile(out)
    import xml.etree.ElementTree as ET
    d=ET.parse(out).getroot().find('.//{http://www.w3.org/1999/02/22-rdf-syntax-ns#}Description')
    attrs={k.split('}')[-1]:v for k,v in d.attrib.items()}
    hidden_present=[h for h in HIDDEN if h in attrs]
    assert not hidden_present,hidden_present
    assert attrs['RGBTableAmount']==f'{amount:g}' and attrs['CameraProfile']==base
    rows.append(dict(file=xmp,cube=cube,base=base,amount=amount,uuid=meta['uuid'],group=meta['group'],
      name=meta['name'],source_size=ver['source_size'],encoded_size=ver['encoded_size'],resampled=ver['resampled'],
      roundtrip_max_abs_err=ver['max_abs_err'],hidden_sliders_present=hidden_present,
      sha256=hashlib.sha256(out.read_bytes()).hexdigest(),bytes=out.stat().st_size))
    print(xmp,meta['uuid'],'err',ver['max_abs_err'])
assert len({r['uuid'] for r in rows})==7
(ROOT/'logs/xmp_verify.json').write_text(json.dumps(rows,indent=1),encoding='utf-8')
print('OK 7 xmp, unique UUIDs',len({r['uuid'] for r in rows}))
