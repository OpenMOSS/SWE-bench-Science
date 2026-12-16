#!/usr/bin/env python3
"""Recreate image pairs locally from digest-checked upstream inputs."""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from importoci import digest, verify
from prepare_inputs import acquire, local_file, sha, source_file
from prepare_policy import add_options, inform, policy
from release_bundle import Release


def load_recipe(folder):
    p = local_file(folder, "recipe.json")
    verify(p.stat().st_size < 4 * 2**20, "Unexpected recipe size")
    data = p.read_bytes()
    verify(sha(data) == policy()["recipe_sha256"], "Wrong recovery recipe")
    return json.loads(data)


def exclude_rules(row):
    """Recreate the per-task Git ignore file from the pinned image contract."""
    lines = ["/" + name for name in row["generated"]]
    if row["source_build"]:
        lines += [
            "/source/build/",
            "/source/.eggs/",
            "/source/dist/",
            "/source/**/*.egg-info/",
            "/source/**/*.so",
            "/source/**/*.o",
        ]
    return "".join(line + "\n" for line in lines).encode()


def baseline(repo, row):
    env = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    for role in ("AUTHOR", "COMMITTER"):
        env.update(
            {
                f"GIT_{role}_NAME": "SWE-bench Science",
                f"GIT_{role}_EMAIL": "baseline@example.invalid",
                f"GIT_{role}_DATE": "2025-01-01T00:00:00Z",
            }
        )

    def git(*args):
        subprocess.run(
            ["git", *args], cwd=repo, env=env, check=True, timeout=240, stdin=subprocess.DEVNULL
        )

    git("init", "--quiet", "-b", "main", "--template=")
    for key, val in [
        ("user.name", env["GIT_AUTHOR_NAME"]),
        ("user.email", env["GIT_AUTHOR_EMAIL"]),
        ("core.autocrlf", "false"),
        ("core.logAllRefUpdates", "false"),
    ]:
        git("config", key, val)
    git("add", "-A", "-f", "--", ".")
    git("commit", "--quiet", "-m", "baseline")
    # Parallel delta selection depends on host CPU count and scheduling, even for the
    # same tree. The resulting .pack file participates in the image digest.
    git("-c", "pack.threads=1", "gc", "--quiet", "--prune=now")
    gitdir = repo / ".git"
    (gitdir / "info" / "exclude").write_bytes(exclude_rules(row))
    (gitdir / "index").unlink()
    git("read-tree", "HEAD^{tree}")
    return gitdir


class LayerInfo(tarfile.TarInfo):
    """Match the GNU tar long-name pseudo-entry mode used by the original builder."""

    def create_gnu_header(self, info, encoding, errors):
        name = info["name"].encode(encoding, errors)
        if len(name) <= 100:
            return super().create_gnu_header(info, encoding, errors)
        extra = tarfile.TarInfo("././@LongLink")
        extra.mode = 0o644
        extra.type = tarfile.GNUTYPE_LONGNAME
        extra.size = len(name) + 1
        raw = extra.tobuf(tarfile.GNU_FORMAT, encoding, errors)
        raw += name + b"\0" * (512 - len(name) % 512)
        # The real filename comes from the preceding pseudo-entry.
        first = name[:100].decode(encoding, errors)
        return raw + super().create_gnu_header(dict(info, name=first), encoding, errors)


def build_layer(recipe, extension, payload, out, work, row):
    verify(recipe["task"] == row["release_id"], "Wrong task contract")
    root = work / "checkout"
    root.mkdir()
    contents = {}
    for entry in recipe["entries"]:
        if "sha256" not in entry or "git" in entry:
            continue
        if entry.get("external"):
            buf = payload[entry["name"]]
        else:
            buf = local_file(extension, "parts/" + entry["sha256"]).read_bytes()
        verify(
            sha(buf) == entry["sha256"] and len(buf) == entry["size"],
            "Wrong component " + entry["path"],
        )
        contents[entry["path"]] = buf
        if recipe["kind"] == "task":
            rel = Path(entry["name"]).relative_to("public")
            verify(
                not rel.is_absolute() and ".." not in rel.parts and ".git" not in rel.parts,
                "Invalid baseline file",
            )
            path = root / rel
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(buf)
            path.chmod(entry["mode"])
    if recipe["kind"] == "task":
        gitdir = baseline(root, row)
        for entry in recipe["entries"]:
            if "git" in entry:
                try:
                    contents[entry["path"]] = local_file(gitdir, entry["git"]).read_bytes()
                except ValueError as exc:
                    raise ValueError(
                        f"Task {recipe['task']} has a different Git baseline. "
                        "Use the documented Git, zlib and host versions."
                    ) from exc

    raw = work / "layer.tar"
    with tarfile.open(raw, "w", format=tarfile.GNU_FORMAT) as tar:
        for entry in recipe["entries"]:
            name = entry["path"]
            info = LayerInfo(name)
            info.mtime = 1735689600
            info.mode = entry["mode"]
            info.uid = info.gid = entry["uid"]
            if "size" in entry:
                data = contents[name]
                verify(sha(data) == entry["sha256"], "Non-reproducible layer file " + name)
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type = tarfile.DIRTYPE
                tar.addfile(info)
    out.parent.mkdir(parents=True, exist_ok=True)
    with raw.open("rb") as f, out.open("xb") as encoded:
        subprocess.run(
            ["pigz", "-n", "-4", "-p", "2"], stdin=f, stdout=encoded, check=True, timeout=240
        )
    verify(digest(out) == recipe["sha256"], "Layer differs from pinned image " + recipe["task"])


