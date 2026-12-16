import json
from pathlib import Path
import sys
from contextlib import redirect_stdout

op, reverse, atoms, bonds, args = json.load(sys.stdin)
g = ({k: tuple(v) for k, v in atoms}, {frozenset(k): tuple(v) for k, v in bonds})
sys.path.insert(0, str(Path("source").resolve()))
with redirect_stdout(sys.stderr):
    from automol import graph

    if reverse:
        g = graph.ts.reverse(g)
    if op == "segments":
        result = [list(s) for s in graph.linear_segments_atom_keys(g, extend=args[0])]
    elif op == "symmetry":
        result = graph.rotational_symmetry_number(g, *args)
    else:
        raise ValueError(op)
print(json.dumps(result, default=lambda n: n.item()))
