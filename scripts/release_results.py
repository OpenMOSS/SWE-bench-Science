"""Validate completed Harbor results against a pinned release. All checks run on the host."""

from __future__ import annotations
import hashlib
import stat
import json
from pathlib import Path
import re


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_regular(root, name):
    path = root
    require(not path.is_symlink() and path.is_dir(), "Expected a regular trial directory")
    for part in Path(name).parts:
        path = path / part
        require(not path.is_symlink(), f"Symlink in {name}")
    require(path.is_file(), f"Missing regular file {name}")
    require(
        stat.S_ISREG(path.stat().st_mode) and path.stat().st_size <= 128 * 1024**2,
        f"Invalid file size or type in {name}",
    )
    return path.read_bytes()


def checked_report(report, reward, row=None):
    """Recompute private-only reward. Only completed inventories can earn one."""
    require(type(report) is dict and type(reward) is dict, "Missing verifier result")
    require(report.get("score_status") == "scored" and not any(
        k in report for k in ("error", "invalid", "review_required", "review_reasons")
    ), "Unscored or conflicting verifier result")
    require(re.fullmatch(r"[0-9]{3}", report["task_id"]) and report["score_mode"] == "private_only",
            "Unexpected task or scoring rule")
    stopped = report.get("interruption")
    phase = None
    if "interruption" in report:
        require(type(stopped) is dict, "Invalid interruption")
        phase, code = stopped["phase"], stopped["return_code"]
        require(phase in ("submission", "build", "private"), "Unexpected stop phase")
        require(code is None if phase == "submission" else type(code) is int and code != 0,
                "Missing failure evidence")
    require(re.fullmatch("[a-f0-9]{40}", report["baseline_tree"]), "Invalid baseline")
    tree = report["candidate_tree"]
    require(tree is None if phase == "submission" else type(tree) is str and re.fullmatch("[a-f0-9]{40}", tree),
            "Invalid candidate tree")
    for key in ("private_sha256", "public_sha256", "patch_sha256"):
        require(re.fullmatch("[a-f0-9]{64}", report[key]), "Missing digest")
    if row is not None:
        for k, source in {
            "task_id": "release_id", "baseline_tree": "tree", "version": "version",
            "private_sha256": "private_suite_sha256", "public_sha256": "public_payload_sha256",
            "report_profile": "report_profile", "score_mode": "score_mode",
        }.items():
            require(report[k] == row[source], f"Release mismatch in {k}")
    p = report["private"]
    ids, states, n = p["nodeids"], p["outcomes"], p["collected"]
    expected = p["expected"] if stopped else n
    require(type(expected) is int and expected > 0 and type(n) is int and n in (0, expected)
            and type(ids) is list and len(ids) == n and len(set(ids)) == n
            and all(type(x) is str and x and "\n" not in x and "\r" not in x for x in ids),
            "Invalid private inventory")
    fingerprint = hashlib.sha256(("".join(x+"\n" for x in ids)).encode()).hexdigest()
    if row is not None:
        require(expected == row["expected_count"] and (not ids or fingerprint == row["test_inventory_sha256"]),
                "Unexpected private inventory")
    require(type(states) is list and len(states) <= n and set(states) <= {"passed", "failed"},
            "Invalid private observations")
    for key in ("passed", "failed"):
        require(type(p[key]) is int and p[key] == states.count(key), "Invalid private counts")
    mask = "".join("1" if x == "failed" else "0" for x in states)
    missing = expected - len(states)
    require(p["error_mask"] == mask + "?" * missing, "Private mask mismatch")
    if stopped:
        require(p["unconfirmed"] == missing and (not n or phase == "private")
                and p["return_code"] == (code if phase == "private" else None),
                "Inconsistent interrupted run")
        score = 0
    else:
        require(not missing and p["nodeids_sha256"] == fingerprint and type(p["return_code"]) is int
                and p["return_code"] == int(p["failed"] > 0), "Incomplete or inconsistent run")
        kinds = p["failure_kinds"]
        require(type(kinds) is list and len(kinds) == n and all(
            k is None if state == "passed" else k in ("assertion", "exception")
            for state, k in zip(states, kinds)
        ), "Invalid private failure categories")
        score = int(p["failed"] == 0)
    pub = report["public"]
    if phase in ("submission", "build"):
        require(pub == dict(collected=0, passed=0, return_code=None), "Expected unrun public check")
    else:
        require(all(type(pub[k]) is int for k in ("passed","collected","return_code"))
                and pub["collected"] == 1 and pub["return_code"] in (0,1,2)
                and pub["passed"] == int(pub["return_code"] == 0)
                and not pub.get("review_required"), "Invalid public diagnostic")
    require(type(report["reward"]) is int and type(reward.get("reward")) is int
            and report["reward"] == score and reward == {"reward": score}, "Invalid reward")
    return score


# Pinned Harbor 0.28.0 can grade artifacts after a terminal agent event.
# A verifier error or infrastructure failure never qualifies.
GRADABLE_AGENT_EVENTS = frozenset(
    {
        "AgentTimeoutError",
        "NonZeroAgentExitCodeError",
        "ContextWindowExceededError",
        "OutputTokenExceededError",
        "ContextLengthExceededError",
        "OutputLengthExceededError",
        "AgentSafetyRefusalError",
        "ContentPolicyViolationError",
    }
)


