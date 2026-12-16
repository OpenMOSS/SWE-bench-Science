import json
from contextlib import redirect_stdout
from pathlib import Path
import sys

import numpy as np

op, args = json.load(sys.stdin)
sys.path.insert(0, str(Path.cwd()))
sys.path.insert(1, str(Path("source").resolve()))
with redirect_stdout(sys.stderr):
    from wire import sample_fields, vector_samples

    if op == "sample":
        fields = [np.asarray(v) for v in args[4]]
        result = sample_fields(
            *(np.asarray(v) for v in args[:4]), fields, mesh=args[5], expected_cell=args[6]
        )
    elif op == "vector":
        result = vector_samples(np.asarray(args[0]), np.asarray(args[1]), *args[2:])
    else:
        raise ValueError(op)
print(json.dumps([np.asarray(x).tolist() for x in result]))
