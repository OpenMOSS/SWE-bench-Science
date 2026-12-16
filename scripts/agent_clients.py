"""Fetch only the official pinned Linux x86_64 client executable or use an offline npm archive."""

from __future__ import annotations

import argparse
import base64
import hashlib
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.request

PACKAGES = {
    "claude": (
        "2.1.221",
        "https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/-/claude-code-linux-x64-2.1.221.tgz",
        "N6PpT3rojCsv2abuA+p7QgNq8HvnMHORt5lI17K3fD6rakzYVjIBLsOmPSNhfl5QA7+b0WjNPWHzbswgZ/9QUQ==",
        "package/claude",
        "60db8e88d42c24b5199c92cfd56ec88370c510c3789c6f364af748354f087ada",
    ),
    "codex": (
        "0.144.5",
        "https://registry.npmjs.org/@openai/codex/-/codex-0.144.5-linux-x64.tgz",
        "FalLJlBQGFdK8Gc3kj9sa/ekNdgkHhUawLaKkvy5CtB18JaP2YxtTP/Pe1pD2iBiq8mMUliRnafpF6AdBdQMbg==",
        "package/vendor/x86_64-unknown-linux-musl/bin/codex",
        "058d616bde049c0648b72d53a22a54bf428eeb3f10e76cb4d6d4d4f81b764600",
    ),
}
VERSIONS = {k: v[0] for k, v in PACKAGES.items()}


def validate_client(name: str, path: Path) -> Path:
    version, _, _, _, digest = PACKAGES[name]
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o111 != 0o111:
        raise ValueError(f"Expected an executable regular Linux file at {path}")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Expected the official {name} {version} executable")
    return path.resolve(strict=True)


def install(name: str, directory: Path, archive: Path | None = None) -> Path:
    directory.mkdir(exist_ok=True, parents=True)
    dest = directory / name
    if dest.exists() or dest.is_symlink():
        return validate_client(name, dest)
    version, url, integrity, target, _ = PACKAGES[name]
    with tempfile.TemporaryDirectory(dir=directory) as work:
        if archive is None:
            archive = Path(work) / "client.tgz"
            with urllib.request.urlopen(url, timeout=120) as response, archive.open("xb") as out:
                shutil.copyfileobj(response, out)
        with archive.open("rb") as f:
            if hashlib.file_digest(f, "sha512").digest() != base64.b64decode(
                integrity, validate=True
            ):
                raise ValueError(f"Archive integrity mismatch for {name} {version}")
            f.seek(0)
            with tarfile.open(fileobj=f, mode="r:gz") as tar:
                item = tar.getmember(target)
                if not item.isfile():
                    raise ValueError("Missing client in npm package")
                tmp = Path(work) / name
                with tar.extractfile(item) as src, tmp.open("xb") as out:
                    shutil.copyfileobj(src, out)
        tmp.chmod(0o755)
        validate_client(name, tmp)
        # Publish atomically and never replace a local executable.
        os.link(tmp, dest)
    return dest.resolve()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("agent", choices=VERSIONS)
    parser.add_argument("--archive", type=Path, help="Use this .tgz without a download")
    parser.add_argument("--client-dir", type=Path, default=Path(".science-clients"))
    args = parser.parse_args()
    print(install(args.agent, args.client_dir, args.archive))


if __name__ == "__main__":
    main()
