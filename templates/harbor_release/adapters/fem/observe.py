"""Call the candidate API and return results, never pass/fail decisions."""

import json
from contextlib import redirect_stdout
from pathlib import Path
import sys

commands, method, args, kwargs, matrices = json.load(sys.stdin)
sys.path.insert(0, str(Path("source").resolve()))
axes = ("DX", "DY", "DZ", "RX", "RY", "RZ")
reactions = ("RxnFX", "RxnFY", "RxnFZ", "RxnMX", "RxnMY", "RxnMZ")
with redirect_stdout(sys.stderr):
    from Pynite import FEModel3D

    model = FEModel3D()
    for name, values, named in commands:
        getattr(model, name)(*values, **named)
    analyze = getattr(model, method)
    try:
        analyze(*args, **kwargs)
    except (ImportError, OSError, MemoryError, SystemError):
        # Resource and dependency errors are not successful stability checks.
        raise
    except Exception as exc:
        # A failed attribute lookup does not establish structural instability.
        if type(exc) is AttributeError and exc.name is not None:
            raise
        result = {"rejected": True}
    else:
        values = {}
        for name, node in getattr(model, "nodes", {}).items():
            row = {field: getattr(node, field) for field in (*axes, *reactions) if hasattr(node, field)}
            if matrices:
                if hasattr(node, "ID"):
                    row["ID"] = node.ID
                for field in axes:
                    if hasattr(node, "support_" + field):
                        row["support_" + field] = bool(getattr(node, "support_" + field))
            values[name] = row
        result = {"nodes": values}
        if hasattr(model, "solution"):
            result["solution"] = model.solution
        if matrices:
            try:
                result["operators"] = [
                    model.Ke("Combo 1", log=False, check_stability=False, sparse=False),
                    model.FER("Combo 1"),
                    model.P("Combo 1"),
                ]
            except Exception:
                result["operators"] = None
print(json.dumps(result, default=lambda v: v.tolist()))
