"""Query automol in an isolated worker. The controller checks graph invariants."""

import json
from types import SimpleNamespace

from runtime import configure, observe


def call(op, value, *args):
    reverse = len(value) == 3
    atoms, bonds = value[:2]
    payload = [op, reverse, list(atoms.items()), [(sorted(k), v) for k, v in bonds.items()], args]
    return json.loads(observe(json.dumps(payload).encode()))


def segments(value, *, extend):
    return call("segments", value, extend)


def symmetry(value, a, b):
    return call("symmetry", value, a, b)


graph = SimpleNamespace(
    ts=SimpleNamespace(reverse=lambda x: (*x, True)),
    linear_segments_atom_keys=segments,
    rotational_symmetry_number=symmetry,
)
