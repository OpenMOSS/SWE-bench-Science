"""Offline dependency checks run before importing the submitted project."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


# Only tools required by the task's own drivers and fixed build steps belong here.
# Alternatives use the same order as the corresponding drivers.
REQUIRED = {
    "004": ("make", "gcc", "g++"),
    "005": ("octave",),
    "006": ("make", "gcc", "g++"),
    "015": ("octave",),
    "016": ("gcc",),
    "018": ("gcc",),
    "025": ("octave",),
    "038": ("gcc",),
    "051": ("gfortran", "make"),
    "052": ("g++",),
    "058": ("cmake", "c++|g++|clang++"),
    "063": ("gcc",),
    "068": ("gcc",),
    "075": ("c++|g++|clang++",),
    "085": ("cmake", "gfortran"),
    "105": ("cmake", "c++|g++|clang++"),
    "118": ("gcc", "g++", "gfortran", "meson", "ninja|ninja-build"),
}


def requirements(task, source_build):
    return (*REQUIRED.get(task, ()), *(("gcc",) if source_build else ()))


def check_tool(requirement):
    for name in requirement.split("|"):
        path = shutil.which(name)
        if path:
            break
    else:
        raise RuntimeError(f"Required verifier tool is unavailable: {requirement}")
    cmd = [path, "--version"]
    expected = None
    if name == "octave":
        # Ensure the interpreter can start and evaluate a numerical expression.
        cmd = [
            path,
            "--no-gui",
            "--quiet",
            "--no-history",
            "--norc",
            "--eval",
            "fprintf('ready-%d\\n', sum([1, 2, 3]));",
        ]
        expected = b"ready-6"
    with tempfile.TemporaryDirectory() as scratch:
        ext = {"gcc": "c", "g++": "cpp", "clang++": "cpp", "c++": "cpp", "gfortran": "f90"}.get(
            name
        )
        if ext:
            src = Path(scratch) / ("probe." + ext)
            src.write_text(
                "program check\nend program check\n"
                if ext == "f90"
                else "int main(void) {return 0;}\n"
            )
            cmd = [path, str(src), "-o", "probe"]
        completed = subprocess.run(
            cmd,
            cwd=scratch,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            check=True,
            timeout=20,
        )
        if expected is not None and completed.stdout.strip() != expected:
            raise RuntimeError("Unexpected verifier interpreter response")
        if ext and not (Path(scratch) / "probe").is_file():
            raise RuntimeError("Verifier compiler did not produce an executable")


def check_inline_compiler():
    """Probe the exact C++ shared library path used by the offline FiPy task."""
    import ctypes

    with tempfile.TemporaryDirectory() as directory:
        src = Path(directory) / "probe.cc"
        target = src.with_suffix(".so")
        src.write_text(
            '#include <cmath>\n#include <cstdint>\n#include <cstddef>\n'
            'extern "C" double smoke(double x) { return std::fmod(x, 2.0); }\n',
            encoding="ascii",
        )
        subprocess.run(
            ["/usr/bin/g++", "-std=c++17", "-fPIC", "-shared", "-O3", src, "-o", target],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            check=True,
            timeout=25,
        )
        smoke = ctypes.CDLL(str(target)).smoke
        smoke.argtypes = [ctypes.c_double]
        smoke.restype = ctypes.c_double
        if smoke(5.5) != 1.5:
            raise RuntimeError("Unexpected result from inline compiler probe")

def check_framework(versions):
    import _pytest
    import pluggy
    import pytest

    if not sys.flags.isolated or os.environ.get("PYTEST_DISABLE_PLUGIN_AUTOLOAD") != "1":
        raise RuntimeError("Run pytest in an isolated interpreter without plugin autoload")
    for name, package, expected in (
        ("pytest", pytest, versions["pytest"]),
        ("_pytest", _pytest, versions["pytest"]),
        ("pluggy", pluggy, versions["pluggy"]),
    ):
        entry = Path(package.__file__).resolve()
        if entry != Path("/opt/swe/site") / name / "__init__.py" or package.__version__ != expected:
            raise RuntimeError(f"Unexpected verifier framework: {name}")
    if not callable(pytest.main) or not callable(pytest.hookimpl):
        raise RuntimeError("Incomplete pytest installation")


def main():
    if not sys.flags.isolated or os.geteuid() == 0 or os.getgroups():
        raise RuntimeError("An isolated, unprivileged preflight is required")
    check_framework(json.loads(sys.argv[1]))
    for tool in sys.argv[2:]:
        check_tool(tool)
    if os.environ.get("SCI_BENCH_TASK_ID") == "task_052":
        check_inline_compiler()
    print("Verifier dependencies ready")


if __name__ == "__main__":
    main()
