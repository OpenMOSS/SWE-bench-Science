#!/usr/bin/env python3
"""Restore the exact OCI layouts accepted by the Harbor runner from Docker Hub."""

from __future__ import annotations

import argparse
import base64
import concurrent.futures as futures
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

import requests

from release_bundle import Release, selection

ROOT = Path(__file__).resolve().parents[1]
DOCKER = "https://index.docker.io/v1/"
REGISTRY = "https://registry-1.docker.io"
INDEX = json.loads((ROOT / "manifests/registry.json").read_bytes())
SLUG = INDEX["repository"]
PINS = json.loads((ROOT / "manifests/harbor-rc.json").read_bytes())
MANIFEST = "application/vnd.oci.image.manifest.v1+json"


def require(value, msg):
    if not value:
        raise ValueError(msg)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def credentials():
    user, token = os.getenv("DOCKERHUB_USERNAME"), os.getenv("DOCKERHUB_TOKEN")
    if user or token:
        require(user and token, "Set both DOCKERHUB_USERNAME and DOCKERHUB_TOKEN")
        return user, token
    config = Path(os.getenv("DOCKER_CONFIG", Path.home() / ".docker")) / "config.json"
    data = json.loads(config.read_bytes()) if config.exists() else {}
    key = next(
        (
            k
            for k in (DOCKER, "docker.io", "registry-1.docker.io")
            if k in data.get("auths", {})
        ),
        DOCKER,
    )
    helper = data.get("credHelpers", {}).get(key) or data.get("credsStore")
    if helper:
        require(re.fullmatch(r"[a-zA-Z0-9_.-]+", helper), "Invalid Docker helper")
        if not shutil.which("docker-credential-" + helper):
            return None
        p = subprocess.run(
            ["docker-credential-" + helper, "get"],
            input=key + "\n",
            text=True,
            capture_output=True,
            timeout=60,
        )
        if p.returncode == 0:
            obj = json.loads(p.stdout)
            return obj["Username"], obj["Secret"]
    raw = data.get("auths", {}).get(key, {}).get("auth")
    if raw:
        return tuple(base64.b64decode(raw).decode().split(":", 1))
    return None  # Public images also support anonymous pulls.


