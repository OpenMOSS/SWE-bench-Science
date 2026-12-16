"""Collect-only product paths from the trusted build scripts, never from a submission."""

import ast
from pathlib import Path


def collect_outputs(repo: Path, task_id: str) -> list[str]:
    source = repo / "source"
    outputs = []
    if task_id in ("004", "006"):
        makefile = (source / "src/utils/htslib/Makefile").read_text()
        if "config.h:" not in makefile:
            raise ValueError("Review the bundled HTSlib build")
        outputs = ["src/utils/htslib/config.h", "src/utils/version/version_git.h"]
    elif task_id == "068":
        makefile = (source / "Makefile").read_text()
        for rule in ("config.h:", "config_vars.h:"):
            if rule not in makefile:
                raise ValueError("Review the HTSlib configuration targets")
        outputs = ["config.h", "config_vars.h"]
    elif task_id in ("016", "018"):
        # MACS3 uses Cython's pure Python mode. The first file of each
        # Extension is translated. Additional C sources are hand-written.
        for call in ast.walk(ast.parse((source / "setup.py").read_bytes())):
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id == "Extension"
            ):
                name = Path(ast.literal_eval(call.args[1].elts[0]))
                if (
                    name.is_absolute()
                    or ".." in name.parts
                    or name.parts[0] != "MACS3"
                    or name.suffix != ".py"
                    or not (source / name).is_file()
                ):
                    raise ValueError("Review the MACS3 extension declaration")
                outputs.append(str(name.with_suffix(".c")))
        if len(set(outputs)) != 25:
            raise ValueError("Review the MACS3 extension inventory")
    elif task_id == "017":
        name = "gammapy/stats/fit_statistics_cython.pyx"
        if not (source / name).is_file() or name not in (source / "setup.py").read_text():
            raise ValueError("Review the Gammapy extension declaration")
        outputs = [str(Path(name).with_suffix(".c"))]
    elif task_id == "083":
        cmake = (source / "CMakeLists.txt").read_text()
        outputs = ["dps.cpp", "utils_np.c"]
        if not all("OUTPUT " + name in cmake for name in outputs):
            raise ValueError("Review CMake extension outputs")
    if any((source / name).exists() for name in outputs):
        raise ValueError("An additional output is now an input file")
    return sorted("source/" + name for name in outputs)


def build_directories(repo: Path, task_id: str) -> list[str]:
    if task_id != "058":
        return []
    name = "source/.science_bench_build/"
    workflow = (repo / "workflow/openmc_workflow.py").read_text()
    if (repo / name).exists() or 'BUILD_DIR = SOURCE_DIR / ".science_bench_build"' not in workflow:
        raise ValueError("Review the OpenMC build directory")
    return [name]
