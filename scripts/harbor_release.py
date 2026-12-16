"""Materialize a Harbor task from an immutable, reviewed release record."""

from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import shlex

import toml
from harbor.models.task.config import TaskConfig
from harbor.models.task.task import Task


def command(template, row):
    roots = list(row["editable_roots"])
    if roots not in (["source/"], ["source/", "workflow/"]):
        raise ValueError("Invalid writable paths")
    if not re.fullmatch("[0-9]{3}", row["release_id"]) or not re.fullmatch(
        "[0-9a-f]{40}", row["tree"]
    ):
        raise ValueError("Invalid Git tree or task ID")
    paths = list(roots)
    # Capture the same files, even if a solver changed local history. Skip
    # generated C/C++ and build products using the immutable image contract.
    if row["source_build"]:
        paths.extend(
            [":(exclude)source/build/", ":(exclude)source/dist/", ":(exclude)source/.eggs/"]
        )
    for pattern in ("*.so", "*.so.[0-9]*", "*.o", "*.a", "*.dll", "*.pyd", "*.dylib"):
        paths.append(":(exclude)" + pattern)
    for directory in row["build_directories"]:
        if row["release_id"] != "058" or directory != "source/.science_bench_build/":
            raise ValueError("Invalid build directory")
        paths.append(":(exclude)" + directory)
    for name in row["generated"]:
        if not re.fullmatch(r"source/[A-Za-z0-9_./-]+", name) or ".." in Path(name).parts:
            raise ValueError("Invalid generated path")
        paths.append(":(exclude,literal)" + name)
    return (
        template.replace("__TASK_ID__", row["release_id"])
        .replace("__BASE_TREE__", row["tree"])
        .replace("__ROOTS__", shlex.join(roots))
        .replace("__EDITABLE_PATHS__", shlex.join(paths))
        .replace("__EXCLUDES__", shlex.join(paths[len(roots) :]))
    )


def make_task(
    row,
    instruction,
    root,
    capture,
    *,
    docker_none=False,
    local=False,
    prefix="swe-science-v0.2.0",
    client=None,
):
    """Build a new bundle. Local Compose mode is explicitly selected and never a fallback."""
    t = row["release_id"]
    if client is not None:
        name, executable = client
        if name not in {"claude", "codex"} or not local:
            raise ValueError("Installed clients require local Docker and a native CLI executable")
        executable = Path(executable).resolve(strict=True)
        if not executable.is_file() or "$" in str(executable):
            raise ValueError("Expected a regular file on the Docker host")
    if docker_none and not local:
        raise ValueError("Static Docker mode is for preloaded local images")
    if client and docker_none:
        raise ValueError("Installed agents require native Harbor networking for a model endpoint")
    if not re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", prefix):
        raise ValueError("Invalid image prefix")
    collect = command(capture, row)
    if hashlib.sha256(instruction).hexdigest() != row["instruction_sha256"]:
        raise ValueError("Instruction does not match this task")
    if hashlib.sha256(collect.encode()).hexdigest() != row["collector_sha256"] or any(
        placeholder in collect
        for placeholder in (
            "__ROOTS__",
            "__BASE_TREE__",
            "__TASK_ID__",
            "__EDITABLE_PATHS__",
            "__EXCLUDES__",
        )
    ):
        raise ValueError("Unexpected or incomplete collection hook")
    output = root / ("task_" + t)
    output.mkdir(parents=True, exist_ok=False)
    rule = {} if docker_none else {"network_mode": "no-network"}

    def environment(role):
        image = f"{prefix}-{role}:{t}" if local else row[role + "_image"]
        if not local and (
            not re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", image)
            or image.split("@")[-1] != row[role + "_image_digest"]
        ):
            raise ValueError("Use digest-pinned images for published tasks")
        resources = row["resources"]
        if set(resources) != {"memory_mb", "cpus", "storage_mb"} or not all(
            type(n) is int and n > 0 for n in resources.values()
        ):
            raise ValueError("Invalid declared resources")
        return {
            "docker_image": image,
            "os": "linux",
            **resources,
            "workdir": "/app/task_" + t if role == "environment" else "/tests",
            **rule,
        }

    # Harbor probes recording tools as root before opening the solver session.
    # Neither user needs a writable HOME or a real asciinema account for local capture.
    recording = {"ASCIINEMA_INSTALL_ID": "offline", "ASCIINEMA_CONFIG_HOME": "/etc/asciinema"}
    meta = {
        "task_id": t,
        "language": row["language"],
        "base_commit_hash": row["base_commit"],
        "network_profile": "docker-compose-none-local-only"
        if docker_none
        else ("harbor-inference-only" if client else "no-network"),
        "baseline_tree": row["tree"],
        "public_payload_sha256": row["public_payload_sha256"],
        "science_knowledge_ablation": row["science_knowledge_ablation"],
    }
    config = {
        "schema_version": "1.4",
        "artifacts": ["/logs/artifacts"],
        "task": {
            "name": "openmoss/swe-bench-science-" + t,
            "version": row["version"],
            "description": row["title"],
            "authors": [],
            "keywords": ["scientific-computing", "software-engineering"],
        },
        "metadata": meta,
        "agent": {"user": "solver", "timeout_sec": float(row["agent_timeout_sec"]), **rule},
        "environment": {**environment("environment"), "env": recording},
        "verifier": {
            "environment_mode": "separate",
            "user": "root",
            "timeout_sec": float(row["verifier_timeout_sec"]),
            **rule,
            "collect": [{"command": collect, "timeout_sec": 180.0, "user": "solver"}],
            "environment": environment("verifier"),
        },
    }
    encoded = toml.dumps(config)
    check = TaskConfig.model_validate_toml(encoded)
    if check.verifier.collect[0].command != collect:
        raise ValueError("Unstable collect command serialization")
    (output / "task.toml").write_text(encoded, encoding="utf-8")
    (output / "instruction.md").write_bytes(instruction)
    (output / "metadata.json").write_text(
        json.dumps(row, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    # Physical disconnection of the grader also satisfies its in-image
    # interface check. In the live profile only the agent is attached to
    # Harbor's native egress controller. Only that service gets a client.
    for name in ("environment", "tests"):
        f = output / name / "docker-compose.yaml"
        f.parent.mkdir()
        spec = {"pids_limit": 384, "cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"]}
        if local:
            spec["pull_policy"] = "never"
        if docker_none or name == "tests":
            spec["network_mode"] = "none"
        if name == "tests":
            spec["cap_add"] = ["CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"]
        else:
            spec["environment"] = recording
            if client:
                # Harbor stages the private CLI home and reads instructions
                # as solver. Only root during setup can change ownership.
                spec["cap_add"] = ["CHOWN", "DAC_OVERRIDE", "FOWNER"]
                spec["volumes"] = [
                    {
                        "type": "bind",
                        "source": str(executable),
                        "target": "/usr/local/bin/" + client[0],
                        "read_only": True,
                        "bind": {"create_host_path": False},
                    }
                ]
        f.write_text(
            json.dumps({"services": {"main": spec}}, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )
    if not Task.is_valid_dir(output):
        raise ValueError("Incomplete Harbor task")
    return output
