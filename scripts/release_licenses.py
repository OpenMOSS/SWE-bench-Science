"""Inspect the task-specific material record without pulling an image or running an agent."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

STANDARD = (
    "The upstream terms apply separately to each item. A selection flag cannot confer rights. "
    "A citation identifies a source and carries no copy of that work. Exclusions describe "
    "omitted material. Consult the original notices before reuse or redistribution."
)
FIELDS = (
    "scope",
    "kind",
    "path",
    "source_url",
    "copyright",
    "license",
    "modified",
    "third_party_exceptions",
    "distribution_decision",
)
SCOPES = {"source", "component", "material", "citation", "project", "runtime"}
DECISIONS = {"bundled", "restricted", "excluded", "citation-only"}
GATES = {"none", "gpl-family", "noncommercial", "restricted-materials"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(doc):
    """Match the original material-policy serializer, including the terminating newline."""
    return (json.dumps(doc, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def validate(doc):
    tid = doc["task_id"]
    require(bool(re.fullmatch(r"[0-9]{3}", tid)) and 1 <= int(tid) <= 119, "Invalid ID")
    require(doc["schema_version"] == 2 and doc["review_standard"] == STANDARD, "Wrong schema")
    require(doc["license_gate"] in GATES, "Unknown license gate")
    restricted = doc["license_gate"] != "none"
    require(doc["requires_restricted_gate"] is restricted, "Inconsistent gate")
    require(bool(doc["restricted_reason"]) == restricted, "Missing or extraneous restriction")
    require(not doc["release_hold"] or restricted, "Review holds must require opt-in")
    for name in [
        "source_license",
        "license_source",
        "source_kind",
        "repository_url",
        "reviewed_on",
    ]:
        require(isinstance(doc[name], str) and doc[name].strip(), "Missing " + name)
    require(bool(re.fullmatch("[a-f0-9]{40}", doc["base_commit"])), "Unpinned provenance")
    items = doc["materials"]
    require(items and items[0]["scope"] == "source", "Missing source attribution")
    require(sum(v["scope"] == "source" for v in items) == 1, "Ambiguous source attribution")
    require(items[0]["license"] == doc["source_license"], "Different source terms")
    for item in items:
        require(all(k in item for k in FIELDS), "Incomplete component record")
        require(type(item["modified"]) is bool, "Expected boolean modification status")
        require(all(isinstance(item[k], str) for k in FIELDS if k != "modified"), "Expected text")
        require(item["scope"] in SCOPES and item["kind"] and item["path"], "Missing scope or path")
        action = item["distribution_decision"]
        require(action in DECISIONS, "Invalid distribution decision")
        require((action == "citation-only") == (item["scope"] == "citation"), "Citation mismatch")
        require(item["source_url"].startswith(("https://", "http://")), "Missing provenance")
        require(item["license"] or item["scope"] in {"project", "citation"}, "Missing terms")
        require(action != "restricted" or restricted, "An item requires explicit selection")
    require(doc["gpl_family"] is True or doc["gpl_family"] is False, "Invalid GPL marker")
    require(not doc["gpl_family"] or restricted, "Missing GPL selector")
    require(doc["license_gate"] != "gpl-family" or doc["gpl_family"], "Invalid GPL selector")
    require(doc["provenance_path"] in ("", "fixtures/PROVENANCE.md"), "Unexpected notice path")
    require(bool(doc["provenance_path"]) == bool(doc.get("fixture_notice")), "Missing provenance")
    for p, h in doc.get("evidence_sha256", {}).items():
        require(p and not p.startswith("/") and ".." not in p.split("/"), "Invalid evidence path")
        require(bool(re.fullmatch("[a-f0-9]{64}", h)), "Invalid evidence hash")


def summary(doc):
    validate(doc)
    items = doc["materials"]
    included = [v for v in items if v["distribution_decision"] in ("bundled", "restricted")]
    material = [v for v in included if v["scope"] in {"material", "project"}]
    licenses = sorted({v["license"] for v in material if v["license"]})
    components = sorted(
        {v["license"] for v in included if v["scope"] in {"component", "runtime"} and v["license"]}
    )
    gate = doc["requires_restricted_gate"]
    restricted = any(v["distribution_decision"] == "restricted" for v in material)
    status = "local-inputs-only" if doc["release_hold"] else ("opt-in" if gate else "standard")
    return {
        **{
            k: doc[k]
            for k in (
                "repository_url",
                "base_commit",
                "source_kind",
                "source_license",
                "license_source",
                "gpl_family",
                "license_gate",
                "restricted_reason",
                "release_hold",
            )
        },
        "material_license": "; ".join(licenses),
        "material_licenses": licenses,
        "material_license_source": "MATERIALS.json",
        "materials_provenance": doc["provenance_path"] or "MATERIALS_LICENSES.md",
        "materials_manifest_sha256": sha(canonical(doc)),
        "material_restricted": restricted,
        "materials_gate": restricted,
        "restricted_license": gate,
        "component_licenses": components,
        "redistribution_status": status,
        "citation_groups": sum(v["scope"] == "citation" for v in items),
        "excluded_material_groups": sum(v["distribution_decision"] == "excluded" for v in items),
    }


def render(doc):
    item = summary(doc)
    lines = [
        f"# Task {doc['task_id']} materials and provenance",
        "",
        f"Reviewed on {doc['reviewed_on']} · {item['redistribution_status']} · {doc['license_gate']}",
        "",
        STANDARD,
        "",
        "Paths refer to the task checkout in the image. Runtime paths start with /opt/. "
        "Package inventories and the full file hashes accompany the matching image bundle.",
        "",
        "## Upstream source",
        "",
        f"[{doc['repository_url']}]({doc['repository_url']}) at `{doc['base_commit']}`. "
        f"Source form · {doc['source_kind']}. The primary license record is `{doc['source_license']}`.",
        "",
        "See " + ", ".join("`" + name + "`" for name in doc["license_source"].split("; ")) + ".",
        "",
    ]
    if doc["restricted_reason"]:
        lines += ["## Selection", "", doc["restricted_reason"], ""]
    if doc["release_hold"]:
        lines += ["**Local inputs only.** " + doc["release_hold"], ""]
    if doc.get("fixture_notice"):
        lines += [
            "Additional attribution appears in [the fixture notice](fixtures/PROVENANCE.md).",
            "",
        ]
    names = {
        "bundled": "Included",
        "restricted": "Restricted",
        "citation-only": "Reference only",
        "excluded": "Excluded",
    }
    cc = {
        "CC-BY-4.0": "by/4.0",
        "CC-BY-3.0": "by/3.0",
        "CC-BY-SA-4.0": "by-sa/4.0",
        "CC-BY-NC-ND-4.0": "by-nc-nd/4.0",
        "CC-BY-ND-4.0": "by-nd/4.0",
        "CC-BY-NC-SA-4.0": "by-nc-sa/4.0",
    }
    for i, v in enumerate(doc["materials"], 1):
        lic = v["license"] or (
            "Citation only"
            if v["scope"] == "citation"
            else "No separate third-party license stated"
        )
        if lic in cc:
            lic = f"[{lic}](https://creativecommons.org/licenses/{cc[lic]}/)"
        elif lic == "CC0-1.0":
            lic = "[CC0-1.0](https://creativecommons.org/publicdomain/zero/1.0/)"
        lines += [
            f"## {i}. {v['kind'].replace('_',' ').capitalize()}",
            "",
            f"**{names[v['distribution_decision']]}** · {v['scope']} · {lic}",
            "",
            f"`{v['path']}`",
            "",
        ]
        if v["copyright"]:
            lines += [v["copyright"], ""]
        if v["scope"] != "citation" and v["distribution_decision"] != "excluded":
            lines += [
                "Modified or converted." if v["modified"] else "No modification recorded.",
                "",
            ]
        lines += ["\n\n".join("<" + u + ">" for u in v["source_url"].split("; ")), ""]
        for key in ("third_party_exceptions", "notes"):
            if v.get(key):
                lines += [v[key], ""]
    return ("\n".join(lines).rstrip() + "\n").encode()


def files(doc):
    result = {"MATERIALS.json": canonical(doc), "MATERIALS_LICENSES.md": render(doc)}
    if doc.get("fixture_notice"):
        result[doc["provenance_path"]] = doc["fixture_notice"].encode()
    return result


def check(row, read, payload=None):
    """Compare summaries, notices and, for a bundle, the tracked image inventory."""
    name = row["release_id"]
    root = "tasks/task_" + name + "/environment/public/"
    buf = read(root + "MATERIALS.json")
    require(sha(buf) == row["materials_manifest_sha256"], "Material digest mismatch " + name)
    doc = json.loads(buf)
    require(doc["task_id"] == name, "Material ID mismatch " + name)
    for key, value in summary(doc).items():
        require(
            type(row[key]) is type(value) and row[key] == value,
            "Inconsistent " + key + " for " + name,
        )
    for path, data in files(doc).items():
        require(read(root + path) == data, "Notice drift in " + name + "/" + path)
        if payload is not None:
            require(payload.get(path) == sha(data), "Notice absent from image inventory " + name)
    if payload is not None:
        for path, h in doc["evidence_sha256"].items():
            require(payload.get(path) == h, "Provenance mismatch " + name + "/" + path)
        for path in doc["license_source"].split("; "):
            require(path in payload, "Source license missing " + name + "/" + path)
    return doc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Extracted source catalogue or matching image bundle",
    )
    parser.add_argument("--task", metavar="NNN", help="Print the selected notice")
    parser.add_argument("--json", action="store_true", help="Print structured records")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)

    def read(name):
        p = root / name
        require(p.resolve(strict=True) == p and p.is_file(), "Missing or linked file " + name)
        return p.read_bytes()

    # The maintenance checkout can also contain the older preview's tasks.jsonl.
    # Only read structured release rows when the corresponding task tree is present.
    docs = {}
    for line in read("manifests/harbor-materials.jsonl").splitlines():
        doc = json.loads(line)
        validate(doc)
        require(doc["task_id"] not in docs and line + b"\n" == canonical(doc), "Bad material index")
        docs[doc["task_id"]] = doc
    rows = {}
    if (
        (root / "tasks").exists()
        or (root / "release.json").exists()
        or (root / "data/tasks.csv").exists()
    ):
        values = list(map(json.loads, read("manifests/tasks.jsonl").splitlines()))
        rows = {r["release_id"]: r for r in values}
        require(
            len(rows) == len(values) and list(rows) == list(docs),
            "Task and material indices differ",
        )
    if args.task is not None:
        require(bool(re.fullmatch("[0-9]{1,3}", args.task)), "Expected a numeric task ID")
        require(args.task.zfill(3) in docs, "Task unavailable")
        docs = {args.task.zfill(3): docs[args.task.zfill(3)]}
    require(docs, "Empty material inventory")
    for t, doc in docs.items():
        row = summary(doc)
        if rows:
            require(
                json.loads(read(f"tasks/task_{t}/metadata.json")) == rows[t], "Metadata drift " + t
            )
            require(check(rows[t], read) == doc, "Inconsistent material record " + t)
        if args.json:
            print(canonical(doc).decode().rstrip())
        elif args.task:
            print(render(doc).decode(), end="")
        else:
            print(
                t,
                row["redistribution_status"],
                row["license_gate"],
                row["source_license"],
                row["material_license"] or "-",
                sep="\t",
            )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as e:
        raise SystemExit(str(e)) from e
