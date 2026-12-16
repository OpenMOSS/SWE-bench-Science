"""Pass laminate inputs to the worker and retain independent matrix checks."""

from dataclasses import asdict
import json
from types import SimpleNamespace

import numpy as np

from runtime import configure, observe


def make_pcomp(pid, mids, thicknesses, thetas, materials, *, lam):
    request = [pid, mids, thicknesses, thetas, [asdict(m) for m in materials], lam]
    values, z0 = json.loads(observe(json.dumps(request).encode()))
    matrix = np.asarray(values)
    if matrix.dtype.kind not in "fiu":
        raise ValueError("Invalid laminate observation")
    return SimpleNamespace(get_ABD_matrices=lambda: matrix, z0=z0)
