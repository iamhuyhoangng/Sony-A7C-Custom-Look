#!/usr/bin/env python3
"""2x2 eye-check grid v5|v6A / v6B|v6C (+optional OOC JPG) from one ARW/JPG.
Read-only on source. Usage:
  compare_v5_vs_v6_grid.py INPUT.ARW --v5-cube V5.cube [--cubes-dir DIR]
      [--wb as_shot|daylight] [--amount 0.75|1.0] [--ooc SAME.JPG] [--out grid.jpg]
ARW decode needs rawpy (LibRaw half-size sRGB, not ACR); JPG input used as-is.
"""
import argparse, itertools, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.dont_write_bytecode=True
CUBES={'v6A':'HOANG_CLEAR_v6A_SoftDecast_33.cube','v6B':'HOANG_CLEAR_v6B_TrueNeutralClear_33.cube','v6C':'HOANG_CLEAR_v6C_SkinClean_Backlight_33.cube'}
def read_cube(path):
    vals=[]
    for line in Path(path).read_text(encoding='ascii',errors='ignore').splitlines():
        p=line.split()
        if len(p)==3:
            try: vals.append([float(x) for x in p])
            except ValueError: pass
    n=round(len(vals)**(1/3)); assert n**3==len(vals),f'{path}: {len(vals)} rows'
    return np.array(vals).reshape(n,n,n,3),n  # B,G,R axes
def apply_lut(lut_n,rgb,amount=1.0):
    lut,n=lut_n; rgb=np.clip(np.asarray(rgb,dtype=float),0,1); shape=rgb.shape
    x=rgb.reshape(-1,3)*(n-1); i0=np.minimum(np.floor(x).astype(int),n-2); fr=x-i0
    out=np.zeros((len(x),3))
    for db,dg,dr in itertools.product([0,1],repeat=3):
        w=((fr[:,2] if db else 1-fr[:,2])*(fr[:,1] if dg else 1-fr[:,1])*(fr[:,0] if dr else 1-fr[:,0]))[:,None]
        out+=w*lut[i0[:,2]+db,i0[:,1]+dg,i0[:,0]+dr]
    return (rgb.reshape(-1,3)+(out-rgb.reshape(-1,3))*amount).reshape(shape)
def load_input(path,wb):
    p=Path(path)
    if p.suffix.lower() in ('.arw','.dng','.cr2','.cr3','.nef'):
        import rawpy
        with rawpy.imread(str(p)) as raw:
            img=raw.postprocess(use_camera_wb=(wb=='as_shot'),use_auto_wb=False,half_size=True,output_bps=8,no_auto_bright=True)
        return img.astype(float)/255.0
    with Image.open(p) as im:
        return np.asarray(im.convert('RGB')).astype(float)/255.0
def tile(rgb,label,width=900):
    im=Image.fromarray((np.clip(rgb,0,1)*255).round().astype('uint8'))
    h=max(1,round(im.height*width/im.width)); im=im.resize((width,h),Image.LANCZOS)
    bar=34; canvas=Image.new('RGB',(width,h+bar),(18,18,18)); canvas.paste(im,(0,bar))
    d=ImageDraw.Draw(canvas); d.text((10,9),label,fill=(255,255,255))
    return canvas
def make_grid(inp,v5_cube,cubes_dir,wb='as_shot',amount=1.0,ooc=None,out='grid.jpg',width=900):
    base=load_input(inp,wb)
    panels=[('v5',read_cube(v5_cube))]+[(k,read_cube(Path(cubes_dir)/v)) for k,v in CUBES.items()]
    tiles=[tile(apply_lut(lut,base,amount),f'{name}  amount={amount:g}  wb={wb}',width) for name,lut in panels]
    if ooc:
        with Image.open(ooc) as im: ooc_rgb=np.asarray(im.convert('RGB')).astype(float)/255.0
        tiles.append(tile(ooc_rgb,'OOC JPG (Sony)',width))
    cols=2; rows=(len(tiles)+1)//2; th=max(t.height for t in tiles)
    grid=Image.new('RGB',(cols*width,rows*th),(0,0,0))
    for i,t in enumerate(tiles): grid.paste(t,((i%cols)*width,(i//cols)*th))
    grid.save(out,quality=92); return out
def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('input'); ap.add_argument('--v5-cube',required=True)
    ap.add_argument('--cubes-dir',default=str(Path(__file__).resolve().parents[1]/'cubes'))
    ap.add_argument('--wb',choices=['as_shot','daylight'],default='as_shot')
    ap.add_argument('--amount',type=float,choices=[0.75,1.0],default=1.0)
    ap.add_argument('--ooc',default=None); ap.add_argument('--out',default='grid.jpg')
    ap.add_argument('--width',type=int,default=900)
    a=ap.parse_args(argv)
    print(make_grid(a.input,a.v5_cube,a.cubes_dir,a.wb,a.amount,a.ooc,a.out,a.width))
if __name__=='__main__': main()