def agent_event(info):
    error = info["exception_info"]
    if error is None:
        return None
    policy = error.get("policy", {})
    require(
        error["exception_type"] in GRADABLE_AGENT_EVENTS
        and not error.get("policy_override")
        and policy.get("should_grade") is True
        and policy.get("has_valid_reward") is True
        and not info["config"].get("override_error_policy"),
        "Not a gradable agent event",
    )
    return error["exception_type"]


def task_digest(task: Path, row):
    """Harbor 0.28 hashes the task files other than metadata.json in path order."""
    files = {
        "task.toml",
        "instruction.md",
        "tests/docker-compose.yaml",
        "environment/docker-compose.yaml",
    }
    found = set()
    for f in task.rglob("*"):
        require(not f.is_symlink(), "Unexpected symlink in a prepared task")
        if f.is_dir():
            continue
        found.add(f.relative_to(task).as_posix())
    require(
        found == files | {"metadata.json"}
        and json.loads(read_regular(task, "metadata.json")) == row,
        "Unexpected prepared task contents",
    )
    digest = hashlib.sha256()
    for name in sorted(files):
        h = hashlib.sha256(read_regular(task, name)).hexdigest()
        if name == "instruction.md":
            require(h == row["instruction_sha256"], "Unexpected instruction digest")
        digest.update(f"{name}\0{h}\n".encode())
    return "sha256:" + digest.hexdigest()


def validate_trial(root: Path, row=None, agent=None, *, expected_patch=None, expected_task=None):
    """A failed collect, invalid report or missing artifact is an error, never a score."""

    def data(name):
        return json.loads(read_regular(root, name))

    info = data("result.json")
    require(
        info["reward_valid"] is True
        and not info.get("step_results")
        and not info["config"].get("override_error_policy")
        and info["verifier"]["started_at"]
        and info["verifier"]["finished_at"]
        and info["verifier_environment_mode"] == "separate",
        "Incomplete or failed Harbor trial",
    )
    agent_event(info)
    for name in ("error.json", "reward.txt", "review.json"):
        marker = root / "verifier" / name
        require(not marker.exists() and not marker.is_symlink(), "Conflicting verifier output")
    report = data("verifier/details.json")
    score = checked_report(report, data("verifier/reward.json"), row)
    t = report["task_id"]
    require(info["task_name"] == "openmoss/swe-bench-science-" + t, "Wrong Harbor task")
    require(
        info["verifier_result"]["rewards"] == {"reward": score}
        and type(info["verifier_result"]["rewards"]["reward"]) in (int, float),
        "Wrong Harbor reward",
    )
    lock = data("lock.json")
    require(
        lock["task"]["name"] == "task_" + t
        and lock["task"]["version"] == report["version"]
        and re.fullmatch("sha256:[a-f0-9]{64}", lock["task"]["digest"])
        and lock["verifier"]["environment_mode"] == "separate"
        and lock["verifier"]["disable"] is False
        and lock["environment"]["type"] == "docker",
        "Incorrect trial lock",
    )
    if expected_task is not None:
        require(lock["task"]["digest"] == expected_task, "Trial task digest does not match")
    require(
        not lock.get("override_error_policy")
        and not lock.get("install_only")
        and not lock["environment"].get("extra_docker_compose")
        and not lock["environment"].get("extra_allowed_hosts")
        and not lock["agent"].get("extra_allowed_hosts")
        and not lock["agent"].get("mcp_servers")
        and not lock["verifier"].get("extra_allowed_hosts"),
        "Unrecognized trial override",
    )
    if agent:
        label = "claude-code" if agent == "claude" else agent
        version = row["agent_cli"][agent]
        require(
            info["agent_info"]["name"] == label
            and info["agent_info"]["version"] == version
            and lock["agent"]["name"] == label
            and lock["agent"]["kwargs"]["version"] == version
            and lock["agent"]["kwargs"].get("skip_install") is True
            and lock["agent"]["kwargs"].get("disable_web_search") is True,
            "Unexpected client or version",
        )
    source = info["config"].get("source_trial")
    if source is None:
        require(not lock.get("source_trial"), "Conflicting regrade source")
        lines = read_regular(root, "trial.log").decode("utf-8", errors="replace").splitlines()
        require(
            lines.count("Collect hook in service 'main' completed") == 1,
            "No successful artifact collection",
        )
    else:
        require(
            source["type"] == "local"
            and source["action"] == "regrade"
            and lock["source_trial"]["action"] == "regrade"
            and source["trial_id"] == lock["source_trial"]["trial_id"],
            "Unexpected trial source",
        )
    require(
        data("artifacts/manifest.json")
        == [
            {
                "source": "/logs/artifacts",
                "destination": "artifacts/logs/artifacts",
                "type": "directory",
                "status": "ok",
                "service": None,
                "exclude": [],
            }
        ],
        "Unexpected artifact manifest",
    )
    patch = read_regular(root, "artifacts/logs/artifacts/model.patch")
    require(
        {x.name for x in (root / "artifacts/logs/artifacts").iterdir()} == {"model.patch"},
        "Unexpected files in the submission",
    )
    require(report["patch_sha256"] == hashlib.sha256(patch).hexdigest(), "Patch digest mismatch")
    if expected_patch is not None:
        require(expected_patch == report["patch_sha256"], "Regrade used a different patch")
    return report
