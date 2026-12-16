"""Run only the public ProForma API in a disposable worker."""
import json
from pathlib import Path
from types import SimpleNamespace

from rewardkit import WorkerError, WorkerSetupError

PUBLIC_TIMEOUT = 60
HERE = Path(__file__).resolve().parent


def configure(worker, work, inventory):
    global _worker, _source, _inventory
    _worker, _source, _inventory = worker, work / "source", inventory


def public_files(work):
    return [work / name for name in ("source", "reproduce.py", "fixtures")]


class ProForma:
    """Query only the attributes requested by each original assertion."""

    def __init__(self, text):
        self.text = text

    @classmethod
    def parse(cls, text):
        return cls(text)

    def _read(self, field):
        try:
            response = _worker.run(
                "exec /usr/local/bin/python -I observe.py",
                files=[_source, HERE / "observe.py"],
                stdin=json.dumps([self.text, field]).encode(), timeout_sec=30,
            )
        except WorkerSetupError:
            _inventory.worker_fault = True
            raise
        except WorkerError as exc:
            raise RuntimeError("Observation failed") from exc
        if response.returncode:
            raise RuntimeError("Candidate did not return " + field)
        return json.loads(response.stdout)

    @property
    def charge_state(self):
        charge = self._read("charge")
        return None if charge is None else SimpleNamespace(charge=charge)

    @property
    def mass(self):
        return self._read("mass")

    def mz(self):
        return self._read("mz")

    def __str__(self):
        return self._read("text")
