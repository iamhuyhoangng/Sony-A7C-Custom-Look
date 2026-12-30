import os,sys,tempfile,unittest,json,subprocess,hashlib
os.environ['PYTHONDONTWRITEBYTECODE']='1';sys.dont_write_bytecode=True
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REPO_ROOT=ROOT.parent
sys.path.insert(0,str(ROOT/'adapters'));sys.path.insert(0,str(ROOT));sys.path.insert(0,str(REPO_ROOT));sys.path.insert(0,str(ROOT/'staging_integrated'))
os.environ['A7C_GATE02_ADAPTER_STATE']=tempfile.mkdtemp(prefix='a7c_adapter_')
import app_core_s8_adapter as ad
from applied_inventory import apply_staging_tree, write_applied_inventory
from app.core import LookManager,validate_custom_cube

def cube(n,scale=1.0):
 lines=[f'TITLE "t{n}"',f'LUT_3D_SIZE {n}']
 for b in range(n):
  for g in range(n):
   for r in range(n):lines.append(f'{r/(n-1)*scale:.6f} {g/(n-1):.6f} {b/(n-1):.6f}')
 return ('\n'.join(lines)+'\n').encode()
class AdapterTests(unittest.TestCase):
 def test_cube17_33_bytes_str_path(self):
  for n in (17,33):
   data=cube(n);self.assertGreater(len(data),10000 if n==33 else 1000)
   self.assertIsNotNone(ad.validate_cube(data));self.assertIsNotNone(ad.validate_cube(bytearray(data)));self.assertIsNotNone(ad.validate_cube(data.decode()))
   with tempfile.TemporaryDirectory() as d:
    p=Path(d)/'x.cube';p.write_bytes(data);self.assertIsNotNone(ad.validate_cube(p));self.assertIsNotNone(ad.validate_cube(str(p)))
 def test_garbage_binary_nan(self):
  for bad in [b'garbage',b'\x00\x01\x02',cube(2).replace(b'0.000000',b'NaN',1),'x'*600]:
   with self.assertRaises(Exception):ad.validate_cube(bad)
 def test_lifecycle_sanitize(self):
  v1=cube(17,1);v2=cube(17,.9)
  ad.import_cube('gate02deep','v1',v1);ad.import_cube('gate02deep','v2',v2);r=ad.rollback_cube('gate02deep');self.assertTrue(r)
  tiff=b'II*\x00\x08\x00\x00\x00\x01\x00\x12\x01\x03\x00\x01\x00\x00\x00\x08\x00\x00\x00\x00\x00\x00\x00'
  self.assertGreaterEqual(len(ad.sanitize_exif(tiff,6000,4000)),8)
 def test_lookmanager_real(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d)
   env_root=os.environ.get('HOANG_FROZEN_REPO_ROOT')
   if env_root and (Path(env_root)/'frozen'/'FREEZE_SHA256SUMS.txt').is_file():
    base=Path(env_root)
   elif (ROOT/'full_repo_mirror'/'frozen'/'FREEZE_SHA256SUMS.txt').is_file():
    base=ROOT/'full_repo_mirror'
   else:
    base=REPO_ROOT
   if not (base/'frozen'/'FREEZE_SHA256SUMS.txt').is_file():
    self.skipTest('External frozen/ assets omitted from public audit ZIP; run in repo or set HOANG_FROZEN_REPO_ROOT')
   mgr=LookManager(base,d/'work',d/'data')
   p=d/'custom.cube';p.write_bytes(cube(17));self.assertIsNotNone(validate_custom_cube(p))
   entry=ad.import_custom_cube_via_manager(mgr,p,'Gate02 Deep');self.assertTrue(entry)
   lid=entry.get('id') if isinstance(entry,dict) else getattr(entry,'id',None)
   if lid:ad.remove_custom_look_via_manager(mgr,lid)
class RollbackTests(unittest.TestCase):
 def test_dry_run_and_real_reconciled(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   src_staging=root/'src_staging';src_staging.mkdir()
   lines=[]
   for i in range(53):
    rel=f'mod_{i:02d}.py';data=f'# {i}\n'.encode()
    (src_staging/rel).write_bytes(data)
    lines.append(f'{hashlib.sha256(data).hexdigest()}  {rel}')
   for i in range(111):
    rel=f'perf_s1/excl_{i:03d}.txt';data=f'excl {i}\n'.encode()
    p=src_staging/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    lines.append(f'{hashlib.sha256(data).hexdigest()}  {rel}')
   (src_staging/'MANIFEST.sha256').write_text('\n'.join(sorted(lines))+'\n',encoding='utf-8')
   inv=apply_staging_tree(src_staging,root/'staging_integrated')
   inv_path,_=write_applied_inventory(inv,root/'applied_inventory.json')
   expected_applied=len(inv['applied_files'])
   self.assertTrue(inv['reconciled'])
   self.assertEqual(expected_applied,54)
   cmd=[sys.executable,str(ROOT/'rollback_s8_staging.py'),str(root),'--applied-inventory',str(inv_path),'--dry-run']
   out=json.loads(subprocess.check_output(cmd,text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}))
   self.assertEqual(out['removed'],expected_applied);self.assertTrue((root/'staging_integrated').exists())
   out=json.loads(subprocess.check_output(cmd[:-1],text=True,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}))
   self.assertEqual(out['removed'],expected_applied);self.assertFalse((root/'staging_integrated').exists())
if __name__=='__main__':unittest.main(verbosity=2)
