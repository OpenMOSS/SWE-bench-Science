"""Apply reviewed import substitutions only to a byte-identical suite."""
import hashlib
import json
from pathlib import Path


def prepare(rewrite):
    root = Path(__file__).resolve().parent
    suite = root / "private_tests"
    expected = json.loads((root / "contract.json").read_bytes())["suite"]
    files = {str(p.relative_to(suite)): p for p in suite.rglob("*.py")}
    actual = {name: hashlib.sha256(p.read_bytes()).hexdigest() for name, p in files.items()}
    if not expected or actual != expected:
        raise ValueError("Private suite changed. Review the adapter before rebuilding.")
    for path in files.values():
        code = rewrite(path.read_text())
        compile(code, str(path), "exec")
        path.write_text(code)
