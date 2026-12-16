#!/usr/bin/env python3
"""Check one external per-task CSV against a pinned release, without executing submissions."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

from assemble_local import extended
from release_bundle import Release
from release_results import require

COLUMNS = {
    "task_id",
    "status",
    "pass_at_1",
    "public_reproduction_pass",
    "public_passed",
    "public_total",
    "private_passed",
    "private_total",
    "patch_sha256",
    "patch_bytes",
}
MAX_PATCH = 128 * 1024**2


def read_rows(file):
    records = {}
    with file.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or []
        require(
            COLUMNS <= set(fields) and len(fields) == len(set(fields)),
            "Missing or duplicate CSV columns",
        )
        for item in reader:
            require(None not in item and None not in item.values(), "Missing or extra CSV cells")
            task = item["task_id"]
            require(
                re.fullmatch(r"[0-9]{3}", task) and task not in records,
                "Invalid or duplicate task ID",
            )
            records[task] = item
    return records


def patch_matches(root: Path, task: str, amount: int, digest: str):
    folder = root / ("task_" + task)
    candidate = folder / "model.patch"
    if folder.is_symlink() or candidate.is_symlink() or not candidate.is_file():
        return False
    if candidate.stat().st_size != amount:
        return False
    with candidate.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == digest


def valid_profile(row):
    """Inspect the same public client fields carried by an original export."""
    model = row.get("model", "")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/+-]*", model) or ".." in model:
        return False
    if "effort" not in row or not re.fullmatch(r"[a-zA-Z0-9_-]*", row["effort"]):
        return False
    try:
        settings = json.loads(row.get("client_settings", ""))
    except (ValueError, TypeError, RecursionError):
        return False
    if not isinstance(settings, dict):
        return False

    def positive(n):
        return type(n) is int and n > 0

    if row.get("agent") == "claude":
        window = settings.get("auto_compact_window", 100000)
        limit = settings.get("max_output_tokens")
        return (
            model.startswith("anthropic/")
            and len(model) > len("anthropic/")
            and set(settings) <= {"bare", "max_output_tokens", "auto_compact_window"}
            and settings.get("bare") is True
            and "max_output_tokens" in settings
            and (limit is None or positive(limit))
            and positive(window)
            and window >= 100000
        )
    if row.get("agent") == "codex":
        ctx = "model_context_window"
        compact = "model_auto_compact_token_limit"
        return (
            model.startswith("openai/")
            and len(model) > len("openai/")
            and set(settings) <= {"unified_exec", ctx, compact}
            and settings.get("unified_exec") is True
            and all(positive(settings[k]) for k in [ctx, compact] if k in settings)
            and (
                ctx not in settings or compact not in settings or settings[compact] < settings[ctx]
            )
        )
    return False


def inspect(row, ref, patch_root):
    task = ref["release_id"]
    require(task == row["task_id"], "Wrong task in record")

    def number(field, maximum):
        text = row[field]
        require(re.fullmatch(r"0|[1-9][0-9]*", text), f"{task} invalid {field}")
        value = int(text)
        require(value <= maximum, f"{task} out-of-range {field}")
        return value

    result = {"status": row["status"], "reported": number("pass_at_1", 1), "issues": []}
    problems = result["issues"]
    amount = number("patch_bytes", MAX_PATCH)
    expected = row["patch_sha256"]
    require(re.fullmatch("[0-9a-f]{64}", expected), f"{task} invalid patch digest")
    if amount == 0 and expected != hashlib.sha256(b"").hexdigest():
        problems.append("empty_patch_digest_mismatch")
    if patch_root is not None and not patch_matches(patch_root, task, amount, expected):
        problems.append("missing_or_mismatched_patch")
    if row["status"] == "agent_time_limit":
        problems.append("review_agent_time_limit")
    elif row["status"] == "agent_event":
        problems.append("review_agent_event")
    elif row["status"] != "completed":
        problems.append("incomplete_run")
    phase = row.get("interruption", "")
    unrun = phase in ("submission", "build")
    if phase not in ("", "submission", "build", "private"):
        problems.append("unknown_interruption")
    if "public_return_code" in row and row["public_return_code"] not in (("",) if unrun else ("0", "1", "2")):
        problems.append("inconsistent_public_diagnostic")
    if (
        row.get("score_status", "scored") != "scored"
        or any(
            row.get(key, "").strip().lower() not in ("", "false", "0")
            for key in ("review_required", "public_review", "invalid")
        )
        or bool(row.get("review_reasons", "").strip())
    ):
        problems.append("unscored_evaluation")
    if row.get("verifier_network", "none") != "none":
        problems.append("review_verifier_network")
    if "version" in ref:
        keys = (
            "version",
            "score_mode",
            "test_inventory_sha256",
            "public_payload_sha256",
            "private_suite_sha256",
            "environment_image_digest",
            "verifier_image_digest",
            "agent_timeout_sec",
            "verifier_timeout_sec",
            "agent_network",
            "verifier_network",
        )
        if any(k not in row or not row[k] for k in keys):
            problems.append("missing_release_fields")
        elif any(row[k] != str(ref[k]) for k in keys):
            problems.append("different_release")
        if row.get("agent") not in ref["agent_cli"] or row.get("agent_cli") != ref["agent_cli"].get(
            row.get("agent")
        ):
            problems.append("review_client_version")
        if not valid_profile(row):
            problems.append("review_client_settings")
        if (
            not {"public_return_code", "score_status"} <= row.keys()
            and "missing_release_fields" not in problems
        ):
            problems.append("missing_release_fields")
        if row["status"] == "completed" and row.get("agent_event"):
            problems.append("review_agent_event")
    if any(
        row[key] == ""
        for key in ("private_total", "private_passed", "public_total", "public_passed")
    ):
        problems.append("missing_test_counts")
        return result
    private = number("private_total", 10**6)
    if private == 0 or private != ref["expected_count"]:
        problems.append("different_private_inventory")
    passed = number("private_passed", private)
    missing = number("private_unconfirmed", private) if "private_unconfirmed" in row else 0
    if passed + missing > private or (not phase and missing) or (unrun and missing != private):
        problems.append("inconsistent_private_counts")
    if private == 0 or result["reported"] != int(not phase and passed == private):
        problems.append("inconsistent_private_reward")
    public = number("public_total", 10**6)
    public_passed = number("public_passed", public)
    if (
        public != int(not unrun)
        or public_passed != number("public_reproduction_pass", 1)
        or (
            row.get("public_return_code") in {"0", "1", "2"}
            and (row["public_return_code"] == "0") != bool(public_passed)
        )
    ):
        problems.append("inconsistent_public_diagnostic")
    return result


def audit(records, rows, patch_root=None):
    require(
        set(records) == set(rows) and rows,
        f"Task set mismatch. Missing {sorted(set(rows) - set(records))}, unexpected {sorted(set(records) - set(rows))}",
    )
    if patch_root is not None:
        require(patch_root.is_dir() and not patch_root.is_symlink(), "Invalid patch directory")
    checked = {t: inspect(records[t], r, patch_root) for t, r in rows.items()}
    flags = {}
    for t, r in checked.items():
        for f in r["issues"]:
            flags.setdefault(f, []).append(t)
    if records and "agent" in next(iter(records.values())):
        profiles = {
            (
                r.get("agent"),
                r.get("agent_cli"),
                r.get("effort"),
                r.get("model"),
                (
                    json.dumps(json.loads(r["client_settings"]), sort_keys=True)
                    if valid_profile(r)
                    else r.get("client_settings")
                ),
            )
            for r in records.values()
        }
        if len(profiles) > 1:
            flags["mixed_client_profiles"] = sorted(records)
    return {
        "reported_passes": None if flags else sum(r["reported"] for r in checked.values()),
        "tasks": len(checked),
        "issues": flags,
        "patch_files_checked": len(checked) if patch_root else 0,
        "scope": "CSV and optional patch hashes only. Independent scoring and provenance review are still required.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--csv", type=Path, required=True)
    parser.add_argument("--tasks", help="Explicit subset for a partial run, e.g. 070,071")
    parser.add_argument("--patches", type=Path, help="Root with task_NNN/model.patch for every row")
    parser.add_argument("--extension", type=Path, help="Also include local-input tasks")
    args = parser.parse_args()
    try:
        release = Release(args.bundle)
        if args.extension:
            release = extended(release, args)
        rows = release.rows
        if args.tasks is not None:
            from release_bundle import selection

            ids = selection(args.tasks, rows, restricted=True, internal=True)
            rows = {t: rows[t] for t in ids}
        report = audit(read_rows(args.csv), rows, args.patches)
        report["bundle_tasks"] = len(release.rows)
        report["layout"] = "local-selection" if release.base else release.meta["layout"]
        report["version"] = release.meta["version"]
    except (ValueError, OSError, KeyError, csv.Error) as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True, indent=2))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    sys.exit(main())
