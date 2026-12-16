"""Record the public finite-element model API, keeping all checks in pytest."""

import json
from functools import partial
from types import SimpleNamespace

import runtime
from runtime import configure, observe


class InvalidObservation(BaseException):
    """Cannot satisfy a test that expects the analysis to raise Exception."""


class FEModel3D:
    def __init__(self):
        self._commands = []

    def __getattr__(self, key):
        if key in ("analyze", "analyze_PDelta", "analyze_pushover", "analyze_linear"):
            return partial(self._analyze, key)
        if key in (
            "add_load_combo",
            "add_material",
            "add_member",
            "add_member_dist_load",
            "add_node",
            "add_node_load",
            "add_section",
            "def_releases",
            "def_support",
            "def_support_spring",
        ):
            return lambda *a, **kw: self._commands.append([key, a, kw])
        raise AttributeError(key)

    def _analyze(self, name, *args, **kwargs):
        matrices = runtime.task.name == "task_116"
        request = [self._commands, name, args, kwargs, matrices]
        try:
            doc = json.loads(observe(json.dumps(request, default=lambda v: v.item()).encode()))
            if type(doc) is dict and set(doc) == {"rejected"} and doc["rejected"] is True:
                self.solution = None
            else:
                if "solution" in doc:
                    self.solution = doc["solution"]
                self.nodes = {k: SimpleNamespace(**fields) for k, fields in doc["nodes"].items()}
                self._operators = doc.get("operators")
                return
        except Exception as exc:
            raise InvalidObservation("Incomplete analysis observation") from exc
        raise RuntimeError("Analysis raised an exception")

    def Ke(self, combo, *, log, check_stability, sparse):
        if combo != "Combo 1" or log or check_stability or sparse:
            raise ValueError("Unexpected stiffness request")
        return self._operators[0]

    def FER(self, combo):
        if combo != "Combo 1":
            raise ValueError(combo)
        return self._operators[1]

    def P(self, combo):
        if combo != "Combo 1":
            raise ValueError(combo)
        return self._operators[2]
