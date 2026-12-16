#!/usr/bin/env python3
"""Export one local Claude Code or Codex run for private, patch-based review."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import tempfile
from pathlib import Path

from assemble_local import extended
from check_submission import audit, read_rows
from release_bundle import Release
from release_results import agent_event, read_regular, require
from science_release import source_trial, usage


def read(folder, name):
    return json.loads(read_regular(folder, name))


def collect(bundle, job):
    """Resolve local trials by directory name. Never follow a saved absolute trial path."""
    records = read(job, "summary.json")
    require(isinstance(records, list) and records, "Empty batch")
    require((job / "trials").is_dir() and not (job / "trials").is_symlink(), "Missing trials")
    result = {}
    for rec in records:
        require(isinstance(rec, dict) and rec.get("score_status") == "scored"
                and not any(k in rec for k in ("invalid", "review_required", "review_reasons")),
                "Batch contains an invalid or pending trial")
        t = rec["task_id"]
        require(t in bundle.rows and t not in result, "Unexpected or duplicate task")
        agent = rec["agent"]
        ref = bundle.rows[t]
        require(agent in ref["agent_cli"], "Select an original client run")
        name = Path(rec["trial"]).name
        require(
            re.fullmatch(r"swe-bench-science-" + t + "__" + agent + r"-[a-f0-9]{10}", name),
            "Wrong trial name",
        )
        folder = job / "trials" / name
        require(folder.is_dir() and not folder.is_symlink(), "Missing local trial")
        require((job / "tasks" / ("task_" + t)).is_dir(), "Keep prepared tasks with the batch")
        tid, report = source_trial(bundle, folder)
        info, lock = read(folder, "result.json"), read(folder, "lock.json")
        require(
            tid == t and info["trial_name"] == name and not info["config"].get("source_trial"),
            "Wrong source trial",
        )
        client = lock["agent"]
        event = agent_event(info)
        require(
            client["name"] == ("claude-code" if agent == "claude" else "codex"), "Client mismatch"
        )
        expected = dict(
            agent_cli=ref["agent_cli"][agent],
            version=ref["version"],
            model=client["model_name"],
            effort=client["kwargs"].get("reasoning_effort"),
            task_digest=lock["task"]["digest"],
            agent_event=event,
            private_passed=report["private"]["passed"],
            private_collected=report["private"]["collected"],
            interruption=report.get("interruption"),
            private_unconfirmed=report["private"].get("unconfirmed", 0),
            patch_sha256=report["patch_sha256"],
            reward=report["reward"],
            public_passed=report["public"]["passed"],
            public_return_code=report["public"]["return_code"],
            score_status="scored",
            **{
                k: ref[k]
                for k in (
                    "environment_image_digest",
                    "verifier_image_digest",
                    "public_payload_sha256",
                    "private_suite_sha256",
                )
            },
            **usage(folder),
        )
        require(all(rec[k] == v for k, v in expected.items()), "Summary disagrees with trial " + t)
        settings = rec["client_settings"]
        require(
            info["config"].get("timeout_multiplier") == 1
            and not any(
                info["config"].get(k)
                for k in (
                    "agent_timeout_multiplier",
                    "verifier_timeout_multiplier",
                    "user_agent",
                    "extra_instructions",
                    "extra_instruction_paths",
                )
            )
            and not any(
                client.get(k) for k in ("override_timeout_sec", "resume_trajectory", "skills")
            )
            and not lock["verifier"].get("override_timeout_sec"),
            "Unexpected submission overrides",
        )
        if agent == "claude":
            env = client.get("env", {})
            require(
                set(settings) <= {"bare", "auto_compact_window", "max_output_tokens"}
                and settings.get("bare") is True
                and env == info["config"]["agent"]["env"]
                and env.get("CLAUDE_CODE_SIMPLE") == "1"
                and "max_output_tokens" in settings
                and str(settings["max_output_tokens"])
                == str(env.get("CLAUDE_CODE_MAX_OUTPUT_TOKENS"))
                and str(settings.get("auto_compact_window"))
                == str(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW")),
                "Claude Code settings differ",
            )
        else:
            require(
                set(settings)
                <= {"unified_exec", "model_context_window", "model_auto_compact_token_limit"}
                and settings == {"unified_exec": True, **client["kwargs"].get("config", {})},
                "Codex settings differ",
            )
        status = (
            "completed"
            if event is None
            else "agent_time_limit" if event == "AgentTimeoutError" else "agent_event"
        )
        row = dict(
            task_id=t,
            trial_id=name,
            status=status,
            agent_event=event,
            pass_at_1=report["reward"],
            public_reproduction_pass=report["public"]["passed"],
            public_passed=report["public"]["passed"],
            public_total=report["public"]["collected"],
            score_status="scored",
            interruption=(report.get("interruption") or {}).get("phase", ""),
            private_unconfirmed=report["private"].get("unconfirmed", 0),
            public_return_code=report["public"]["return_code"],
            private_passed=report["private"]["passed"],
            private_total=ref["expected_count"],
            patch_bytes=(folder / "artifacts/logs/artifacts/model.patch").stat().st_size,
            patch_sha256=report["patch_sha256"],
            version=ref["version"],
            score_mode=ref["score_mode"],
            test_inventory_sha256=ref["test_inventory_sha256"],
            agent=agent,
            agent_cli=rec["agent_cli"],
            model=rec["model"],
            effort=rec["effort"],
            client_settings=json.dumps(settings, sort_keys=True, separators=(",", ":")),
            agent_network=ref["agent_network"],
            verifier_network=ref["verifier_network"],
            agent_timeout_sec=ref["agent_timeout_sec"],
            verifier_timeout_sec=ref["verifier_timeout_sec"],
            **{
                k: rec[k]
                for k in (
                    "task_digest",
                    "environment_image_digest",
                    "verifier_image_digest",
                    "public_payload_sha256",
                    "private_suite_sha256",
                    "trajectory_sha256",
                    "agent_started_at",
                    "agent_finished_at",
                    "n_input_tokens",
                    "n_cache_tokens",
                    "n_output_tokens",
                )
            },
        )
        result[t] = (row, folder)
    require(
        {p.name for p in (job / "trials").iterdir()} == {f.name for _, f in result.values()},
        "Summary must include every trial",
    )
    require(
        {p.name for p in (job / "tasks").iterdir()} == {"task_" + t for t in result},
        "Summary must include every prepared task",
    )
    return result


def export(bundle, job, out):
    job = job.resolve(strict=True)
    require(
        not out.exists()
        and not out.is_symlink()
        and not any(out.resolve().is_relative_to(p) for p in [*bundle.inputs, job]),
        "Choose a new output directory outside the bundle and job",
    )
    entries = collect(bundle, job)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as d:
        stage = Path(d) / "submission"
        patches = stage / "patches"
        patches.mkdir(parents=True)
        path = stage / "per-task.csv"
        with path.open("x", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(
                f, fieldnames=list(next(iter(entries.values()))[0]), lineterminator="\n"
            )
            writer.writeheader()
            for t, (row, folder) in sorted(entries.items()):
                writer.writerow(row)
                target = patches / ("task_" + t)
                target.mkdir()
                (target / "model.patch").write_bytes(
                    read_regular(folder, "artifacts/logs/artifacts/model.patch")
                )
        report = audit(read_rows(path), {t: bundle.rows[t] for t in entries}, patches)
        report.update(
            version=bundle.meta["version"],
            layout="local-selection" if bundle.base else bundle.meta["layout"],
            tasks_selected=sorted(entries),
        )
        require(
            not (
                set(report["issues"])
                - {"review_agent_time_limit", "review_agent_event", "review_public_runner"}
            ),
            "Export disagrees with release",
        )
        (stage / "review.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
        stage.rename(out)
    return report


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "job", "out"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--extension", type=Path, help="Include local-input task metadata")
    args = p.parse_args()
    try:
        bundle = Release(args.bundle)
        if args.extension:
            bundle = extended(bundle, args)
        print(json.dumps(export(bundle, args.job, args.out), sort_keys=True))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, csv.Error) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
