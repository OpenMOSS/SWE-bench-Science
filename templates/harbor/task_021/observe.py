import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path("source").resolve()))
with redirect_stdout(sys.stderr):
    from dpti.hti_liq import _gen_lammps_input_ideal
    kwargs = json.load(sys.stdin)
    try:
        data = _gen_lammps_input_ideal(**kwargs)
        if not isinstance(data, str):
            raise TypeError("Expected text")
    except AssertionError:
        data = {"exception": "AssertionError"}
print(json.dumps(data))
