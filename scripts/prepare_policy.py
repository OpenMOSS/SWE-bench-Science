"""License-aware task selection. Reading the policy never contacts a network service."""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import sys
from pathlib import Path

from importoci import verify

POLICY = Path(__file__).resolve().parents[1] / "manifests/prepare.json"
POLICY_SHA256 = "ed7076bbe9d95bb5783f9c7dee2c6d2ccae60820edf1d6366425351e234debea"


def policy():
    raw = POLICY.read_bytes().replace(b"\r\n", b"\n")
    verify(hashlib.sha256(raw).hexdigest() == POLICY_SHA256, "Preparation policy digest mismatch")
    return json.loads(raw)


def task_ids(text):
    ids = []
    for value in text.split(","):
        parts = re.fullmatch(r"(?:task_)?([0-9]{1,3})(?:-([0-9]{1,3}))?", value.strip())
        verify(parts is not None, f"Invalid task selection {value!r}")
        start, end = map(int, [parts[1], parts[2] or parts[1]])
        verify(1 <= start <= end <= 119, "Task outside the release")
        ids.extend(f"{n:03}" for n in range(start, end + 1))
    verify(ids and len(ids) == len(set(ids)), "No tasks or duplicate task IDs")
    return ids


def add_options(parser):
    parser.add_argument(
        "--allow-restricted-licenses",
        action="store_true",
        help="Include tasks with additional license terms after reviewing them",
    )
    parser.add_argument(
        "--authorized",
        action="store_true",
        help="Confirm existing authorization for explicitly selected tasks requiring permission",
    )


def add_inputs(parser, *, prepare=False):
    parser.add_argument(
        "--extension", type=Path, help="Local-inputs extension beside the review bundle"
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        help="Private local input and layer cache, default ~/.cache/swe-bench-science/<version>",
    )
    if prepare:
        parser.add_argument("--sources", type=Path, help="Use only local originals, never download")


def inform(ids, *, authorized, restricted, command=None):
    """Explain all pending choices at once. No partial fetch or task selection on failure."""
    rules = policy()["tasks"]
    options = []
    messages = []
    for t in ids:
        if t not in rules:
            continue
        rule = rules[t]
        special = rule["requires_authorization"]
        allowed = authorized if special else restricted
        if allowed:
            continue
        flag = "--authorized" if special else "--allow-restricted-licenses"
        if flag not in options:
            options.append(flag)
        messages.append(f"INFO  Task {t} requires {flag}\n  {rule['reason']}")
        if rule["review"]:
            messages.append("  " + rule["review"])
        messages.extend("  " + url for url in rule["source_urls"] + rule["terms"])
    if options:
        messages.append("INFO  No files downloaded or built. Check the applicable terms first.")
        if "--authorized" in options:
            messages.append(
                "  --authorized confirms that you already have permission for the intended use, "
                "including modification and any disclosure to an inference provider. "
                "This flag grants no rights."
            )
        if command:
            messages.append("  Retry if permitted:\n  " + shlex.join([*command, *options]))
        else:
            messages.append("  If permitted, rerun with " + " ".join(options))
        raise ValueError("\n".join(messages))


def confirm(args, ids):
    # Do not echo provider settings or possible secrets from run commands.
    command = ["python", *sys.argv] if getattr(args, "cmd", None) == "prepare" else None
    inform(
        ids, authorized=args.authorized, restricted=args.allow_restricted_licenses, command=command
    )


def explicit_only(args):
    verify(
        not args.authorized or args.tasks is not None,
        "--authorized applies only to an explicit --tasks selection",
    )


def validate_policy(rows, version):
    record = policy()
    rules = record["tasks"]
    verify(record["version"] == version, "Policy version differs from the bundle")
    for t, row in rows.items():
        check = rules.get(t)
        verify(bool(check) == row["restricted_license"], "Policy mismatch on " + t)
        if check:
            verify(
                check["local_assembly"] == bool(row["release_hold"])
                and check["review"] == row["release_hold"]
                and check["reason"] == row["restricted_reason"]
                and type(check["requires_authorization"]) is bool,
                "License policy drift on " + t,
            )
    if len(rows) == 119:
        verify(set(rules) <= rows.keys(), "Policy refers to unknown task IDs")
