#!/usr/bin/env python3
"""Validate the release catalogue without a Docker daemon or network."""

import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(name):
    return json.loads((ROOT / name).read_bytes())


def require(ok, name):
    if not ok:
        raise ValueError(f"Catalogue mismatch in {name}")


def main():
    meta = read("manifests/release_provenance.json")
    for path, expected in meta["files"].items():
        got = hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        require(got == expected, path)
    registry = read("manifests/registry.json")
    require(read("manifests/harbor-rc.json")["pins"] == registry["pins"], "pins")
    raw = (ROOT / "manifests/tasks.jsonl").read_bytes()
    rows = {v["release_id"]: v for v in map(json.loads, raw.splitlines())}
    with (ROOT / "data/tasks.csv").open(encoding="utf-8", newline="") as fh:
        table = list(csv.DictReader(fh))
    with (ROOT / "data/images.csv").open(encoding="utf-8", newline="") as fh:
        refs = list(csv.DictReader(fh))
    ids = [f"{i:03}" for i in range(1, 120)]
    require(
        list(rows)
        == [x["task_id"] for x in table]
        == [x["task_id"] for x in refs]
        == ids,
        "IDs",
    )
    require(sum(r["expected_count"] for r in rows.values()) == 1405, "test inventory")
    for t, rec, img in zip(ids, table, refs, strict=True):
        row = rows[t]
        require(read(row["task_path"] + "/metadata.json") == row, t)
        require(
            rec["science_knowledge_ablation"]
            == str(row["science_knowledge_ablation"]).lower(),
            t,
        )
        for role in ("environment", "verifier"):
            digest = row[role + "_image_digest"]
            require(digest == rec[role + "_image_digest"], t)
            url = "docker.io/" + registry["repository"]
            if row["release_hold"]:
                require(
                    t not in registry["images"]
                    and img[role + "_image"] == ""
                    and not img[role + "_image_tag"],
                    t,
                )
            else:
                item = registry["images"][t][role]
                require(
                    item["digest"] == digest
                    and img[role + "_image"] == url + "@" + digest,
                    t,
                )
                require(img[role + "_image_tag"] == url + ":" + item["tag"], t)
    subsets = {
        "all-119": ids,
        "default-73": [t for t in ids if not rows[t]["restricted_license"]],
        "review-97": sorted(registry["images"]),
        "local-22": [t for t in ids if rows[t]["release_hold"]],
        "science-91": [t for t in ids if rows[t]["science_knowledge_ablation"]],
    }
    for key, values in subsets.items():
        require(
            len(values) == int(key.split("-")[1])
            and read("selections/" + key + ".json")["task_ids"] == values,
            key,
        )
    print(
        "Verified 119 tasks, 1,405 private checks, 91 comparison tasks, 97 prebuilt pairs and 22 local tasks."
    )


if __name__ == "__main__":
    main()
