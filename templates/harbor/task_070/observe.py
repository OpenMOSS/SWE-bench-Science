"""Untrusted side of the observation protocol. No test assertions here."""
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path("source").resolve()))
with redirect_stdout(sys.stderr):
    from pyteomics.proforma import ProForma
    text, field = json.load(sys.stdin)
    ion = ProForma.parse(text)
    if field == "charge":
        state = ion.charge_state
        value = None if state is None else state.charge
    elif field == "mass":
        value = ion.mass
    elif field == "mz":
        value = ion.mz()
    elif field == "text":
        value = str(ion)
    else:
        raise ValueError(field)
print(json.dumps(value, default=lambda n: n.item()))
