"""Verify OCI descriptor chains before constructing a multi-image Docker archive."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


def verify(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validated_blob(root, desc, seen=None, stores=()):
    key = desc["digest"]
    verify(re.fullmatch(r"sha256:[0-9a-f]{64}", key), "Invalid OCI digest")
    for source in (root, *stores):
        f = source / "blobs/sha256" / key[7:]
        verify(
            not source.is_symlink()
            and not f.parent.is_symlink()
            and not f.parent.parent.is_symlink()
            and not f.is_symlink(),
            "Indirect blob store",
        )
        if f.exists():
            break
    verify(
        f.is_file() and not f.is_symlink() and f.stat().st_size == desc["size"],
        f"Missing or truncated blob {key}",
    )
    if seen is None or key not in seen:
        verify(digest(f) == key[7:], f"Digest mismatch for {key}")
        if seen is not None:
            seen.add(key)
    return f


def image_records(root, tasks, kinds=("environment", "verifier"), pinned=None, stores=()):
    verify(not root.is_symlink() and (root / "index.json").is_file(), "Missing OCI layout")
    index = json.loads((root / "index.json").read_bytes())
    refs = {}
    verify(index["schemaVersion"] == 2, "Expected OCI schema 2")
    for desc in index["manifests"]:
        ref = desc["annotations"]["org.opencontainers.image.ref.name"]
        verify(ref not in refs, "Duplicate OCI reference")
        refs[ref] = desc
    for task in tasks:
        verify(re.fullmatch(r"\d{3}", task), "Invalid task ID")
        for kind in kinds:
            ref = kind + "-" + task
            manifest_desc = refs[ref]
            if pinned is not None:
                verify(
                    pinned[task][kind + "_image_digest"] == manifest_desc["digest"],
                    f"Unexpected {kind} manifest for {task}",
                )
            manifest = json.loads(validated_blob(root, manifest_desc, stores=stores).read_bytes())
            verify(
                manifest.get("schemaVersion") == 2
                and manifest.get("mediaType") == "application/vnd.oci.image.manifest.v1+json",
                "Unexpected manifest type",
            )
            verify(
                manifest["config"]["mediaType"] == "application/vnd.oci.image.config.v1+json",
                "Unexpected image config type",
            )
            config = validated_blob(root, manifest["config"], stores=stores)
            cfg = json.loads(config.read_bytes())
            labels = cfg["config"]["Labels"]
            verify(
                cfg["os"] == "linux"
                and cfg["architecture"] == "amd64"
                and labels["org.openmoss.swe.role"] == kind
                and labels["org.openmoss.swe.task"] == task
                and labels["org.openmoss.swe.network"] == "none",
                "Inconsistent image identity",
            )
            verify(
                cfg["rootfs"].get("type") == "layers"
                and len(cfg["rootfs"]["diff_ids"]) == len(manifest["layers"]) > 0,
                "Unexpected layers",
            )
            verify(
                all(
                    re.fullmatch("sha256:[0-9a-f]{64}", value)
                    for value in cfg["rootfs"]["diff_ids"]
                ),
                "Invalid layer identity",
            )
            verify(
                all(
                    d.get("mediaType") == "application/vnd.oci.image.layer.v1.tar+gzip"
                    for d in manifest["layers"]
                ),
                "Invalid layer media type",
            )
            verify(
                cfg["config"].get("User") == ("64000:64000" if kind == "environment" else "0:0"),
                "Unexpected image account",
            )
            if pinned is not None:
                row = pinned[task]
                verify(
                    row[kind + "_image_id"] == manifest["config"]["digest"]
                    and row["tree"] == labels["org.openmoss.swe.baseline"]
                    and row["public_payload_sha256"] == labels["org.openmoss.swe.public-sha256"]
                    and row["version"] == labels["org.opencontainers.image.version"]
                    and row["lock_sha256"] == labels["org.openmoss.swe.lock-sha256"]
                    and str(row["restricted_license"]).lower()
                    == labels["org.openmoss.swe.restricted"]
                    and labels["org.openmoss.swe.distribution"]
                    == row.get(
                        "redistribution_status",
                        "review-required" if row["release_hold"] else "internal-rc",
                    )
                    and (
                        "redistribution_status" not in row
                        or (
                            labels["org.openmoss.swe.materials-sha256"]
                            == row["materials_manifest_sha256"]
                            and labels["org.openmoss.swe.license-gate"] == row["license_gate"]
                            and labels["org.openmoss.swe.license-source"] == row["license_source"]
                        )
                    )
                    and (
                        labels["org.openmoss.swe.terminal-sha256"] == row["terminal_sha256"]
                        if kind == "environment"
                        else (
                            labels["org.openmoss.swe.contract-sha256"] == row["contract_sha256"]
                            and labels["org.openmoss.swe.private-sha256"]
                            == row["private_suite_sha256"]
                        )
                    ),
                    f"Unexpected image ID or task content for {task} ({kind})",
                )
            yield task, kind, manifest, config


def docker_ids(tags):
    args = ["docker", "image", "inspect", "--format", "{{json .RepoTags}} {{.Id}}", *tags]
    result = subprocess.run(args, capture_output=True, text=True)
    out = {}
    for row in result.stdout.splitlines():
        if not row.strip():
            continue
        names, digest = row.rsplit(" ", 1)
        for name in json.loads(names) or ():
            if name in tags:
                out[name] = digest
    if (
        result.returncode
        and "No such image" not in result.stderr
        and "No such object" not in result.stderr
    ):
        raise RuntimeError(result.stderr[:400])
    return out


def write_archive(root, items, archive_path, seen=None, expand=False, stores=()):
    seen = set() if seen is None else seen

    def add(archive, name, payload, size):
        entry = tarfile.TarInfo(name)
        entry.size = size
        entry.mode = 0o644
        archive.addfile(entry, payload)

    emitted = set()
    docs = []
    with tarfile.open(archive_path, "w", format=tarfile.GNU_FORMAT) as archive:
        for tag, manifest, config in items:
            cn = config.name + ".json"
            with config.open("rb") as inp:
                add(archive, cn, inp, config.stat().st_size)
            layers = []
            for i, desc in enumerate(manifest["layers"]):
                path = validated_blob(root, desc, seen, stores)
                name = path.name + "/layer.tar"
                layers.append(name)
                if name in emitted:
                    continue
                emitted.add(name)
                if expand:
                    with (
                        gzip.open(path, "rb") as g,
                        tempfile.TemporaryFile(dir=archive_path.parent) as file,
                    ):
                        shutil.copyfileobj(g, file, 1024 * 1024)
                        size = file.tell()
                        file.seek(0)
                        add(archive, name, file, size)
                else:
                    with path.open("rb") as inp:
                        add(archive, name, inp, desc["size"])
            docs.append({"Config": cn, "RepoTags": [tag], "Layers": layers})
        raw = json.dumps(docs).encode()
        add(archive, "manifest.json", io.BytesIO(raw), len(raw))


def load(
    root, tasks, *, pinned=None, prefix="swe-rc", seen=None, expand=False, check=False, stores=()
):
    verify(re.fullmatch(r"[a-z0-9]+(?:[.-][a-z0-9]+)*", prefix), "Invalid local tag prefix")
    verify(tasks and len(set(tasks)) == len(tasks), "Choose distinct task IDs")
    pairs = list(image_records(root, tasks, pinned=pinned, stores=stores))
    items = [(f"{prefix}-{kind}:{t}", doc, config) for t, kind, doc, config in pairs]
    expected = {tag: "sha256:" + cfg.name for tag, doc, cfg in items}
    if check:
        for tag, doc, cfg in items:
            for d in doc["layers"]:
                validated_blob(root, d, seen, stores)
        return expected
    found = docker_ids(list(expected))
    verify(
        all(found[k] == expected[k] for k in found),
        "A different image already owns a requested local tag",
    )
    missing = [pair for pair in items if pair[0] not in found]
    if missing:
        with tempfile.TemporaryDirectory(prefix="swe-archive-") as tmp:
            archive = Path(tmp) / "images.tar"
            write_archive(root, missing, archive, seen, expand, stores)
            subprocess.run(
                ["docker", "image", "load", "-i", str(archive), "--quiet"], check=True, timeout=1200
            )
        verify(docker_ids(list(expected)) == expected, "Unexpected Docker image ID after load")
    return expected