def extended(bundle, args):
    """Read digest-checked catalogue entries without fetching any material."""
    verify(
        bundle.meta["layout"].startswith("review-"),
        "Use review-97 for additional tasks and the matching local-inputs extension for local assembly",
    )
    ext = getattr(args, "extension", None) or bundle.root.parent / "local-inputs"
    verify(
        ext.is_dir() and not ext.is_symlink(),
        "Supply --extension PATH to the matching local-inputs directory",
    )
    ext = ext.resolve(strict=True)
    recipe = load_recipe(ext)
    verify(digest(bundle.root / "release.json") == recipe["base"], "Wrong base layout")
    top = ext / "overlay"
    verify(
        not top.is_symlink() and digest(local_file(top, "release.json")) == recipe["target"],
        "Wrong extension metadata",
    )
    cache = (
        getattr(args, "cache_dir", None)
        or Path.home() / ".cache/swe-bench-science" / bundle.meta["version"]
    )
    verify(not cache.is_symlink() and (not cache.exists() or cache.is_dir()), "Invalid cache path")
    cache = cache.resolve()
    for root in (ext, bundle.root):
        verify(
            not cache.is_relative_to(root) and not root.is_relative_to(cache),
            "Keep the cache separate from the bundle and extension",
        )
    view = Release(top, base=bundle, cache=cache / "oci")
    verify(
        view.meta["layout"] == "internal-119"
        and set(view.rows) - set(bundle.rows) == set(recipe["sources"]["tasks"])
        and all(view.rows[t] == r for t, r in bundle.rows.items()),
        "Mismatched extension",
    )
    return view


def select_for_run(bundle, args):
    """Gate the whole selection before touching the extension, cache, Docker or network."""
    from prepare_policy import confirm, explicit_only, task_ids
    from release_bundle import selection

    explicit_only(args)
    if args.tasks is None:
        ids = selection(None, bundle.rows, restricted=args.allow_restricted_licenses)
        # New authorization-only entries must never be selected implicitly.
        required = {t for t, r in policy()["tasks"].items() if r["requires_authorization"]}
        ids = [t for t in ids if t not in required]
        verify(ids, "No eligible tasks. Review the material records and select a task explicitly.")
        if args.cmd == "prepare" and len(ids) < 119:
            print(
                f"INFO  Preparing {len(ids)} tasks. Use list to review available tasks and "
                "select additional IDs explicitly with --tasks.",
                file=sys.stderr,
            )
        return bundle, ids
    ids = task_ids(args.tasks)
    confirm(args, ids)
    if any(t not in bundle.rows for t in ids):
        if bundle.meta["layout"].startswith("default-"):
            local = any(policy()["tasks"].get(t, {}).get("local_assembly") for t in ids)
            layout = "review-97 and its matching local-inputs extension" if local else "review-97"
            raise ValueError(f"Selected tasks are missing from this layout. Use {layout}.")
        bundle = extended(bundle, args)
    # For a selected ID, confirm() checked the independent category-specific permission.
    return bundle, selection(args.tasks, bundle.rows, restricted=True, internal=True)


