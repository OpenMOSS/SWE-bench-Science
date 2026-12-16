"""Bind a pinned suite to a non-executing observer interface; verify assertion preservation."""

import ast
import base64
from hashlib import sha256
import json
from pathlib import Path

OBSERVATION_TASKS = {"001", "021", "025", "036", "046", "070", "088", "103", "115", "116"}

SANDBOX = {
    "rewardkit/_worker_bootstrap.py": "WSizqnfVQCVbsQkW0l2FHowbx6cDoZnxoBOyA6l5vdg",
    "rewardkit/_worker_cleanup.py": "YnQfbuqCSkNETAoxfuu94qc8e2z_2uITXJqxKnDuE68",
    "rewardkit/sandbox.py": "tdW15etKu5-9jDI40hnz4lhk5nTNL_5whOXf0vxBcUQ",
    "harbor_rewardkit-0.2.4.dist-info/licenses/LICENSE": "xx0jnfkXJvxRnG63LTGOxlggYnIysveWIZ6H3PNdCrQ",
}


def rewardkit(site, dest):
    for key, h in SANDBOX.items():
        payload = (site / key).read_bytes()
        if base64.urlsafe_b64encode(sha256(payload).digest()).decode().rstrip("=") != h:
            raise ValueError("Unexpected Harbor RewardKit worker version")
        (dest / ("RewardKit-LICENSE" if key.endswith("LICENSE") else Path(key).name)).write_bytes(
            payload
        )


def checks(text):
    return sorted(
        ast.dump(e)
        for e in ast.walk(ast.parse(text))
        if isinstance(e, ast.Assert)
        or (
            isinstance(e, ast.Call)
            and isinstance(e.func, ast.Attribute)
            and (e.func.attr.startswith("assert") or e.func.attr == "raises")
        )
    )


def substitute(text, a, b, change):
    start = text.index(a)
    end = text.index(b, start)
    return text[:start] + change + text[end:]


