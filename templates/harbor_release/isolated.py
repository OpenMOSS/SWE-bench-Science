"""Run trusted assertions over observations from isolated Harbor RewardKit workers."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import signal
import sys

HERE = Path(__file__).resolve().parent


def evaluate(contract, work, suite, base, budget):
    from sandbox import Worker

    os.environ.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTHONDONTWRITEBYTECODE="1")
    os.environ.pop("PYTEST_ADDOPTS", None)
    os.environ.pop("PYTEST_PLUGINS", None)
    os.environ.update(contract["env"])
    import pytest
    from phase_events import Inventory
    from verifier_health import check_framework

    check_framework(contract["framework"])

    adapter_dir = HERE / "adapters" / ("task_" + contract["task_id"])
    sys.path.insert(0, str(adapter_dir))
    import adapter

    # No candidate module, path, environment or pytest hook enters this interpreter.
    events = []
    inventory = Inventory(events.append)
    private = base / "trusted"
    private.mkdir(mode=0o700)
    private_suite = private / work.name
    shutil.copytree(adapter_dir / "bindings", private_suite)
    steps = {p.name for p in suite.glob("*.py")}
    if steps != {p.name for p in private_suite.glob("*.py")}:
        raise ValueError("Incomplete trusted test bindings")
    worker = Worker(
        private_paths=(private, Path("/logs/verifier"), base / "tasks"),
        env={
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "MKL_NUM_THREADS": "1",
            "NUMEXPR_MAX_THREADS": "2",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HUB_OFFLINE": "1",
            "PIP_NO_INDEX": "1",
            **contract["env"],
        },
    )
    adapter.configure(worker, work, inventory)
    def expired(signum, frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGALRM, expired)
    signal.alarm(budget)
    try:
        code = int(
            pytest.main(
                [
                    "-q",
                    "--tb=short",
                    "-p",
                    "no:cacheprovider",
                    "-c",
                    "/dev/null",
                    "--rootdir=" + str(private_suite),
                    "--confcutdir=" + str(private_suite),
                    "--import-mode=importlib",
                    str(private_suite),
                ],
                plugins=[inventory],
            )
        )
    finally:
        expired_budget = signal.alarm(0) == 0
        signal.signal(signal.SIGALRM, previous)
    if expired_budget and code == 2 and not inventory.worker_fault:
        return events, 124
    if code not in (0, 1) or inventory.worker_fault:
        raise RuntimeError("Incomplete isolated test run or worker initialization failure")
    events.append(["exit", code])
    return events, code
