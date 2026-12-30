#!/usr/bin/env python3
"""Minimal pytest shim (tmp_path + raises + mark.parametrize) to run candidate
test functions unmodified on Linux VM without pytest installed. Test files
themselves are imported from the extracted tree, never edited."""
import sys
sys.dont_write_bytecode = True
import contextlib, importlib.util, inspect, json, tempfile, traceback, types
from pathlib import Path

pytest = types.ModuleType("pytest")
@contextlib.contextmanager
def raises(exc):
    try:
        yield
    except exc:
        return
    raise AssertionError(f"did not raise {exc}")
pytest.raises = raises
class _Mark:
    def parametrize(self, names, values):
        def deco(fn):
            fn._parametrize = (names, values); return fn
        return deco
    def __getattr__(self, name):
        def deco(fn): return fn
        return deco
pytest.mark = _Mark()
pytest.fixture = lambda *a, **k: (lambda fn: fn)
sys.modules["pytest"] = pytest

ROOT = Path("<extracted>")
FILES = ["s8_integration/test_rc21_hotfix_b7_integrated.py",
         "s8_integration/test_rc21_hotfix_patch_auth.py",
         "s8_integration/test_rc21_b7_multiprocess.py",
         "s8_integration/test_rc21_signoff_isolated.py"]
results = []
for rel in FILES:
    spec = importlib.util.spec_from_file_location(Path(rel).stem, ROOT/rel)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    for name, fn in sorted(vars(mod).items()):
        if not name.startswith("test_") or not callable(fn): continue
        cases = [{}]
        if hasattr(fn, "_parametrize"):
            names, values = fn._parametrize
            keys = [k.strip() for k in names.split(",")]
            cases = [dict(zip(keys, v if isinstance(v, tuple) else (v,))) for v in values]
        for i, kw in enumerate(cases):
            label = f"{rel}::{name}" + (f"[{i}]" if len(cases) > 1 else "")
            try:
                args = {}
                for p in inspect.signature(fn).parameters:
                    if p == "tmp_path": args[p] = Path(tempfile.mkdtemp(prefix="candtest_"))
                    elif p in kw: args[p] = kw[p]
                fn(**args); results.append({"test": label, "status": "PASS"})
                print("PASS", label)
            except Exception as e:
                results.append({"test": label, "status": "FAIL", "error": f"{type(e).__name__}: {e}"})
                print("FAIL", label, type(e).__name__, e)
                traceback.print_exc(limit=3)
summary = {"total": len(results), "pass": sum(r["status"]=="PASS" for r in results),
           "fail": sum(r["status"]=="FAIL" for r in results), "platform": sys.platform,
           "note": "Linux VM, candidate test functions unmodified, minimal pytest shim (tmp_path/raises/parametrize)"}
print(json.dumps(summary, indent=2))
Path("<qa_tmp>/evidence/candidate_tests_result.json").write_text(
    json.dumps({"summary": summary, "results": results}, indent=2) + "\n")
sys.exit(0 if summary["fail"] == 0 else 1)
