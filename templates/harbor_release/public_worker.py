"""A dedicated, unprivileged process for the public reproduction."""

from __future__ import annotations

import os
from pathlib import Path
import runpy
import sys


def main():
    fd = int(sys.argv[1])
    os.set_inheritable(fd, False)
    write = os.write
    root = Path.cwd()
    if root != Path(os.environ["SCI_BENCH_TASK_DIR"]):
        raise RuntimeError("Unexpected public task directory")
    script = root / "reproduce.py"
    paths = [str(root), str(root / "source"), str(root.parents[1])]
    os.environ["PYTHONPATH"] = os.pathsep.join(paths)
    sys.path[:0] = paths
    sys.argv[:] = [str(script)]
    try:
        runpy.run_path(str(script), run_name="__main__")
        result = 0
    except SystemExit as exc:
        result = 0 if exc.code is None else exc.code
        if type(result) is not int:
            print(result, file=sys.stderr)
            result = 1
    except Exception:
        import traceback
        traceback.print_exc()
        result = 2
    write(fd, f"finished:{result}".encode())
    return result


if __name__ == "__main__":
    raise SystemExit(main())
