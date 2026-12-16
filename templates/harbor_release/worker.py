"""Collect pytest events from the sandbox. No reward path is accessible here."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sys

# The Python interpreter runs with -I. Resolve pytest before the candidate is on
# sys.path. Only the root-owned private directory supplies discovery and hooks.
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from phase_events import Inventory
from verifier_health import check_framework


def main():
    suite, fd, versions = sys.argv[1:]
    check_framework(json.loads(versions))
    fd = int(fd)
    os.set_inheritable(fd, False)
    write = os.write
    encode = json.dumps

    def emit(data):
        record = (encode(data, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
        while record:
            record = record[write(fd, record) :]

    root = Path(os.environ["SCI_BENCH_TASK_DIR"])

    class Project:
        # Core plugins are initialized without any candidate paths.
        @pytest.hookimpl(tryfirst=True)
        def pytest_load_initial_conftests(self, early_config, parser, args):
            sys.path[:0] = [str(root), str(root / "source")]
            sys.path.append(str(root.parents[1]))

        def pytest_collectreport(self, report):
            if report.failed:
                emit(["collection_error"])

    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(root), str(root / "source"), str(root.parents[1])]
    )
    emit(["ready"])
    code = pytest.main(
        [
            "-q",
            "--tb=short",
            "-p",
            "no:cacheprovider",
            "-c",
            "/dev/null",
            "--rootdir=" + suite,
            "--confcutdir=" + suite,
            suite,
        ],
        plugins=[Inventory(emit), Project()],
    )
    emit(["exit", int(code)])
    return int(code)


if __name__ == "__main__":
    raise SystemExit(main())
