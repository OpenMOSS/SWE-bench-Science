"""Keep interpolation assertions in the controller and return numeric arrays only."""

import json
from types import SimpleNamespace

import numpy as np
import runtime
from runtime import configure, observe


def query(op, args):
    req = json.dumps([op, args], default=lambda x: x.tolist()).encode()
    rows = json.loads(observe(req))
    if not isinstance(rows, list):
        raise ValueError("Unexpected samples")
    result = [np.asarray(row) for row in rows]
    if not all(x.dtype.kind in "fiu" for x in result):
        raise ValueError("Non-numeric samples")
    return result


def sample_fields(lon, lat, query_lon, query_lat, values, *, mesh="spherical", expected_cell=None):
    return query("sample", [lon, lat, query_lon, query_lat, values, mesh, expected_cell])


def vector_samples(lon, lat, qlon, qlat):
    return query("vector", [lon, lat, qlon, qlat])


def workflow():
    names = ("source", "reproduce.py", "workflow", "fixtures")
    result = runtime.run(
        "exec /usr/local/bin/python reproduce.py 2>&1",
        files=[runtime.task / n for n in names],
        timeout_sec=180,
    )
    return SimpleNamespace(
        returncode=result.returncode, stdout=result.stdout.decode(errors="replace")
    )
