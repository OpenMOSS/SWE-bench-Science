"""Validate the generated simulation input in the controller."""
import json

from runtime import PUBLIC_TIMEOUT, configure, observe, public_files


def _gen_lammps_input_ideal(**kwargs):
    result = json.loads(observe(json.dumps(kwargs).encode()))
    if result == {"exception": "AssertionError"}:
        raise AssertionError("Candidate rejected parameters")
    if not isinstance(result, str):
        raise TypeError("Expected simulation input text")
    return result
