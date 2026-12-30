import sys,hashlib,tempfile,unittest
from pathlib import Path
import numpy as np
from PIL import Image
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import compare_v5_vs_v6_grid as G
ROOT=Path(__file__).resolve().parents[1]
V5=Path.home()/'workspace/sandbox_gate02_unblock/full_repo_mirror/lut/CLEAR/jpeg_first_05/HOANG_CLEAR_v5_Commercial_RAWMatch_33.cube'
class GridTests(unittest.TestCase):
    def test_synthetic_grid_and_source_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            td=Path(td); src=td/'synth.jpg'
            yy,xx=np.mgrid[0:240,0:320]
            img=np.stack([xx/319,yy/239,(xx+yy)/558],axis=-1)
            Image.fromarray((img*255).astype('uint8')).save(src,quality=95)
            before=hashlib.sha256(src.read_bytes()).hexdigest()
            out=G.make_grid(src,V5,ROOT/'cubes','daylight',0.75,ooc=src,out=td/'grid.jpg',width=320)
            with Image.open(out) as g: self.assertEqual(g.size[0],640); self.assertGreater(g.size[1],240)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),before)
    def test_identity_amount_zero_and_cube_shape(self):
        lut,n=G.read_cube(ROOT/'cubes/HOANG_CLEAR_v6B_TrueNeutralClear_33.cube'); self.assertEqual(n,33)
        rgb=np.random.default_rng(1).random((50,3))
        self.assertTrue(np.allclose(G.apply_lut((lut,n),rgb,0.0),rgb))
        self.assertFalse(np.allclose(G.apply_lut((lut,n),rgb,1.0),rgb))
if __name__=='__main__': unittest.main()
