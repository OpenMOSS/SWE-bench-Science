"""Read-only release validation and explicitly gated local Docker import."""

from __future__ import annotations

import collections
import hashlib
import json
import re
import subprocess
from pathlib import Path

import tomllib
from agent_clients import VERSIONS
from importoci import digest, load, verify
from prepare_policy import task_ids, validate_policy
from release_licenses import check as check_licenses

PINS = Path(__file__).resolve().parents[1] / "manifests" / "harbor-rc.json"
PREFIX = "swe-science-v0.2.0"


def selection(text, rows, *, restricted=False, internal=False):
    """No implicit skips for explicit IDs. Never infer authorization from bundle size."""
    if text is None:
        selected = [
            t
            for t, row in rows.items()
            if (restricted or not row["restricted_license"])
            and (internal or not row["release_hold"])
        ]
    else:
        selected = task_ids(text)
    verify(selected and len(set(selected)) == len(selected), "No tasks or duplicate task IDs")
    for t in selected:
        verify(t in rows, f"{t} is not included in this bundle")
        verify(
            restricted or not rows[t]["restricted_license"],
            f"{t} requires --allow-restricted-licenses after reviewing its terms",
        )
        verify(internal or not rows[t]["release_hold"], f"{t} is held for internal review only")
    return selected


