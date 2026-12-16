"""Return the matrix and offset for a single laminate."""

from contextlib import redirect_stdout
import json
from pathlib import Path
import sys

pid, mids, thicknesses, thetas, materials, lam = json.load(sys.stdin)
sys.path.insert(0, str(Path("source").resolve()))
sys.path.insert(0, str(Path.cwd()))
with redirect_stdout(sys.stderr):
    from wire import DummyMat, make_pcomp

    model = make_pcomp(pid, mids, thicknesses, thetas, [DummyMat(**m) for m in materials], lam=lam)
    matrix = model.get_ABD_matrices()
    result = [matrix.tolist(), getattr(model, "z0", None)]
json.dump(result, sys.stdout, default=lambda n: n.item())
