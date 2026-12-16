#!/usr/bin/env python3
"""Run the sealed SWE-bench Science release with Claude Code or Codex and native Harbor."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import sysconfig
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from agent_clients import VERSIONS, validate_client
from assemble_local import extended, prepare_layers, select_for_run
from importoci import docker_ids
from prepare_policy import add_inputs, add_options, policy, task_ids
from release_bundle import Release, selection
from release_provider import environment, profile
from release_results import (
    agent_event,
    read_regular,
    require,
    task_digest,
    validate_trial,
)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="cmd", required=True)
    for mode, helptext in [
        ("list", "List IDs, required options and license notes offline"),
        ("check", "Verify the full release or a selected set of image pairs offline"),
        ("preload", "Load digest-checked local OCI pairs into the active Docker daemon"),
        (
            "prepare",
            "Prepare Harbor tasks and fetch any missing, explicitly enabled upstream inputs",
        ),
        ("run", "Run the installed client with Harbor's inference-only network policy"),
        ("regrade", "Use a fresh offline Harbor verifier on a previously collected trial"),
        ("audit", "Validate a completed local trial without running any container"),
    ]:
        sub = commands.add_parser(mode, help=helptext, allow_abbrev=False)
        sub.add_argument("--bundle", required=True, type=Path)
        add_inputs(sub, prepare=mode == "prepare")
        if mode == "list":
            continue
        if mode in ("regrade", "audit"):
            sub.add_argument("--source-trial", required=True, type=Path)
        else:
            sub.add_argument("--tasks", help="IDs and ranges, e.g. 001,021-025")
        if mode not in ("check", "audit"):
            add_options(sub)
        if mode == "preload":
            sub.add_argument(
                "--expand",
                action="store_true",
                help="Use uncompressed layer tars if needed by Docker",
            )
        if mode in ("prepare", "run", "regrade"):
            sub.add_argument(
                "--out", type=Path, required=True, help="New local directory for this run"
            )
        if mode in ("prepare", "run"):
            sub.add_argument("--agent", choices=VERSIONS, required=mode == "run")
            sub.add_argument("--client-dir", type=Path, default=Path(".science-clients"))
        if mode == "run":
            sub.add_argument("--env-file", "--dotenv-file", type=Path)
            sub.add_argument("--model")
            sub.add_argument("--effort", "--reasoning-effort")
            sub.add_argument("--workers", type=int, default=1)
    return parser


def harbor():
    if importlib.metadata.version("harbor") != "0.28.0":
        raise ValueError("Use the pinned harbor==0.28.0 environment")
    exe = Path(sysconfig.get_path("scripts")) / "harbor"
    if not exe.is_file():
        raise ValueError("Install Harbor in this Python environment")
    return [sys.executable, str(exe), "trial"]


def source_trial(bundle, path):
    path = path.resolve(strict=True)
    trial = json.loads(read_regular(path, "result.json"))
    t = trial["task_name"].removeprefix("openmoss/swe-bench-science-")
    require(t in bundle.rows, "Trial is not in this bundle")
    client = trial["agent_info"]["name"]
    if client == "claude-code":
        client = "claude"
    require(client in VERSIONS, "Expected a Claude Code or Codex trial")
    # A portable trial may have been detached from the original batch.
    # Never follow a task path supplied by the trial itself.
    tasks = path.parent.parent / "tasks"
    expected = None
    if path.parent.name == "trials" and (tasks.exists() or tasks.is_symlink()):
        require(not tasks.is_symlink(), "Unexpected task directory")
        expected = task_digest(tasks / ("task_" + t), bundle.rows[t])
    report = validate_trial(path, bundle.rows[t], client, expected_task=expected)
    return t, report


def verify_harbor_exit(target, source, returncode):
    """Harbor 0.28 regrade exits 1 for an inherited, gradable agent error."""
    require(returncode == 0 or (source and returncode == 1), "Harbor process failed")
    current = json.loads(read_regular(target, "result.json"))
    event = agent_event(current)
    if source:
        prior = json.loads(read_regular(source, "result.json"))
        require(
            current["config"]["source_trial"]["trial_id"] == prior["id"]
            and current["id"] != prior["id"],
            "Wrong regrade source",
        )
        require(
            event == agent_event(prior) and current["exception_info"] == prior["exception_info"],
            "Regrade event differs from original",
        )
        require(returncode == 0 or event is not None, "Harbor regrade exited abnormally")
    return event


def usage(target):
    """Keep the CLI-reported token counters. Missing values stay unknown."""
    result = json.loads(read_regular(target, "result.json"))
    metric = result.get("agent_result") or {}
    timing = result.get("agent_execution") or {}
    trajectory = target / "agent/trajectory.json"
    fingerprint = None
    if trajectory.is_file():
        require(
            not trajectory.is_symlink() and not trajectory.parent.is_symlink(),
            "Unexpected trajectory path",
        )
        with trajectory.open("rb") as f:
            fingerprint = hashlib.file_digest(f, "sha256").hexdigest()
    return {
        "trajectory_sha256": fingerprint,
        "agent_started_at": timing.get("started_at"),
        "agent_finished_at": timing.get("finished_at"),
        **{k: metric.get(k) for k in ("n_input_tokens", "n_cache_tokens", "n_output_tokens")},
    }


def one_trial(*, command, task, row, out, settings, images, source=None, previous=None):
    t = row["release_id"]
    role = "regrade" if source else settings.agent
    tag = "swe-bench-science-" + t + "__" + role + "-" + uuid.uuid4().hex[:10]
    trials = out / "trials"
    target = trials / tag
    log = out / (tag + ".log")
    pinned = {k: v for k, v in images.items() if k.endswith(":" + t)}
    require(len(pinned) == 2 and docker_ids(list(pinned)) == pinned, "Local images have changed")
    fingerprint = task_digest(task, row)
    cmd = list(command)
    if source:
        cmd.extend(["regrade", str(source)])
    else:
        cmd.extend(["start", *settings.arguments()])
    cmd.extend(["-p", str(task), "-e", "docker", "--trials-dir", str(trials), "--trial-name", tag])
    with tempfile.TemporaryDirectory(dir=out) as home, log.open("xb") as output:
        result = subprocess.run(
            cmd,
            cwd=out,
            stdout=output,
            stderr=subprocess.STDOUT,
            env=environment(Path(home), settings),
        )
    require(target.is_dir(), f"Harbor failed for {t}. Check {log}")
    event = verify_harbor_exit(target, source, result.returncode)
    require(fingerprint == task_digest(task, row), "Prepared task changed while running")
    report = validate_trial(
        target,
        row,
        settings.agent if settings else None,
        expected_task=fingerprint,
        expected_patch=previous["patch_sha256"] if previous else None,
    )
    if settings:
        lock = json.loads(read_regular(target, "lock.json"))
        agent = lock["agent"]
        require(
            agent["model_name"] == settings.model and agent["base_url"] == settings.base_url,
            "Harbor selected a different model or address",
        )
        if settings.agent == "claude":
            trial_agent = json.loads(read_regular(target, "result.json"))["config"]["agent"]
            require(
                trial_agent["env"] == agent["env"] == settings.claude_env,
                "Harbor did not preserve Claude Code settings",
            )
        if settings.codex_config:
            require(
                agent["kwargs"].get("config") == settings.codex_config,
                "Harbor did not preserve Codex limits",
            )
        if settings.effort:
            require(
                agent["kwargs"].get("reasoning_effort") == settings.effort,
                "Harbor did not preserve effort",
            )
    if previous:
        require(report == previous, "Independent regrade differs from the recorded result")
    return {
        "task_id": t,
        "trial": str(target),
        "reward": report["reward"],
        "agent_event": event,
        "task_digest": fingerprint,
        "client_settings": settings.client_settings if settings else None,
        **(usage(target) if settings else {}),
        "agent": role,
        "environment_image_digest": row["environment_image_digest"],
        "verifier_image_digest": row["verifier_image_digest"],
        "public_payload_sha256": row["public_payload_sha256"],
        "private_suite_sha256": row["private_suite_sha256"],
        "agent_cli": row["agent_cli"].get(role),
        "model": settings.model if settings else None,
        "effort": settings.effort if settings else None,
        "private_passed": report["private"]["passed"],
        "private_collected": report["private"]["collected"],
        "public_passed": report["public"]["passed"],
        "public_return_code": report["public"]["return_code"],
        "score_status": report["score_status"],
        "interruption": report.get("interruption"),
        "private_unconfirmed": report["private"].get("unconfirmed", 0),
        "patch_sha256": report["patch_sha256"],
        "version": row["version"],
    }


def safe_destination(folder, bundle):
    out = folder.resolve()
    require(
        all(not out.is_relative_to(p) for p in bundle.inputs),
        "Write jobs outside the immutable release directory",
    )
    require(not folder.is_symlink() and not out.exists(), "Choose a new output directory")
    return out


def run(args):
    bundle = Release(args.bundle)
    if args.cmd == "list":
        if args.extension or (
            bundle.meta["layout"].startswith("review-")
            and (bundle.root.parent / "local-inputs").is_dir()
        ):
            bundle = extended(bundle, args)
        rules = policy()["tasks"]
        for t, r in bundle.rows.items():
            print(
                t,
                (
                    "--authorized"
                    if rules.get(t, {}).get("requires_authorization")
                    else ("--allow-restricted-licenses" if r["restricted_license"] else "-")
                ),
                r["license_gate"],
                r["source_license"],
                r.get("material_license") or "-",
                r.get("redistribution_status") or "internal",
                r["release_hold"] or "-",
                r["title"],
                sep="\t",
            )
        return
    if args.cmd == "check":
        if args.tasks is not None and any(t not in bundle.rows for t in task_ids(args.tasks)):
            bundle = extended(bundle, args)
        ids = (
            selection(args.tasks, bundle.rows, restricted=True, internal=True)
            if args.tasks is not None
            else None
        )
        if ids:
            prepare_layers(bundle, ids, args)
        tags = bundle.check(ids)
        print(
            json.dumps(
                {
                    "layout": "local-selection" if bundle.base else bundle.meta["layout"],
                    "full": ids is None,
                    "verified_images": len(tags),
                    "index_sha256": bundle.meta["index_sha256"],
                }
            )
        )
        return
    source = previous = None
    if args.cmd in ("regrade", "audit"):
        source = args.source_trial.resolve(strict=True)
        name = json.loads(read_regular(source, "result.json"))["task_name"].removeprefix(
            "openmoss/swe-bench-science-"
        )
        if name not in bundle.rows:
            if args.cmd == "regrade":
                args.tasks = name
                bundle, _ = select_for_run(bundle, args)
            else:
                bundle = extended(bundle, args)
        task, previous = source_trial(bundle, source)
        if args.cmd == "audit":
            print(
                json.dumps(
                    {
                        "task_id": task,
                        "reward": previous["reward"],
                        "patch_sha256": previous["patch_sha256"],
                        "agent_event": agent_event(json.loads(read_regular(source, "result.json"))),
                    }
                )
            )
            return
        args.tasks = task
    bundle, tasks = select_for_run(bundle, args)
    if args.cmd == "preload":
        prepare_layers(bundle, tasks, args)
        print(json.dumps(bundle.preload(tasks, expand=args.expand), sort_keys=True))
        return
    command = harbor()
    out = safe_destination(args.out, bundle)
    settings = None
    client = None
    if getattr(args, "agent", None):
        client = (args.agent, validate_client(args.agent, args.client_dir / args.agent))
    if args.cmd == "run":
        require(args.workers > 0, "Workers must be positive")
        settings = profile(args.agent, model=args.model, effort=args.effort, env_file=args.env_file)
    if bundle.base:
        cache = bundle.stores[-1].parent
        require(not cache.is_relative_to(out), "Choose output separate from --cache-dir")
    if args.cmd == "prepare" and args.sources is not None:
        require(not out.is_relative_to(args.sources.resolve()), "Choose output outside --sources")
    prepare_layers(bundle, tasks, args)
    if args.cmd == "prepare":
        bundle.check(tasks)
        print(json.dumps(bundle.materialize(tasks, out, client=client), default=str))
        return
    images = bundle.preload(tasks)
    out.mkdir(mode=0o700, parents=True)
    paths = bundle.materialize(tasks, out / "tasks", client=client)
    (out / "trials").mkdir()
    results = []
    with ThreadPoolExecutor(max_workers=getattr(args, "workers", 1)) as pool:
        futures = {
            pool.submit(
                one_trial,
                command=command,
                task=paths[t],
                row=bundle.rows[t],
                out=out,
                settings=settings,
                images=images,
                source=source,
                previous=previous,
            ): t
            for t in tasks
        }
        for future in as_completed(futures):
            try:
                item = future.result()
            except Exception as exc:
                item = {
                    "task_id": futures[future],
                    "score_status": "invalid",
                    "invalid": type(exc).__name__,
                    "message": str(exc),
                }
            results.append(item)
            print(json.dumps(item), flush=True)
    with (out / "summary.json").open("x") as f:
        json.dump(sorted(results, key=lambda r: r["task_id"]), f, sort_keys=True, indent=2)
        f.write("\n")
    if any("invalid" in x for x in results):
        raise SystemExit(1)


def main():
    os.umask(0o077)
    args = cli().parse_args()
    try:
        run(args)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        subprocess.SubprocessError,
        ImportError,
    ) as exc:
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