def bindings(task, original, out):
    text = original
    if task == "001":
        text = substitute(
            text, "def _task_dir()", "def _remap_graph", "from adapter import graph\n\n\n"
        )
    if task == "021":
        text = substitute(
            text, "TASK_DIR =", "def _pairs", "from adapter import _gen_lammps_input_ideal\n\n\n"
        )
    if task == "025":
        text = text.replace(
            'TASK_DIR = Path(os.environ["SCI_BENCH_TASK_DIR"])',
            "from runtime import task as TASK_DIR\nfrom adapter import octave_run",
        )
        text = substitute(
            text,
            "    completed = subprocess.run(",
            "    assert completed.returncode",
            "    completed = octave_run(expression, GENERATED_DIR, output_path)\n",
        )
    if task == "036":
        vector = text.index("    lon = np.pad", text.index("def test_vector_sampling"))
        end = text.index("    assert np.all(np.isfinite(u_value))", vector)
        body = text[vector:end]
        text = (
            text[:vector]
            + "    u_value, v_value, wrapped_u, wrapped_v = vector_samples(lon, lat, qlon_value, qlat_value)\n"
            + text[end:]
        )
        helpers = text[
            text.index("def make_grid") : text.index("def assert_spherical_reconstruction")
        ]
        imports = original[
            original.index("from parcels import") : original.index("def latlon_to_xyz")
        ]
        wire = (
            "from __future__ import annotations\nimport numpy as np\nimport xarray as xr\nimport xgcm\n"
            + imports
            + helpers
            + "def vector_samples(lon, lat, qlon_value, qlat_value):\n"
            + body
            + "    return u_value, v_value, wrapped_u, wrapped_v\n"
        )
        if checks(wire):
            raise ValueError("Assertions must stay in the trusted process")
        (out / "wire.py").write_text(wire)
        text = substitute(
            text,
            "import xarray as xr",
            "def latlon_to_xyz",
            "from adapter import sample_fields, vector_samples, workflow\n\n\n",
        )
        text = text.replace(helpers, "")
        text = substitute(
            text,
            "    completed = subprocess.run(",
            "    assert completed.returncode",
            "    completed = workflow()\n",
        )
    if task == "046":
        text = text.replace("from stingray import ", "from adapter import ")
        text = text.replace("from stingray.fourier import ", "from adapter import ")
    if task == "070":
        text = substitute(
            text, "TASK_DIR =", "ELECTRON_MASS =", "from adapter import ProForma\n\n\n"
        )
    if task in {"088", "103"}:
        # Reuse the original data construction helpers inside the isolated
        # worker. No expected values, comparisons or tests are copied to it.
        if task == "088":
            wire = (
                "from __future__ import annotations\nimport numpy as np\n"
                + text[text.index("from xarray import") : text.index("def test_calendar")]
            )
            text = substitute(
                text,
                "TASK_DIR =",
                "def test_calendar",
                "import cftime\nfrom adapter import resample, shift\n\n\n",
            )
            text = substitute(
                text,
                "    ds = _build_year_one_dataset()",
                "    assert out.sizes",
                "    out = resample()\n\n",
            )
            for offset in ("MonthEnd", "YearBegin", "YearEnd"):
                text = text.replace(f"dt + {offset}()", f'shift(dt, "{offset}")')
        else:
            wire = (
                text[: text.index("TASK_DIR =")]
                + text[text.index("def install_scipy_stub") : text.index("def qbar_matrix")]
                + text[text.index("def make_pcomp") : text.index("SYMMETRIC_CASES =")]
            )
            text = substitute(
                text, "TASK_DIR =", "@dataclass", "from adapter import make_pcomp\n\n\n"
            )
            text = substitute(text, "def make_pcomp", "SYMMETRIC_CASES =", "")
        if checks(wire):
            raise ValueError("Assertions must stay in the trusted process")
        compile(wire, "<observation helpers>", "exec")
        (out / "wire.py").write_text(wire)
    if task in ("115", "116"):
        text = substitute(
            text,
            "_task_root =" if task == "115" else "DEFAULT_TASK_ROOT =",
            "def _material_and_section" if task == "115" else "def _public_displacement_vector",
            "from adapter import FEModel3D\n\n\n",
        )
    if checks(original) != checks(text) or original == text:
        raise ValueError("Unexpected suite changes for " + task)
    compile(text, "<bindings>", "exec")
    return text


def prepare(root, extra, controller, suite, t):
    out = controller / "adapters" / ("task_" + t)
    out.mkdir(exist_ok=True, parents=True)
    out.chmod(0o700)
    custom = extra / ("fem" if t in ("115", "116") else "task_" + t)
    for p in [root / "runtime.py", *(root / ("task_" + t)).glob("*.py"), *custom.glob("*.py")]:
        code = p.read_text().replace("from rewardkit import ", "from sandbox import ")
        (out / p.name).write_text(code)
    copies = out / "bindings"
    copies.mkdir(exist_ok=True)
    for p in suite.glob("*.py"):
        changes = bindings(t, p.read_text(), out)
        (copies / p.name).write_text(changes)
        print(t, p.name, len(checks(changes)), "assertions and raises")


def prepare_controller(controller, suite, task_id, site):
    """Materialize only the trusted controller and its task-specific bindings."""
    import shutil

    template = Path(__file__).resolve().parent
    controller.mkdir(parents=True, exist_ok=False)
    for name in (
        "grade.py",
        "portable_patch.py",
        "worker.py",
        "public_worker.py",
        "phase_events.py",
        "verifier_health.py",
    ):
        shutil.copyfile(template / name, controller / name)
    if task_id in OBSERVATION_TASKS:
        rewardkit(site, controller)
        shutil.copyfile(template / "isolated.py", controller / "isolated.py")
        prepare(template.parent / "harbor", template / "adapters", controller, suite, task_id)
        (controller / "adapters").chmod(0o700)