def prepare_layers(bundle, ids, args):
    """Create only missing layers for the selected tasks, keeping release files read-only."""
    if bundle.base is None:
        return
    ext = bundle.root.parent
    recipe = load_recipe(ext)
    cache = bundle.stores[-1].parent
    expected = [(k, v) for k, v in recipe["recipes"].items() if v["task"] in ids]
    missing = []
    for name, layer in expected:
        verify(
            name == "oci/blobs/sha256/" + layer["sha256"]
            and bundle.inventory[name] == layer["sha256"],
            "Unexpected image layer",
        )
        target = cache / name
        verify(target.resolve() == target and not target.is_symlink(), "Indirect layer path")
        if target.exists():
            verify(
                digest(local_file(cache, name)) == layer["sha256"], "Damaged cached layer " + name
            )
        else:
            missing.append((name, layer))
    if not missing:
        return
    needed = sorted({v["task"] for name, v in missing})
    verify(
        args.cmd == "prepare",
        "Missing local layers for "
        + ", ".join(needed)
        + ". Run prepare first with the same bundle, selection and cache.",
    )
    verify(
        shutil.which("pigz") and shutil.which("git"),
        "Local assembly requires Git and pigz (verified with Git 2.43 and pigz 2.8)",
    )
    sources = args.sources
    if sources is not None:
        verify(
            sources.is_dir() and not sources.is_symlink(), "Expected a local --sources directory"
        )
        sources = sources.resolve(strict=True)
        verify(
            not sources.is_relative_to(cache) and not cache.is_relative_to(sources),
            "Keep --sources and --cache-dir separate",
        )
    else:
        sources = cache / "originals"
        verify(not sources.is_symlink(), "Unexpected sources link")
        cache.mkdir(parents=True, mode=0o700, exist_ok=True)
        sources.mkdir(mode=0o700, exist_ok=True)
        acquire(recipe["sources"], needed, sources)
    data = {
        t: {k: source_file(sources, v) for k, v in recipe["sources"]["tasks"][t].items()}
        for t in needed
    }
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache, prefix=".build-") as tmp:
        w = Path(tmp)
        for name, layer in missing:
            with tempfile.TemporaryDirectory(dir=w) as work:
                build_layer(
                    layer,
                    ext,
                    data[layer["task"]],
                    w / name,
                    Path(work),
                    bundle.rows[layer["task"]],
                )
            print("INFO  Verified", layer["task"], layer["kind"], layer["sha256"], file=sys.stderr)
        for name, layer in missing:
            final = cache / name
            final.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(w / name, final)
            except FileExistsError:
                verify(
                    digest(local_file(cache, name)) == layer["sha256"], "Conflicting cached layer"
                )


def assemble(review, extension, sources, out, link=False):
    """Use a new output tree. Linking is an opt-in for immutable local layers."""
    review = review.resolve(strict=True)
    extension = extension.resolve(strict=True)
    sources = sources.resolve(strict=True)
    out = out.resolve()
    verify(
        not out.exists() and all(not out.is_relative_to(p) for p in (review, extension, sources)),
        "Choose a new output path outside the input trees",
    )
    recipe = load_recipe(extension)
    base = Release(review)
    verify(
        base.meta["layout"].startswith("review-")
        and digest(review / "release.json") == recipe["base"],
        "Use the matching review bundle",
    )
    data = {
        t: {k: source_file(sources, v) for k, v in rows.items()}
        for t, rows in recipe["sources"]["tasks"].items()
    }
    print("Checked local sources", recipe["counts"]["local_files"], flush=True)
    out.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=out.parent, prefix=".assemble-") as work:
        w = Path(work)
        root = w / "result"
        for name in [
            *base.inventory,
            "release.json",
            "SHA256SUMS",
            *(
                k
                for k in recipe["overlay"]
                if k not in base.inventory and k not in ("SHA256SUMS", "release.json")
            ),
        ]:
            if name in recipe["overlay"]:
                f = local_file(extension, "overlay/" + name)
                verify(digest(f) == recipe["overlay"][name], "Overlay mismatch for " + name)
            else:
                f = local_file(review, name)
            target = root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            if link and name.startswith("oci/blobs/sha256/"):
                os.link(f, target)
            else:
                shutil.copyfile(f, target)
        result = Release(root)
        for name, layer in recipe["recipes"].items():
            with tempfile.TemporaryDirectory(dir=w) as tmp:
                build_layer(
                    layer,
                    extension,
                    data[layer["task"]],
                    root / name,
                    Path(tmp),
                    result.rows[layer["task"]],
                )
            print("Built", layer["task"], layer["kind"], layer["sha256"], flush=True)
        verify(digest(root / "release.json") == recipe["target"], "Wrong result manifest")
        expected = result.check()
        verify(
            result.meta["layout"] == "internal-119" and len(expected) == 238, "Incomplete image set"
        )
        verify(not out.exists(), "Output is no longer free")
        root.rename(out)
        return {
            "layout": result.meta["layout"],
            "images": len(expected),
            "index_sha256": result.meta["index_sha256"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--extension", required=True, type=Path)
    parser.add_argument("--list-sources", action="store_true")
    parser.add_argument("--review-bundle", type=Path)
    parser.add_argument(
        "--sources",
        type=Path,
        help="Local input root. One subdirectory per pinned upstream archive",
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--link-immutable-blobs",
        action="store_true",
        help="Share read-only blobs on the same filesystem",
    )
    add_options(parser)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.list_sources:
            print(
                json.dumps(
                    load_recipe(args.extension)["sources"]["archives"], indent=2, sort_keys=True
                )
            )
            return
        if not all([args.review_bundle, args.sources, args.out]):
            parser.error("Provide --review-bundle, --sources and --out to build a private layout")
        inform(
            list(load_recipe(args.extension)["sources"]["tasks"]),
            authorized=args.authorized,
            restricted=args.allow_restricted_licenses,
        )
        output = assemble(
            args.review_bundle, args.extension, args.sources, args.out, args.link_immutable_blobs
        )
        print(json.dumps(output, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
