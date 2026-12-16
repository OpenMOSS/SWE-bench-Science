#!/usr/bin/env python3
"""Re-evaluate a single, already collected patch offline, without trusting an external trial."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from assemble_local import prepare_layers, select_for_run
from prepare_policy import add_inputs, add_options
from release_bundle import Release
from release_results import checked_report, read_regular, require

LIMIT = 128 * 1024**2


def read_patch(file, sha256=None):
    require(
        file.is_file() and not file.is_symlink() and file.stat().st_size <= LIMIT,
        "Expected a regular patch file up to 128 MiB",
    )
    with file.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    require(len(data) <= LIMIT, "Patch exceeds 128 MiB")
    actual = hashlib.sha256(data).hexdigest()
    if sha256 is not None:
        require(sha256 == actual, "Submitted patch SHA-256 does not match")
    return data, actual


def replay(row, data, digest, out):
    """Use the sealed image command, without bind mounts, client state or external code on the host."""
    r = row["resources"]
    image = row["verifier_image_id"]
    require(re.fullmatch("sha256:[a-f0-9]{64}", image), "Missing immutable verifier image ID")
    require(digest == hashlib.sha256(data).hexdigest(), "Patch changed")
    out.mkdir(mode=0o700, parents=True)

    def docker(*args, timeout=120):
        return subprocess.run(
            ["docker", *map(str, args)],
            check=True,
            stdout=subprocess.PIPE,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
        ).stdout

    with tempfile.TemporaryDirectory(prefix="input-", dir=out) as temp:
        patch = Path(temp) / "model.patch"
        patch.write_bytes(data)
        args = [
            "create",
            "--pull",
            "never",
            "--network",
            "none",
            "--cpus",
            r["cpus"],
            "--memory",
            str(r["memory_mb"]) + "m",
            "--pids-limit",
            "384",
            "--security-opt",
            "no-new-privileges",
            "--cap-drop",
            "ALL",
        ]
        for cap in ("CHOWN", "DAC_OVERRIDE", "FOWNER", "SETGID", "SETUID", "KILL"):
            args.extend(["--cap-add", cap])
        container = docker(*args, image).decode().strip()
        require(re.fullmatch("[a-f0-9]{64}", container), "Expected a container ID")
        try:
            docker("cp", patch, container + ":/logs/artifacts/model.patch")
            docker("start", container)
            code = docker("wait", container, timeout=row["verifier_timeout_sec"]).strip()

            def download(name):
                dest = out / name
                docker("cp", container + ":/logs/verifier/" + name, dest)
                return json.loads(read_regular(out, name))

            if code != b"0":
                error = download("error.json")
                raise ValueError(
                    f"Verifier failed with {error.get('failure_class', 'error')}. See {out / 'error.json'}"
                )
            report = download("details.json")
            reward = download("reward.json")
            score = checked_report(report, reward, row)
            require(report["patch_sha256"] == digest, "Verifier used a different patch")
        finally:
            docker("rm", "-f", container)
    result = {
        "task_id": row["release_id"],
        "version": row["version"],
        "reward": score,
        "verifier_image_digest": row["verifier_image_digest"],
        "patch_sha256": digest,
        "private_passed": report["private"]["passed"],
        "private_collected": report["private"]["collected"],
        "public_passed": report["public"]["passed"],
        "public_return_code": report["public"]["return_code"],
        "score_status": report["score_status"],
        "interruption": report.get("interruption"),
        "private_unconfirmed": report["private"].get("unconfirmed", 0),
    }
    (out / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--patch", type=Path, required=True)
    parser.add_argument("--sha256", help="Expected digest of the exact submitted patch bytes")
    parser.add_argument("--out", type=Path, required=True)
    add_inputs(parser)
    add_options(parser)
    args = parser.parse_args()
    try:
        bundle = Release(args.bundle)
        args.cmd = "replay"
        args.tasks = args.task
        bundle, tasks = select_for_run(bundle, args)
        require(len(tasks) == 1, "Select a single task")
        require(
            not args.out.exists()
            and not args.out.is_symlink()
            and all(not args.out.resolve().is_relative_to(p) for p in bundle.inputs),
            "Choose a new output path outside the bundle",
        )
        data, digest = read_patch(args.patch, args.sha256)
        prepare_layers(bundle, tasks, args)
        bundle.preload(tasks)
        result = replay(bundle.rows[tasks[0]], data, digest, args.out.resolve())
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