def materialize_suite(original: Path, directory: Path, contract: dict) -> Path:
    """Write the tests for this image using a verified snapshot and frozen case order."""
    import shutil

    source = {
        path.relative_to(original).as_posix(): sha256(path.read_bytes()).hexdigest()
        for path in original.rglob("*")
        if path.is_file() and not path.is_symlink()
    }
    if (
        source != contract["suite"]
        or not source
        or any(p.is_symlink() for p in original.rglob("*"))
        or directory.exists()
    ):
        raise ValueError("Unexpected private test source or destination")
    if contract["task_id"] != "052":
        shutil.copytree(original, directory)
        return directory

    filename = "test_nonuniform_finite_volume_geometry.py"
    if (
        source != {filename: "f5984e9aa475b3c58ece2a9e3b1a53eda34067066cfd39f7def96bd0f5cb950f"}
        or contract["expected_count"] != 16
        or contract["nodeids_sha256"]
        != "9c9f870f85e4ce2411eff482030d4112eabf52afd532c1fa326d72112fa92241"
    ):
        raise ValueError("Unexpected task 052 inventory")
    text = (original / filename).read_text(encoding="utf-8")
    bridge = Path(__file__).with_name("inline_fipy.py").read_text(encoding="utf-8")
    binding = _replace_fipy_helper(text, bridge)
    payload = binding.encode("utf-8")
    suite = {filename: sha256(payload).hexdigest()}
    digest = sha256(json.dumps(suite, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if digest != "8daa5a9ba7c1dbd9c8e5b72b8fd1c723e35a0546113b882e878b64f2950ae695":
        raise ValueError("Unreviewed task 052 adapter change")
    directory.mkdir()
    (directory / filename).write_bytes(payload)
    contract.update(suite=suite, private_sha256=digest)
    return directory


def _replace_fipy_helper(text: str, bridge: str) -> str:
    """Embed one compiler binding. Preserve every other statement and test assertion."""
    name = "_inline_kernel_emulator"

    def split(source):
        tree = ast.parse(source)
        helpers = [
            node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name
        ]
        if len(helpers) != 1 or helpers[0].decorator_list:
            raise ValueError("Expected one plain FiPy adapter")
        helper = helpers[0]
        if any(isinstance(n, ast.Assert) for n in ast.walk(helper)):
            raise ValueError("Unexpected assertion in the adapter")
        tree.body.remove(helper)
        return ast.dump(tree), helper

    body, old = split(text)
    _, new = split(bridge)
    replacement = ast.get_source_segment(bridge, new)
    if not replacement or ast.dump(old.args) != ast.dump(new.args):
        raise ValueError("FiPy adapter signature mismatch")
    lines = text.splitlines(keepends=True)
    lines[old.lineno - 1 : old.end_lineno] = [replacement + "\n"]
    result = "".join(lines)
    current, installed = split(result)
    if current != body or ast.dump(installed) != ast.dump(new) or checks(text) != checks(result):
        raise ValueError("Unexpected scientific test change")
    compile(result, "<task-052>", "exec")
    return result

def protected_inventory(public, contract):
    """Pin non-editable inputs to the same public inventory as the task layer."""
    canonical = json.dumps(public, sort_keys=True, separators=(",", ":")).encode()
    if sha256(canonical).hexdigest() != contract["public_sha256"]:
        raise ValueError("Unexpected public payload")
    roots = tuple(contract["roots"])
    fixed = {name: digest for name, digest in public.items() if not name.startswith(roots)}
    if "reproduce.py" not in fixed:
        raise ValueError("Missing fixed public runner")
    return fixed


def framework_versions(lock):
    """Use the same exact versions as the pinned, per-task dependency layer."""
    import re

    versions = {}
    for name in ("pytest", "pluggy"):
        matches = re.findall(r"^" + name + r"==([^\s]+)", lock, re.MULTILINE)
        if len(matches) != 1:
            raise ValueError(f"Expected one pinned {name} version in lock")
        versions[name] = matches[0]
    return versions