class Hub:
    def __init__(self, segments=1, workers=5):
        self.segments = segments
        self.workers = workers
        self.lock = threading.Lock()
        self.expires = 0
        self.connections = threading.local()
        self.auth = credentials()

    def session(self):
        if not hasattr(self.connections, "http"):
            self.connections.http = requests.Session()
        return self.connections.http

    def token(self):
        with self.lock:
            if self.expires <= time.monotonic():
                with self.session().get(
                    "https://auth.docker.io/token",
                    auth=self.auth,
                    params={
                        "service": "registry.docker.io",
                        "scope": "repository:" + SLUG + ":pull",
                    },
                    timeout=40,
                    allow_redirects=False,
                ) as r:
                    require(r.status_code == 200, "Docker Hub token request failed. Check credentials or try an anonymous pull.")
                    doc = r.json()
                    self.bearer = doc["token"]
                    self.expires = time.monotonic() + max(
                        1, int(doc.get("expires_in", 300)) - 45
                    )
            return self.bearer

    def ranged(self, url, part, size, workers):
        """Persist contiguous groups of ranges so a retry can resume on a slow CDN route."""
        block = 2 * 1024 * 1024
        offset = part.stat().st_size if part.exists() else 0
        if offset >= size:
            offset = 0

        def get(bounds):
            start, end = bounds
            headers = {"Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
            for i in range(5):
                try:
                    with self.session().get(
                        url,
                        headers={**headers, "Authorization": "Bearer " + self.token()},
                        stream=True,
                        timeout=(15, 60),
                    ) as r:
                        if r.status_code == 401:
                            self.expires = 0
                        elif r.status_code == 200:
                            raise ValueError(
                                "Range unavailable. Retry without --segments."
                            )
                        elif (
                            r.status_code == 206
                            and r.headers.get("Content-Range")
                            == f"bytes {start}-{end}/{size}"
                        ):
                            data = r.content
                            if len(data) == end - start + 1:
                                return data
                except requests.RequestException:
                    pass
                time.sleep(1 + i)
            raise ValueError(f"Could not read bytes {start}-{end}. Retry to resume.")

        with (
            part.open("ab" if offset else "wb") as out,
            futures.ThreadPoolExecutor(workers) as pool,
        ):
            while offset < size:
                bounds = [
                    (i, min(i + block, size) - 1)
                    for i in range(
                        offset, min(size, offset + workers * block * 2), block
                    )
                ]
                for data in pool.map(get, bounds):
                    out.write(data)
                    offset += len(data)
                out.flush()
                print(f"{part.stem[:12]} {offset}/{size} bytes", flush=True)

    def fetch(self, kind, digest, dest, size=None):
        require(re.fullmatch(r"sha256:[a-f0-9]{64}", digest), "Invalid digest")
        require(not dest.is_symlink(), "Refusing linked file")
        if (
            dest.is_file()
            and (size is None or dest.stat().st_size == size)
            and sha(dest) == digest[7:]
        ):
            return
        url = REGISTRY + "/v2/" + SLUG + "/" + kind + "/" + digest
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        require(not part.is_symlink(), "Refusing linked partial download")
        if self.segments > 1 and size and size >= 8 * 1024**2:
            self.ranged(url, part, size, self.segments)
            if part.stat().st_size != size or sha(part) != digest[7:]:
                part.unlink(missing_ok=True)
                raise ValueError("Digest mismatch on " + digest)
            part.replace(dest)
            return
        error = ""
        for attempt in range(6):
            try:
                offset = part.stat().st_size if part.exists() else 0
                if size is None or offset >= size:
                    offset = 0
                headers = {
                    "Accept": MANIFEST if kind == "manifests" else "*/*",
                    "Accept-Encoding": "identity",
                    "Authorization": "Bearer " + self.token(),
                }
                if offset:
                    headers["Range"] = f"bytes={offset}-"
                # requests removes the registry Authorization header on cross-host CDN redirects.
                with self.session().get(
                    url, headers=headers, timeout=(20, 120), stream=True
                ) as resp:
                    if resp.status_code == 401 and attempt == 0:
                        self.expires = 0
                        continue
                    if resp.status_code in (401, 403, 404):
                        raise ValueError(
                            f"Cannot read {SLUG} ({resp.status_code}). Check Docker Hub access."
                        )
                    resp.raise_for_status()
                    if resp.status_code == 206:
                        require(
                            resp.headers.get("Content-Range", "").startswith(
                                f"bytes {offset}-"
                            ),
                            "Wrong download offset",
                        )
                    else:
                        require(resp.status_code == 200, "Unexpected registry response")
                        offset = 0
                    with part.open("ab" if offset else "wb") as out:
                        for block in resp.iter_content(1024 * 1024):
                            out.write(block)
                if (size is None or part.stat().st_size == size) and sha(
                    part
                ) == digest[7:]:
                    part.replace(dest)
                    return
                part.unlink(missing_ok=True)
                error = "digest mismatch"
            except requests.RequestException as exc:
                error = type(exc).__name__
            if attempt < 5:
                time.sleep(2**attempt)
        raise ValueError(
            f"Download failed for {digest} ({error}). Retry the same command to resume."
        )


def extract(part, folder, name, seen):
    with tarfile.open(part, mode="r|gz") as tr:
        for m in tr:
            path = Path(m.name)
            require(
                m.isfile()
                and not path.is_absolute()
                and len(path.parts) >= 2
                and path.parts[0] == name
                and ".." not in path.parts
                and path not in seen,
                "Unexpected transport archive entry",
            )
            target = folder / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                shutil.copyfileobj(tr.extractfile(m), f)
            seen.add(path)


def restore(hub, root, name):
    record = INDEX["archives"][name]
    cache = root / ".transport"
    require(not cache.is_symlink(), "Refusing linked download cache")
    cache.mkdir(exist_ok=True)
    output = root / name
    require(not output.is_symlink(), "Refusing linked output")
    if output.exists():
        stamp = output / ("recipe.json" if name == "local-inputs" else "release.json")
        expected = (
            json.loads((ROOT / "manifests/prepare.json").read_bytes())["recipe_sha256"]
            if name == "local-inputs"
            else PINS["pins"][name]
        )
        require(
            stamp.is_file() and sha(stamp) == expected,
            "Existing directory has a different version",
        )
        return output
    print("Restoring", name, flush=True)
    mf = cache / record["digest"][7:]
    hub.fetch("manifests", record["digest"], mf)
    layers = json.loads(mf.read_bytes())["layers"]
    require(layers == record["layers"], "Unexpected transport layer list")

    def get(v):
        f = cache / v["digest"][7:]
        hub.fetch("blobs", v["digest"], f, v["size"])
        return f

    with futures.ThreadPoolExecutor(hub.workers) as pool:
        sources = list(pool.map(get, layers))
    with tempfile.TemporaryDirectory(dir=root) as d:
        folder = Path(d)
        seen = set()
        for part in sources:
            extract(part, folder, name, seen)
        require(len(seen) == record["files"], "Incomplete transport archive")
        (folder / name).rename(output)
    for part in sources:
        part.unlink(missing_ok=True)
    return output


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path(".science-bundles"))
    p.add_argument(
        "--layout", choices=["default-73", "review-97"], default="default-73"
    )
    p.add_argument(
        "--tasks", help="Fetch just the layers for these explicit prebuilt IDs"
    )
    p.add_argument("--allow-restricted-licenses", action="store_true")
    p.add_argument(
        "--with-local-inputs",
        action="store_true",
        help="Also fetch the extension for local assembly. No original materials are fetched.",
    )
    p.add_argument("--workers", type=int, default=5)
    p.add_argument(
        "--segments",
        type=int,
        default=1,
        help="Optional concurrent ranges per large layer on slow connections. Workers × segments may be at most 32.",
    )
    a = p.parse_args()
    require(
        1 <= a.segments <= 16 and a.segments * a.workers <= 32,
        "Use at most 32 concurrent connections",
    )
    require(1 <= a.workers <= 16, "Choose 1 to 16 download workers")
    require(
        INDEX["pins"] == PINS["pins"] and INDEX["version"] == PINS["version"],
        "Registry index mismatch",
    )
    require(re.fullmatch("[a-z0-9_-]+/[a-z0-9_.-]+", SLUG), "Invalid registry name")
    require(
        not a.with_local_inputs or a.layout == "review-97",
        "Local assembly requires --layout review-97",
    )
    require(
        a.layout != "review-97" or a.allow_restricted_licenses,
        "Review NOTICE.md before using review-97 with --allow-restricted-licenses",
    )
    root = a.out.resolve()
    require(not a.out.is_symlink(), "Refusing linked output")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    hub = Hub(a.segments, a.workers)
    bundle = Release(restore(hub, root, a.layout))
    ids = selection(a.tasks, bundle.rows, restricted=a.allow_restricted_licenses)
    layers = {}
    for t in ids:
        for role in ("environment", "verifier"):
            row = bundle.rows[t]
            digest = row[role + "_image_digest"]
            mf = bundle.oci / "blobs/sha256" / digest[7:]
            require(
                INDEX["images"][t][role]["digest"] == digest and sha(mf) == digest[7:],
                "Unexpected image manifest",
            )
            for v in json.loads(mf.read_bytes())["layers"]:
                layers[v["digest"]] = v["size"]
    print(f"Checking {len(layers)} shared layers for {len(ids)} task pairs", flush=True)
    cache = root / ".transport"

    def download(item):
        key, size = item
        dest = bundle.oci / "blobs/sha256" / key[7:]
        require(dest.parent.resolve() == dest.parent, "Refusing linked blob directory")
        if dest.is_file() and not dest.is_symlink() and sha(dest) == key[7:]:
            return
        f = cache / key[7:]
        hub.fetch("blobs", key, f, size)
        f.replace(dest)

    with futures.ThreadPoolExecutor(a.workers) as pool:
        for n, _ in enumerate(
            pool.map(download, sorted(layers.items(), key=lambda kv: -kv[1])), 1
        ):
            if n % 10 == 0 or n == len(layers):
                print(f"Layers {n}/{len(layers)}", flush=True)
    images = bundle.check(ids if a.tasks else None)
    if a.with_local_inputs:
        from assemble_local import load_recipe

        ext = restore(hub, root, "local-inputs")
        recipe = load_recipe(ext)
        require(
            recipe["base"] == sha(bundle.root / "release.json"),
            "Extension/base mismatch",
        )
        files = dict(recipe["overlay"])
        for k, h in files.items():
            require(sha(ext / "overlay" / k) == h, "Bad overlay file " + k)
        parts = {
            e["sha256"]
            for r in recipe["recipes"].values()
            for e in r["entries"]
            if "sha256" in e and not e.get("git") and not e.get("external")
        }
        for h in parts:
            require(sha(ext / "parts" / h) == h, "Bad local component")
        print("Extension ready for", len(recipe["sources"]["tasks"]), "tasks")
    print(f"Verified {len(images)} images at {bundle.root}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, requests.RequestException) as exc:
        sys.exit(
            type(exc).__name__
            if isinstance(exc, requests.RequestException)
            else str(exc)
        )
