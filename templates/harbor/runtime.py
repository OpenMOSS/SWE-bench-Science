"""Controller-side helpers for the isolated API adapters."""
from pathlib import Path

from rewardkit import WorkerError, WorkerSetupError

HERE = Path(__file__).resolve().parent
PUBLIC_TIMEOUT = 180


def configure(worker, work, inventory):
    global _worker, task, _inventory
    _worker, task, _inventory = worker, work, inventory


def public_files(work):
    return [work / name for name in ("source", "reproduce.py", "fixtures")]


def run(command, **kwargs):
    try:
        return _worker.run(command, **kwargs)
    except WorkerSetupError:
        _inventory.worker_fault = True
        raise
    except WorkerError as exc:
        raise RuntimeError("Candidate did not return a valid observation") from exc


def observe(data):
    extra = [HERE / "wire.py"] if (HERE / "wire.py").is_file() else []
    result = run("exec /usr/local/bin/python -I observe.py",
                 files=[task / "source", HERE / "observe.py", *extra],
                 stdin=data, timeout_sec=60)
    if result.returncode:
        raise RuntimeError("Observation failed")
    return result.stdout
