"""Bind the pinned private assertions to the trusted observation adapter at build time."""
import hashlib
import json
from pathlib import Path

root = Path("/tests")
contract = json.loads((root / "contract.json").read_bytes())
files = list((root / "private_tests").rglob("*.py"))
if len(files) != 1 or hashlib.sha256(files[0].read_bytes()).hexdigest() != contract["private_source_sha256"]:
    raise ValueError("Unexpected private suite, review the adapter before rebuilding")
source = files[0].read_text()
start = source.index("TASK_DIR = Path(")
end = source.index("from pyteomics.proforma import ProForma") + len("from pyteomics.proforma import ProForma")
files[0].write_text(source[:start] + "from adapter import ProForma" + source[end:])
