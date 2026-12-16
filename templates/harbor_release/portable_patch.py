"""Apply source changes against a trusted, disposable Git index."""

from __future__ import annotations

from pathlib import Path
import subprocess

BINARY = ("*.so", "*.o", "*.a", "*.pyd", "*.dll", "*.dylib", "*.so.[0-9]*")
BUILD_OUTPUTS = ("source/build/*", "source/.eggs/*", "source/dist/*")


def apply(repo: Path, patch: Path, contract: dict, env: dict[str, str]) -> list[str]:
    """Exclude only known products. Any retained conflict is fatal."""
    if not patch.is_file() or patch.is_symlink():
        raise ValueError("Missing or invalid model.patch")
    if not patch.stat().st_size:
        return []
    patterns = [*BINARY, "artifacts/model.patch", *contract["generated"]]
    if contract["source_build"]:
        patterns.extend(BUILD_OUTPUTS)
    patterns.extend(name + "*" for name in contract["build_directories"])
    flags = ["--exclude=" + name for name in sorted(set(patterns))]
    common = ["git", "apply", "--binary", "--whitespace=nowarn"]

    def stats(extra):
        data = subprocess.check_output(
            [*common, "--numstat", "-z", *extra, "--", str(patch.resolve())],
            cwd=repo,
            env=env,
            timeout=120,
        )
        return {record.split(b"\t", 2)[2].decode("utf8") for record in data.split(b"\0") if record}

    original, kept = stats([]), stats(flags)
    removed = sorted(original - kept)
    if not kept:
        raise ValueError("A nonempty patch must contain source edits")
    subprocess.run(
        [*common, "--cached", *flags, "--", str(patch.resolve())],
        cwd=repo,
        check=True,
        env=env,
        timeout=120,
    )
    return removed
