"""Isolated offline patch verifier for the with-materials task set.

Run as the sole privileged controller in a disposable verifier container.
No candidate Python modules or configuration are loaded in this process.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import signal
import stat
import subprocess as sp
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
LOG = Path("/logs/verifier")
PATCH = Path("/logs/artifacts/model.patch")
PYTHON = "/usr/local/bin/python"
PATH = "/opt/swe/site/bin:/usr/local/bin:/usr/bin:/bin"
PUBLIC_UID, PRIVATE_UID, BUILD_UID = 64101, 64102, 64103
BUILD = {
    "python_setup": ["build_ext", "--inplace"],
    "python_setup_clib": ["build_clib", "build_ext", "--inplace"],
}
MAX_PATCH = 128 * 1024 * 1024
sys.path.insert(0, str(HERE))
from portable_patch import apply


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check(b, reason):
    if not b:
        raise ValueError(reason)


def publish(filename, value):
    out = LOG / filename
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temp.replace(out)


class SubmissionError(ValueError):
    """A submitted change falls outside the accepted workspace."""


def allowed(condition, reason):
    if not condition:
        raise SubmissionError(reason)


def checkout(repo, contract, base):
    check(
        not PATCH.parent.is_symlink()
        and PATCH.is_file()
        and not PATCH.is_symlink()
        and PATCH.stat().st_nlink == 1
        and PATCH.stat().st_size <= MAX_PATCH,
        "Required regular model.patch is missing or exceeds the byte limit",
    )
    check({x.name for x in PATCH.parent.iterdir()} == {PATCH.name}, "Unexpected artifact")
    tree = contract["tree"]
    objects = base / "objects"
    objects.mkdir(mode=0o700)
    env = {
        "PATH": "/usr/bin:/bin",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_INDEX_FILE": str(base / "index"),
        "GIT_OBJECT_DIRECTORY": str(objects),
        "GIT_ALTERNATE_OBJECT_DIRECTORIES": str(repo / ".git/objects"),
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "safe.directory",
        "GIT_CONFIG_VALUE_0": str(repo),
    }

    def git(*args):
        return sp.check_output(["git", *args], cwd=repo, env=env, timeout=100)

    check(git("rev-parse", "HEAD^{tree}").decode().strip() == tree, "Unexpected baseline")
    check(git("rev-parse", "HEAD").decode().strip() == contract["commit"], "Unexpected revision")
    git("read-tree", tree)
    try:
        removed = apply(repo, PATCH, contract, env)
    except (ValueError, sp.CalledProcessError) as exc:
        # Invalid changes against a verified baseline. Git fatal errors (128)
        # can mean a broken object database or disk trouble. Leave them unscored.
        if isinstance(exc, sp.CalledProcessError) and exc.returncode != 1:
            raise
        raise SubmissionError(str(exc)) from exc
    changed = git("diff-index", "--cached", "--no-renames", "--name-only", "-z", tree)
    paths = [p.decode("utf-8") for p in changed.split(b"\0") if p]
    allowed(paths or not PATCH.stat().st_size, "Nonempty patch did not change the task")
    roots = tuple(contract["roots"])
    for p in paths:
        allowed(p.startswith(roots), "Patch touches a protected task file")
        allowed(
            not any(x in (".git", ".gitattributes", ".gitmodules") for x in Path(p).parts),
            "Patch changes Git metadata",
        )
    entries = git("ls-files", "--stage", "-z").split(b"\0")
    allowed(
        all(e.split(b" ", 1)[0] in (b"100644", b"100755") for e in entries if e),
        "Only regular files can enter the candidate workspace",
    )
    work = base / "tasks" / repo.name
    work.parent.mkdir(mode=0o755)
    git("checkout-index", "--all", "--prefix=" + str(work) + "/")
    check(work.is_dir(), "No task files exported")
    for name in contract["generated"]:
        (work / name).unlink(missing_ok=True)
    return work, {
        "candidate_tree": git("write-tree").decode().strip(),
        "excluded_artifacts": removed,
        "patch_sha256": digest(PATCH.read_bytes()),
        "task_id": contract["task_id"],
        "changed_files": paths,
    }


def terminate(uid, pid):
    # There is one worker of a given uid in this one-trial container. Kill its
    # session and any orphaned descendants before switching phases.
    try:
        os.killpg(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    for _ in range(10):
        living = []
        for child in Path("/proc").iterdir():
            if not child.name.isdecimal():
                continue
            try:
                status = (child / "status").read_text()
                if f"\nUid:\t{uid}\t" in status:
                    if "\nState:\tZ" not in status:
                        living.append(int(child.name))
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                pass
        if not living:
            return
        for n in living:
            try:
                os.kill(n, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(0.02)
    raise RuntimeError("Worker did not terminate")


def parent_limits():
    import ctypes

    if ctypes.CDLL(None, use_errno=True).prctl(38, 1, 0, 0, 0) != 0:
        raise RuntimeError("Worker must run with no-new-privileges")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024**3, 1024**3))


def run(phase, cmd, cwd, uid, work, settings, seconds, report=None):
    home = work.parents[1] / ("home-" + phase)
    home.mkdir(mode=0o700)
    os.chown(home, uid, uid)
    env = {
        **settings,
        "PATH": PATH,
        "HOME": str(home),
        "USER": "runner",
        "LOGNAME": "runner",
        "TMPDIR": str(home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "SCI_BENCH_TASK_ID": work.name,
        "SCI_BENCH_TASK_DIR": str(work),
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "OMP_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "NUMEXPR_MAX_THREADS": "2",
        "HF_HUB_OFFLINE": "1",
        "PIP_NO_INDEX": "1",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    path = LOG / (phase + ".log")
    with path.open("wb") as out:
        proc = sp.Popen(
            cmd,
            cwd=cwd,
            env=env,
            user=uid,
            group=uid,
            extra_groups=[],
            start_new_session=True,
            stdout=out,
            stderr=sp.STDOUT,
            stdin=sp.DEVNULL,
            umask=0o022,
            preexec_fn=parent_limits,
            pass_fds=() if report is None else (report,),
        )
        try:
            code = proc.wait(timeout=seconds)
        except sp.TimeoutExpired:
            if phase == "preflight":
                raise
            # This controller enforced the task's own phase budget.
            code = 124
        finally:
            terminate(uid, proc.pid)
            proc.wait(timeout=5)
    if phase == "preflight" and code != 0:
        raise RuntimeError("Verifier dependency check failed. See preflight.log")
    return code


def regular(path):
    attrs = path.lstat()
    check(
        stat.S_ISREG(attrs.st_mode) and attrs.st_nlink == 1,
        "Expected a regular, unlinked task file",
    )
    return attrs


def permissions(root, uid, fixed):
    # Sticky root permits new output directories, while protecting the names
    # of files and directories owned by the controller. Fixed subtrees are
    # read-only. A worker never owns the directory that contains them.
    os.chown(root, 0, uid)
    root.chmod(0o1770)
    for p in root.rglob("*"):
        check(not p.is_symlink(), "Unexpected symbolic link")
        directory = p.is_dir()
        executable = directory or regular(p).st_mode & 0o111
        protected = p.relative_to(root).parts[0] in fixed
        os.chown(p, 0 if protected else uid, uid, follow_symlinks=False)
        # Keep the owner's write bit. A public driver may copy a fixture
        # tree and write to its own fresh copy. Only root owns the original.
        p.chmod(0o755 if executable else 0o644)


def verify_materials(root, expected):
    # Validate the complete fixed subtrees, including names and file types.
    # The task may also have created unrelated top-level outputs.
    fixed = {rel.split("/", 1)[0] for rel in expected}
    check(expected and "reproduce.py" in fixed, "Missing fixed material inventory")
    observed = {}
    for name in fixed:
        top = root / name
        check(not top.is_symlink(), "Invalid fixed task entry")
        for p in top.rglob("*") if top.is_dir() else [top]:
            check(not p.is_symlink(), "Invalid fixed task entry")
            if p.is_dir():
                continue
            regular(p)
            observed[p.relative_to(root).as_posix()] = digest(p.read_bytes())
    check(observed == expected, "Fixed task materials changed")
    return fixed


def preflight(work, contract):
    from verifier_health import requirements

    scratch = work.parents[1] / "preflight"
    scratch.mkdir(mode=0o755)
    tools = requirements(contract["task_id"], contract["source_build"])
    run(
        "preflight",
        [
            PYTHON,
            "-I",
            "-B",
            str(HERE / "verifier_health.py"),
            json.dumps(contract["framework"]),
            *tools,
        ],
        scratch,
        BUILD_UID,
        work,
        contract["env"],
        90,
    )


def validate(events, contract, code):
    check(type(code) is int and code in (0, 1), "Invalid test runner status")
    check(
        type(events) is list
        and len(events) >= 2
        and all(type(x) is list for x in events)
        and len(events[0]) == len(events[-1]) == 2
        and events[0][0] == "collection"
        and events[-1] == ["exit", code]
        and type(events[-1][1]) is int,
        "Missing or incomplete test report",
    )
    ids = events[0][1]
    check(
        type(ids) is list and all(type(i) is str and i and "\n" not in i for i in ids),
        "Invalid test IDs",
    )
    check(len(events) == 3 * len(ids) + 2, "Wrong number of phase reports")
    check(len(ids) == len(set(ids)) == contract["expected_count"] > 0, "Unexpected test count")
    fingerprint = digest("".join(x + "\n" for x in ids).encode())
    check(fingerprint == contract["nodeids_sha256"], "Unexpected test inventory or order")
    outcomes = []
    failures = []
    for i, node in enumerate(ids):
        for j, phase in enumerate(("setup", "call", "teardown")):
            entry = events[1 + 3 * i + j]
            check(
                len(entry) == 6 and entry[:3] == ["result", node, phase],
                "Unexpected test phase or order",
            )
            outcome, xfail, kind = entry[3:]
            check(xfail is False, "Unexpected xfail")
            if outcome == "failed" and phase == "call":
                check(kind in ("assertion", "exception"), "Missing failure category")
            else:
                check(outcome == "passed" and kind is None, "Incomplete, skipped or invalid phase")
            if phase == "call":
                outcomes.append(outcome)
                failures.append(kind)
    passed = outcomes.count("passed")
    check((code == 0) == (passed == len(ids)), "Inconsistent pytest exit")
    return {
        "collected": len(ids),
        "passed": passed,
        "failed": len(ids) - passed,
        "nodeids": ids,
        "nodeids_sha256": fingerprint,
        "return_code": int(code),
        "error_mask": "".join("0" if x == "passed" else "1" for x in outcomes),
        "outcomes": outcomes,
        "failure_kinds": failures,
    }


def finish(record, events, code, contract, work):
    verify_materials(work, contract["protected"])
    private = validate(events, contract, code)
    record["private"] = private
    record["score_mode"] = "private_only"
    record.update(score_status="scored", reward=int(private["failed"] == 0))
    return record


def interruption(record, contract, phase, code, events=()):
    """Keep only verified completed calls. Never invent outcomes for unrun tests."""
    ids, outcomes = [], []
    if events and isinstance(events[0], list) and len(events[0]) == 2 and events[0][0] == "collection":
        candidate_ids = events[0][1]
        if (isinstance(candidate_ids, list) and all(isinstance(v, str) for v in candidate_ids)\
                and len(candidate_ids) == contract["expected_count"]
                and digest("".join(v + "\n" for v in candidate_ids).encode())
                == contract["nodeids_sha256"]):
            ids = candidate_ids
            for i, node in enumerate(ids):
                parts = events[1 + i * 3:4 + i * 3]
                if len(parts) != 3 or any(
                    not isinstance(e, list) or len(e) != 6 or e[:3] != ["result", node, stage] or e[4] is not False
                    for e, stage in zip(parts, ("setup", "call", "teardown"))
                ):
                    break
                if parts[0][3] != "passed" or parts[2][3] != "passed" or parts[1][3] not in ("passed", "failed"):
                    break
                outcomes.append(parts[1][3])
    count = contract["expected_count"]
    # Even if every call returned, an interrupted worker did not finish.
    private = dict(
        nodeids=ids, collected=len(ids), expected=count, outcomes=outcomes,
        passed=outcomes.count("passed"), failed=outcomes.count("failed"),
        unconfirmed=count-len(outcomes), return_code=code if phase == "private" else None,
        error_mask="".join("01"[v == "failed"] for v in outcomes) + "?" * (count-len(outcomes)),
    )
    record.setdefault("public", dict(collected=0, passed=0, return_code=None))
    record.update(private=private, score_mode="private_only", score_status="scored",
                  reward=0, interruption={"phase": phase, "return_code": code})
    return record


def grade(contract, repo, suite, base):
    started = time.monotonic()
    inventory = {
        p.relative_to(suite).as_posix(): digest(p.read_bytes())
        for p in suite.rglob("*")
        if p.is_file()
    }
    check(inventory == contract["suite"] and inventory, "Private suite changed")
    record = dict(task_id=contract["task_id"], patch_sha256=digest(PATCH.read_bytes())
                  if PATCH.is_file() and not PATCH.is_symlink() and PATCH.stat().st_size <= MAX_PATCH else None,
                  candidate_tree=None, changed_files=[], excluded_artifacts=[])
    record.update(version=contract["version"], baseline_tree=contract["tree"],
                  public_sha256=contract["public_sha256"], private_sha256=contract["private_sha256"],
                  report_profile=contract["report_profile"])
    try:
        work, selection = checkout(repo, contract, base)
    except SubmissionError:
        return interruption(record, contract, "submission", None)
    record.update(selection)
    protected = contract["protected"]
    fixed = verify_materials(work, protected)
    preflight(work, contract)
    config, limit = contract["env"], contract["timeouts"]
    # Let the controller finish writing the report before the outer verifier deadline.
    deadline = started + contract["verifier_timeout_sec"] - 10

    def remaining(stage):
        return max(1, min(limit[stage], int(deadline - time.monotonic())))

    if contract["source_build"]:
        permissions(work, BUILD_UID, fixed)
        args = BUILD[contract["source_build"]]
        code = run(
            "build",
            [PYTHON, "setup.py", *args],
            work / "source",
            BUILD_UID,
            work,
            config,
            remaining("build"),
        )
        if code:
            return interruption(record, contract, "build", code)
        verify_materials(work, protected)
    permissions(work, PRIVATE_UID, fixed)
    public = base / "disposable" / work.name
    public.parent.mkdir(mode=0o755)
    shutil.copytree(work, public)
    permissions(public, PUBLIC_UID, fixed)
    # A premature interpreter exit cannot count as a completed reproduction.
    with tempfile.TemporaryFile(dir=LOG) as receipt:
        fd = receipt.fileno()
        code = run(
            "public",
            [PYTHON, "-I", "-B", str(HERE / "public_worker.py"), str(fd)],
            public,
            PUBLIC_UID,
            public,
            config,
            remaining("public"),
            fd,
        )
        receipt.seek(0)
        finished = receipt.read(40) == f"finished:{code}".encode()
    verify_materials(public, protected)
    if not finished or code not in (0, 1, 2):
        code = 2
    record["public"] = {"collected": 1, "passed": int(code == 0), "return_code": code}
    if code == 2:
        record["public"]["status"] = "runner_failure"
    shutil.rmtree(public.parent)
    if contract.get("adapter"):
        from isolated import evaluate

        events, code = evaluate(contract, work, suite, base, remaining("private"))
        if code == 124:
            return interruption(record, contract, "private", code, events)
        return finish(record, events, code, contract, work)
    # Only the private worker can read the private suite. The public and build
    # workers have separate identities and have been reaped before this step.
    suite_root = base / "private_tests"
    suite_root.mkdir(mode=0o750)
    os.chown(suite_root, 0, PRIVATE_UID)
    private = suite_root / work.name
    shutil.copytree(suite, private)
    for p in [private, *private.rglob("*")]:
        os.chown(p, 0, PRIVATE_UID)
        p.chmod(0o750 if p.is_dir() else 0o640)
    with tempfile.TemporaryFile(dir=LOG) as report:
        fd = report.fileno()
        code = run(
            "private",
            [
                PYTHON,
                "-I",
                "-B",
                str(HERE / "worker.py"),
                str(private),
                str(fd),
                json.dumps(contract["framework"]),
            ],
            base,
            PRIVATE_UID,
            work,
            config,
            remaining("private"),
            fd,
        )
        check(os.fstat(fd).st_size <= 8 * 1024 * 1024, "Oversized test report")
        report.seek(0)
        lines = report.readlines()
        check(lines and lines[0] == b'["ready"]\n', "Private worker did not initialize")
        events = [json.loads(line) for line in lines[1:] if line.endswith(b"\n")]
        # A collection failure, timed-out calculation or failed child process
        # after verified startup is distinct from a missing grading report.
        complete = events and events[-1] == ["exit", code]
        collection_failed = code == 2 and complete and ["collection_error"] in events
        if (not complete and code in (-signal.SIGKILL, -signal.SIGSEGV, -signal.SIGABRT, 124)) or collection_failed:
            return interruption(record, contract, "private", code, events)
    return finish(record, events, code, contract, work)


def main():
    os.umask(0o022)
    LOG.mkdir(parents=True, exist_ok=True)
    LOG.chmod(0o700)
    for name in (
        "reward.json",
        "reward.txt",
        "details.json",
        "error.json",
        "review.json",
        "reward.tmp",
    ):
        (LOG / name).unlink(missing_ok=True)
    try:
        check(os.getuid() == 0, "Run the trusted controller as the verifier container user")
        check(
            {p.name for p in Path("/sys/class/net").iterdir()} == {"lo"},
            "The verifier must run without external network interfaces",
        )
        check(len(sys.argv) == 1, "The verifier does not accept command-line overrides")
        config = json.loads((HERE / "contract.json").read_bytes())
        check(LOG.stat().st_uid == 0, "Verifier output must be controller-owned")
        check(
            config.get("adapter")
            == (
                config["task_id"] if config["report_profile"] == "rewardkit-observations" else None
            ),
            "Unexpected verifier execution profile",
        )
        check((HERE / "private_tests").stat().st_mode & 0o077 == 0, "Unprotected private suite")
        for name, expected in config["runtime_files"].items():
            check(
                digest((HERE / name).read_bytes()) == expected, "Unexpected verifier runtime file"
            )
        task = "task_" + config["task_id"]
        with tempfile.TemporaryDirectory(dir="/run", prefix="grade-") as scratch:
            base = Path(scratch)
            base.chmod(0o755)
            result = grade(config, Path("/app") / task, HERE / "private_tests", base)
        publish("details.json", result)
        publish("reward.json", {"reward": result["reward"]})
    except Exception as exc:
        publish(
            "error.json",
            {
                "score_status": "invalid",
                "failure_class": type(exc).__name__,
                "reason": str(exc)[:650],
            },
        )
        raise


if __name__ == "__main__":
    raise SystemExit(main())