class Release:
    def __init__(self, root, *, base=None, cache=None):
        self.root = root.resolve(strict=True)
        self.base = base
        self.stores = () if base is None else (base.oci, cache)
        self.inputs = [self.root] if base is None else [base.root, self.root.parent, cache.parent]
        pins = json.loads(PINS.read_bytes())
        path = self.root / "release.json"
        verify(path.is_file() and not path.is_symlink(), "Missing release.json")
        pin = digest(path)
        self.prefix = PREFIX
        verify(pin in pins["pins"].values(), "Unrecognized release digest")
        meta = json.loads(path.read_bytes())
        verify(
            pins["pins"][meta["layout"]] == pin and pins["version"] == meta["version"],
            "Wrong release version or layout",
        )
        self.meta = meta
        self.inventory = {}
        for line in self._verified("SHA256SUMS", meta["inventory_sha256"]).read_text().splitlines():
            sha, name = line.split("  ", 1)
            verify(
                re.fullmatch("[0-9a-f]{64}", sha)
                and name not in self.inventory
                and not Path(name).is_absolute()
                and ".." not in Path(name).parts,
                "Bad file inventory",
            )
            self.inventory[name] = sha
        buf = self._verified("manifests/tasks.jsonl", meta["manifest_sha256"]).read_bytes()
        self.capture = self._verified("runtime/collect.sh", meta["collector_sha256"]).read_text()
        index = self._verified("oci/index.json", meta["index_sha256"])
        verify(json.loads(index.read_bytes())["schemaVersion"] == 2, "Invalid OCI index")
        self.rows = {}
        for line in buf.splitlines():
            r = json.loads(line)
            t = r["release_id"]
            verify(
                t not in self.rows
                and re.fullmatch(r"[0-9]{3}", t)
                and r["version"] == meta["version"]
                and r["agent_cli"] == VERSIONS
                and r["task_path"] == "tasks/task_" + t
                and r["score_mode"] == "private_only"
                and r["harbor_version"] == meta["harbor"]
                and r["profile"] == meta["profile"]
                and r["agent_network"] == "harbor-inference-only"
                and r["verifier_network"] == "none"
                and (r["license_gate"] != "none") == r["restricted_license"],
                "Inconsistent task manifest",
            )
            self.rows[t] = r
        verify(
            list(self.rows) == meta["ids"]
            and len(self.rows) == meta["task_count"]
            and sum(r["expected_count"] for r in self.rows.values()) == meta["private_cases"]
            and [t for t, r in self.rows.items() if r["release_hold"]] == meta["holds"]
            and collections.Counter(r["license_gate"] for r in self.rows.values())
            == meta["license_gates"],
            "Release totals disagree",
        )
        validate_policy(self.rows, meta["version"])
        policies = self._verified("manifests/harbor-materials.jsonl").read_bytes().splitlines()
        verify(
            len(policies) == len(self.rows)
            and all(
                hashlib.sha256(line + b"\n").hexdigest() == row["materials_manifest_sha256"]
                for row, line in zip(self.rows.values(), policies, strict=True)
            ),
            "Material index differs from the task manifest",
        )
        verify(
            all(
                (not row["release_hold"] or meta["layout"] == "internal-119")
                and (not row["restricted_license"] or not meta["layout"].startswith("default-"))
                for row in self.rows.values()
            ),
            "Unexpected opt-in or held task in this layout",
        )
        self.oci = self.root / "oci"

    def _verified(self, name, expected=None):
        p = self.root
        for part in Path(name).parts:
            p = p / part
            verify(not p.is_symlink(), f"Symlink in {name}")
        if self.base and not p.exists():
            wanted = expected or self.inventory[name]
            verify(self.base.inventory.get(name) == wanted, "Missing extension file " + name)
            return self.base._verified(name, wanted)
        verify(
            p.is_file() and digest(p) == (expected or self.inventory[name]),
            f"Bad digest for {name}",
        )
        return p

    def instruction(self, t):
        r = self.rows[t]
        return self._verified(
            r["task_path"] + "/instruction.md", r["instruction_sha256"]
        ).read_bytes()

    def check(self, tasks=None):
        """Without a selection, also reject orphans, unlisted files and missing metadata."""
        full = tasks is None
        verify(not (full and self.base), "Specify the tasks to verify in a locally extended bundle")
        tasks = list(self.rows) if full else tasks
        if full:
            files = set()
            for p in self.root.rglob("*"):
                verify(not p.is_symlink(), f"Symlink in release {p}")
                if not p.is_dir():
                    verify(p.is_file(), f"Unexpected object {p}")
                    files.add(p.relative_to(self.root).as_posix())
            verify(
                files == {"SHA256SUMS", "release.json", *self.inventory},
                "Unlisted or missing files",
            )
            for name in self.inventory:
                if not name.startswith("oci/blobs/sha256/"):
                    self._verified(name)
            blobs = {k.rsplit("/", 1)[-1] for k in files if k.startswith("oci/blobs/sha256/")}
            verify(
                len(blobs) == self.meta["blobs"]
                and all(self.inventory["oci/blobs/sha256/" + x] == x for x in blobs),
                "Blob inventory mismatch",
            )
            refs = json.loads((self.oci / "index.json").read_bytes())["manifests"]
            verify(len(refs) == 2 * len(tasks) == self.meta["image_count"], "Unexpected images")
        seen = set()
        for t in tasks:
            row = self.rows[t]
            self.instruction(t)
            root = row["task_path"] + "/"
            verify(
                json.loads(self._verified(root + "metadata.json").read_bytes()) == row,
                "Task metadata has drifted",
            )
            payload = json.loads(self._verified(f"inventories/{t}.json").read_bytes())
            check_licenses(row, lambda name: self._verified(name).read_bytes(), payload)
            cfg = tomllib.loads(self._verified(root + "task.toml").read_text())
            tests = json.loads(self._verified(root + "tests/docker-compose.yaml").read_bytes())
            agent = json.loads(
                self._verified(root + "environment/docker-compose.yaml").read_bytes()
            )
            verify(
                all(doc["services"]["main"]["network_mode"] == "none" for doc in (agent, tests))
                and cfg["verifier"]["environment_mode"] == "separate"
                and cfg["agent"]["user"] == "solver",
                "Invalid offline task",
            )
        tags = load(
            self.oci,
            tasks,
            pinned=self.rows,
            prefix=self.prefix,
            seen=seen,
            check=True,
            stores=self.stores,
        )
        if full:
            # The config and manifest are hashed by image_records. Each layer was hashed above.
            reachable = {x[7:] for x in seen}
            for r in self.rows.values():
                for kind in ("environment", "verifier"):
                    reachable.add(r[kind + "_image_digest"][7:])
                    reachable.add(r[kind + "_image_id"][7:])
            verify(blobs == reachable, "Unreferenced image blobs")
        return tags

    def preload(self, tasks, *, expand=False):
        """Import only verified, explicitly selected pairs. Never retag an existing image."""
        verify(
            subprocess.check_output(
                ["docker", "info", "--format", "{{.OSType}}/{{.Architecture}}"], text=True
            ).strip()
            in ("linux/x86_64", "linux/amd64"),
            "Use a Linux x86_64 Docker host",
        )
        wanted = self.check(tasks)
        # Bound the temporary archive footprint even on a full machine.
        seen = set()
        for offset in range(0, len(tasks), 8):
            batch = tasks[offset : offset + 8]
            load(
                self.oci,
                batch,
                pinned=self.rows,
                prefix=self.prefix,
                seen=seen,
                expand=expand,
                stores=self.stores,
            )
        return wanted

    def materialize(self, tasks, out, *, client=None):
        from harbor_release import make_task

        verify(not out.exists() and not out.is_symlink(), "Choose a new task directory")
        return {
            t: make_task(
                self.rows[t],
                self.instruction(t),
                out,
                self.capture,
                local=True,
                prefix=self.prefix,
                docker_none=client is None,
                client=client,
            )
            for t in tasks
        }
