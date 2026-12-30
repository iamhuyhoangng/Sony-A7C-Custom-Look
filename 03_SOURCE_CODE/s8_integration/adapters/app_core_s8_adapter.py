"""Thin GATE-02 adapter: real app.core validation + S8 staging mechanisms.
Does not modify app/core.py or S8 core. Probe-compatible module surface.
LookManager import/remove remain manager-bound in real core; versioned
import/rollback use S8 ShotStore (the S8 ID03 mechanism)."""
from __future__ import annotations
import os, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
for p in (ROOT/'full_repo_mirror', ROOT.parent, ROOT, ROOT/'staging_integrated', ROOT.parent/'full_repo_mirror', ROOT.parent/'staging_integrated'):
    if str(p) not in sys.path: sys.path.insert(0,str(p))
os.environ.setdefault('PYTHONDONTWRITEBYTECODE','1')
from app.core import validate_custom_cube, LookManager  # real core
from tools.hoang_dual_look_engine import parse_cube_file
from shot_store import ShotStore
from capture_candidate import sanitize_exif as _s8_sanitize_exif
_DEFAULT_STATE=ROOT/'evidence'/'adapter_store'
def _store():
    state_dir=Path(os.environ.get('A7C_GATE02_ADAPTER_STATE', str(_DEFAULT_STATE)))
    return ShotStore(state_dir)
def validate_cube(data_or_path):
    """Bytes/bytearray and multiline/long/NUL str are raw content; only a
    short single-line str or Path is treated as a filesystem path."""
    raw=None
    if isinstance(data_or_path,(bytes,bytearray)):
        raw=bytes(data_or_path)
    elif isinstance(data_or_path,str) and ('\n' in data_or_path or '\r' in data_or_path or '\x00' in data_or_path or len(data_or_path)>512):
        raw=data_or_path.encode()
    if raw is not None:
        if b'\x00' in raw: raise ValueError('binary cube')
        # Reject NaN/inf tokens explicitly (core parser is authoritative too).
        low=raw.lower()
        if b'nan' in low or b'inf' in low: raise ValueError('non-finite cube value')
        with tempfile.NamedTemporaryFile(suffix='.cube',delete=False) as f:
            f.write(raw); tmp=Path(f.name)
        try: return parse_cube_file(tmp)
        finally: tmp.unlink(missing_ok=True)
    if isinstance(data_or_path,str):
        path=Path(data_or_path)
        if not path.is_file(): raise FileNotFoundError(data_or_path)
        return validate_custom_cube(path)
    return validate_custom_cube(data_or_path)
def import_cube(name, version='v1', data=b''):
    if isinstance(version,(bytes,bytearray)) and not data: version,data='v1',bytes(version)
    validate_cube(data)
    store=_store()
    try: store.current_cube(str(name))
    except Exception:
        if str(version)!='v0': store.import_cube(str(name),'v0',bytes(data),{'source':'gate02_adapter_baseline'})
    return store.import_cube(str(name),str(version),bytes(data),{'source':'gate02_adapter'})
def rollback_cube(name): return _store().rollback_cube(str(name))
def sanitize_exif(data,width=6000,height=4000): return _s8_sanitize_exif(data,width,height)
def import_custom_cube_via_manager(manager:LookManager,path,display_name=None):
    return manager.import_custom_cube(path,display_name)
def remove_custom_look_via_manager(manager:LookManager,look_id):
    return manager.remove_custom_look(look_id)
__all__=['validate_cube','import_cube','rollback_cube','sanitize_exif','import_custom_cube_via_manager','remove_custom_look_via_manager']
