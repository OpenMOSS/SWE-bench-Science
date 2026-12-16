"""Host-side release contract tests. No Docker or external credentials needed."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(BASE / "scripts"), *sys.path]):
    import agent_clients
    import assemble_local
    import check_submission
    import export_submission
    import prepare_inputs
    import prepare_policy
    import release_licenses
    from importoci import validated_blob
    from release_bundle import Release, selection
    from release_provider import environment, profile
    from release_results import (
        agent_event,
        checked_report,
        task_digest,
        validate_trial,
    )
    from replay_patch import read_patch
    from science_release import cli, usage, verify_harbor_exit


def load_grader():
    # Keep the old preview's portable_patch module out of this import.
    spec = importlib.util.spec_from_file_location(
        "release_grader", BASE / "templates/harbor_release/grade.py"
    )
    mod = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules), patch.object(sys, "path", list(sys.path)):
        sys.modules.pop("portable_patch", None)
        spec.loader.exec_module(mod)
    return mod


GRADE = load_grader() if sys.platform.startswith("linux") else None


def sha(data=b""):
    return hashlib.sha256(data).hexdigest()


def save(root, name, value):
    dest = root / name
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())
    return dest


class Scratch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)


class Clients(Scratch):
    def test_client_entry_points(self):
        self.assertEqual(agent_clients.VERSIONS, {"claude": "2.1.221", "codex": "0.144.5"})
        for name in agent_clients.VERSIONS:
            args = cli().parse_args(["run", "--bundle", "b", "--out", "o", "--agent", name])
            self.assertEqual(args.agent, name)
        fake = save(self.root, "codex", b"placeholder")
        fake.chmod(0o755)
        with self.assertRaises(ValueError):
            agent_clients.validate_client("codex", fake)

    def test_messages(self):
        key = "unit-test-value"
        source = dict(
            MODEL="deepseek-v4-flash-0731",
            CLAUDE_API_KEY=key,
            CLAUDE_CODE_VERSION="2.1.221",
            AGENT="claude",
            CLAUDE_PROVIDER_MODE="anthropic",
            CLAUDE_BASE_URL="https://gateway.invalid/anthropic/",
            CLAUDE_REASONING_EFFORT="max",
            CLAUDE_CODE_MAX_OUTPUT_TOKENS="65536",
            OPENAI_API_KEY="unrelated",
        )
        client = profile("claude", environ=source)
        args = client.arguments()
        self.assertIn("claude-code", args)
        self.assertIn("CLAUDE_CODE_SIMPLE=1", args)
        self.assertIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS=65536", args)
        self.assertEqual(
            client.claude_env, {"CLAUDE_CODE_SIMPLE": "1", "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "65536"}
        )
        self.assertIn("anthropic/deepseek-v4-flash-0731", args)
        self.assertIn("https://gateway.invalid/anthropic", args)
        self.assertIn("max", args)
        self.assertNotIn(key, repr(client) + repr(args) + repr(client.client_settings))
        env = environment(self.root, client)
        self.assertEqual(env["ANTHROPIC_API_KEY"], key)
        self.assertEqual(env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"], "65536")
        self.assertNotIn("OPENAI_API_KEY", env)
        self.assertNotIn("CLAUDE_CODE_AUTO_COMPACT_WINDOW", env)

    def test_explicit_claude_window(self):
        env = dict(CLAUDE_API_KEY="fake", MODEL="example")
        key = "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
        default = profile("claude", environ=env)
        self.assertNotIn(key, default.claude_env)
        self.assertNotIn("auto_compact_window", default.client_settings)
        custom = profile("claude", environ=env | {key: "190000"})
        self.assertIn(key + "=190000", custom.arguments())
        self.assertEqual(custom.client_settings["auto_compact_window"], 190000)
        for value in ("100k", "90000", "0", "-100000"):
            with self.assertRaises(ValueError):
                profile("claude", environ=env | {key: value})

    def test_explicit_auth_and_endpoint(self):
        env = dict(CLAUDE_AUTH_TOKEN="fake", MODEL="example")
        p = profile("claude", environ=env)
        self.assertEqual(p.credentials, {"ANTHROPIC_AUTH_TOKEN": "fake"})
        self.assertIsNone(p.client_settings["max_output_tokens"])
        self.assertNotIn("CLAUDE_CODE_MAX_OUTPUT_TOKENS", p.claude_env)
        for diff in (
            {"CLAUDE_API_KEY": "other"},
            {"CLAUDE_PROVIDER_MODE": "chat"},
            {"CLAUDE_BASE_URL": "https://test:pwd@host.invalid"},
            {"CLAUDE_CODE_MAX_OUTPUT_TOKENS": "0"},
            {"AGENT": "codex"},
        ):
            with self.assertRaises(ValueError):
                profile("claude", environ=env | diff)
        with self.assertRaises(ValueError):
            profile("claude", environ=env, base_url="https://other.invalid")

    def test_responses(self):
        env = dict(
            AGENT="codex",
            MODEL="gpt-example",
            OPENAI_API_KEY="test-value",
            CODEX_REASONING_EFFORT="xhigh",
            CODEX_WIRE_API="responses",
        )
        p = profile("codex", environ=env)
        self.assertFalse(p.codex_config)
        self.assertEqual(p.client_settings, {"unified_exec": True})
        self.assertIn("openai/gpt-example", p.arguments())
        self.assertNotIn("test-value", repr(p) + repr(p.arguments()))
        config = {"CODEX_CONTEXT_WINDOW": "20000", "CODEX_AUTO_COMPACT_TOKEN_LIMIT": "16000"}
        p = profile("codex", environ=env | config)
        option = next(a for a in p.arguments() if a.startswith("config="))
        self.assertEqual(
            json.loads(option.split("=", 1)[1]),
            {"model_context_window": 20000, "model_auto_compact_token_limit": 16000},
        )
        for bad in (
            {"CODEX_WIRE_API": "chat"},
            {"CODEX_VERSION": "latest"},
            {"CODEX_CONTEXT_WINDOW": "16000"},
            {"CODEX_AUTO_COMPACT_TOKEN_LIMIT": "-2"},
        ):
            with self.assertRaises(ValueError):
                profile("codex", environ=env | config | bad)

    def test_self_contained_file(self):
        path = save(self.root, "model.env", b"AGENT=codex\nMODEL=gpt-example\n")
        with patch.dict(os.environ, OPENAI_API_KEY="unrelated"), self.assertRaises(ValueError):
            profile("codex", env_file=path)


class Preparation(Scratch):
    def parse(self, *extra):
        return cli().parse_args(["prepare", "--bundle", "bundle", "--out", "tasks", *extra])

    def test_confirmation_is_generic_and_does_not_replace_license_opt_in(self):
        # Simulate another upstream source acquiring the same restriction.
        cfg = prepare_policy.policy()
        self.assertTrue(cfg["tasks"]["019"]["requires_authorization"])
        cfg["tasks"]["117"] = {**cfg["tasks"]["019"], "local_assembly": False}
        cfg["tasks"]["117"]["review"] = ""
        with patch.object(prepare_policy, "policy", return_value=cfg):
            for t in ("019", "117"):
                with self.assertRaisesRegex(ValueError, "requires --authorized") as denied:
                    prepare_policy.inform([t], authorized=False, restricted=True)
                self.assertIn("This flag grants no rights", str(denied.exception))
                prepare_policy.inform([t], authorized=True, restricted=False)
            with self.assertRaisesRegex(ValueError, "requires --allow-restricted-licenses"):
                prepare_policy.inform(["019", "032"], authorized=True, restricted=False)
            prepare_policy.inform(["019", "032"], authorized=True, restricted=True)

    def test_new_permission_task_cannot_enter_a_default_batch(self):
        cfg = prepare_policy.policy()
        cfg["tasks"]["117"] = {**cfg["tasks"]["019"], "local_assembly": False, "review": ""}
        rows = {
            "001": {"restricted_license": False, "release_hold": ""},
            "117": {"restricted_license": True, "release_hold": ""},
        }
        bundle = SimpleNamespace(rows=rows)
        with (
            patch.object(prepare_policy, "policy", return_value=cfg),
            patch.object(assemble_local, "policy", return_value=cfg),
            redirect_stderr(io.StringIO()),
        ):
            args = self.parse("--allow-restricted-licenses")
            self.assertEqual(assemble_local.select_for_run(bundle, args)[1], ["001"])
            args = self.parse("--tasks", "117", "--authorized")
            self.assertEqual(assemble_local.select_for_run(bundle, args)[1], ["117"])

    def test_permission_requires_explicit_ids_and_full_option_name(self):
        args = self.parse("--authorized")
        with self.assertRaisesRegex(ValueError, "explicit --tasks"):
            assemble_local.select_for_run(None, args)
        with redirect_stderr(io.StringIO()):
            for flag in ("--auth", "--allow-restricted"):
                with self.assertRaises(SystemExit):
                    self.parse("--tasks", "019", flag)

    def test_retry_covers_whole_selection_before_any_side_effects(self):
        cmd = [
            "science_release.py",
            "prepare",
            "--bundle",
            "dir with spaces",
            "--tasks",
            "070,019,032",
            "--out",
            "destination",
        ]
        bundle = SimpleNamespace(rows={})
        with (
            patch.object(sys, "argv", cmd),
            patch.object(assemble_local, "extended") as ext,
            patch.object(prepare_inputs, "fetch") as get,
            patch.object(subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(ValueError, "requires --authorized") as denied:
                assemble_local.select_for_run(bundle, cli().parse_args())
            msg = str(denied.exception)
            self.assertIn("Task 032 requires --allow-restricted-licenses", msg)
            self.assertIn("No files downloaded", msg)
            self.assertEqual(
                shlex.split(msg.splitlines()[-1]),
                ["python", *cmd, "--authorized", "--allow-restricted-licenses"],
            )
            self.assertIn("LICENSE.txt", msg)
            ext.assert_not_called()
            get.assert_not_called()
            run.assert_not_called()

    def test_mixed_selections_require_only_pending_choices(self):
        for extra, pending in (
            ("--authorized", "--allow-restricted-licenses"),
            ("--allow-restricted-licenses", "--authorized"),
        ):
            args = self.parse("--tasks", "019,032", extra)
            fake = SimpleNamespace(rows={})
            with (
                patch.object(assemble_local, "extended") as ext,
                patch.object(
                    sys, "argv", ["science_release.py", "prepare", "--tasks", "019,032", extra]
                ),
            ):
                with self.assertRaisesRegex(ValueError, pending) as error:
                    assemble_local.select_for_run(fake, args)
                retry = shlex.split(str(error.exception).splitlines()[-1])
                self.assertEqual(retry.count(extra), 1)
                self.assertEqual(retry[-1], pending)
                self.assertNotIn("requires " + extra, str(error.exception))
                ext.assert_not_called()

    def test_distinguishes_prebuilt_and_local_tasks_on_default_layout(self):
        fake = SimpleNamespace(rows={}, meta={"layout": "default-73"})
        for t, option, local in (
            ("003", "--allow-restricted-licenses", False),
            ("019", "--authorized", True),
        ):
            with self.assertRaisesRegex(ValueError, "review-97") as error:
                assemble_local.select_for_run(fake, self.parse("--tasks", t, option))
            self.assertEqual("local-inputs" in str(error.exception), local)

    def test_run_does_not_echo_secret_arguments(self):
        args = cli().parse_args(
            ["run", "--agent", "codex", "--tasks", "019", "--bundle", "b", "--out", "o"]
        )
        with patch.object(sys, "argv", ["runner", "run", "--env-file", "private-name"]):
            with self.assertRaises(ValueError) as msg:
                prepare_policy.confirm(args, ["019"])
            self.assertNotIn("private-name", str(msg.exception))

    def test_policy_and_recipe_must_match_pins(self):
        cfg = prepare_policy.policy()
        bad = save(self.root, "substitute.json", {**cfg, "tasks": {}})
        with patch.object(prepare_policy, "POLICY", bad):
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                prepare_policy.policy()
        save(self.root, "recipe.json", {"sources": {"tasks": {}}})
        with self.assertRaisesRegex(ValueError, "Wrong recovery recipe"):
            assemble_local.load_recipe(self.root)

    @unittest.skipUnless(shutil.which("git"), "Needs Git")
    def test_only_catalogue_paths_are_visible_to_git(self):
        raw = (BASE / ".gitignore").read_bytes()
        if (BASE / "scripts/package_harbor.py").is_file():
            with patch.object(sys, "path", [str(BASE / "scripts"), *sys.path]):
                from package_harbor import catalogue_ignore
            raw = catalogue_ignore(raw)
        repo = self.root / "checkout"
        repo.mkdir()
        (repo / ".gitignore").write_bytes(raw)
        public = [
            "instruction.md",
            "task.toml",
            "metadata.json",
            "tests/docker-compose.yaml",
            "environment/docker-compose.yaml",
            "environment/public/MATERIALS.json",
            "environment/public/MATERIALS_LICENSES.md",
            "environment/public/fixtures/PROVENANCE.md",
        ]
        secret = [
            "model.patch",
            "solution/main.py",
            "tests/private_tests/test_a.py",
            "environment/public/source/main.py",
            "environment/public/paper.pdf",
            "environment/public/fixtures/data.txt",
            "tests/grader.py",
        ]
        prefix = "tasks/task_019/"
        visible = [prefix + x for x in public]
        hidden = [prefix + x for x in secret] + [
            "tasks/staging/metadata.json",
            "local-sources/source.py",
            "local-inputs/parts/blob",
            "internal-119/oci/index.json",
            "review-97.tar",
        ]
        for path in visible + hidden:
            save(repo, path, b"fixture")
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

        def git(*args):
            return subprocess.check_output(
                ["git", *args], cwd=repo, env=env, stderr=subprocess.STDOUT
            )

        git("init", "--quiet", "--template=")
        git("add", "--all")
        self.assertEqual(set(git("ls-files").decode().splitlines()), {".gitignore", *visible})

    def test_material_index_reconciles_each_notice_and_policy(self):
        raw = (BASE / "manifests/harbor-materials.jsonl").read_bytes()
        docs = list(map(json.loads, raw.splitlines()))
        rows = {doc["task_id"]: release_licenses.summary(doc) for doc in docs}
        self.assertEqual(list(rows), [f"{n:03}" for n in range(1, 120)])
        self.assertEqual(raw, b"".join(release_licenses.canonical(doc) for doc in docs))
        config = prepare_policy.policy()
        prepare_policy.validate_policy(rows, config["version"])
        self.assertEqual(
            {t for t, x in rows.items() if x["release_hold"]},
            {t for t, x in config["tasks"].items() if x["local_assembly"]},
        )
        for doc in docs:
            row = dict(rows[doc["task_id"]], release_id=doc["task_id"])
            docs_by_path = {
                "tasks/task_" + doc["task_id"] + "/environment/public/" + name: payload
                for name, payload in release_licenses.files(doc).items()
            }
            self.assertEqual(release_licenses.check(row, docs_by_path.__getitem__), doc)
        rows["019"]["restricted_license"] = False
        with self.assertRaisesRegex(ValueError, "Policy mismatch"):
            prepare_policy.validate_policy(rows, config["version"])

    def test_origin_and_redirect(self):
        self.assertEqual(
            prepare_inputs.upstream({"url": prepare_inputs.OPENMM_PAPER}, ""),
            prepare_inputs.OPENMM_PAPER,
        )
        pinned = {"repo": "owner/example", "revision": "f" * 40}
        self.assertTrue(
            prepare_inputs.upstream(pinned, "file name.txt").endswith("/file%20name.txt")
        )
        for url in (
            "http://arxiv.org/a",
            "https://example.invalid/a",
            "https://arxiv.org/../a",
            "https://arxiv.org/a?extra=1",
            prepare_inputs.OPENMM_PAPER + "&extra=1",
        ):
            with self.assertRaises(ValueError):
                prepare_inputs.upstream({"url": url}, "")
        with self.assertRaises(ValueError):
            prepare_inputs.upstream({**pinned, "revision": "main"}, "readme")
        with self.assertRaises(ValueError):
            prepare_inputs.upstream(pinned, "../readme")
        with self.assertRaisesRegex(ValueError, "Upstream link changed"):
            prepare_inputs.ExactOrigin().redirect_request(
                None, None, 302, "", {}, "https://arxiv.org/new"
            )

    def test_wcs_exact_origin_and_network_fallback(self):
        info = {"input_size": 3, "input_sha256": sha(b"pdf")}
        with patch.object(prepare_inputs, "_fetch_exact", return_value=b"pdf") as get:
            self.assertEqual(prepare_inputs.fetch(prepare_inputs.WCS_NRAO, info, "paper"), b"pdf")
            get.assert_called_once_with(prepare_inputs.WCS_ATNF, info, "paper", attempts=1)
        with patch.object(prepare_inputs, "_fetch_exact", side_effect=[
            prepare_inputs.DownloadUnavailable("timeout"), b"pdf"
        ]) as get:
            self.assertEqual(prepare_inputs.fetch(prepare_inputs.WCS_NRAO, info, "paper"), b"pdf")
            self.assertEqual(get.call_count, 2)
            get.assert_called_with(prepare_inputs.WCS_NRAO, info, "paper")
        with patch.object(prepare_inputs, "_fetch_exact", return_value=b"pdf") as get:
            prepare_inputs.fetch(prepare_inputs.OPENMM_PAPER, info, "other")
            get.assert_called_once_with(prepare_inputs.OPENMM_PAPER, info, "other")

    def test_wcs_does_not_retry_changed_bytes_or_redirects(self):
        info = {"input_size": 3, "input_sha256": sha(b"pdf")}
        with patch.object(prepare_inputs, "build_opener") as factory:
            get = factory.return_value.open
            response = get.return_value.__enter__.return_value
            response.status = 200
            response.geturl.return_value = prepare_inputs.WCS_ATNF
            response.read.return_value = b"bad"
            with self.assertRaisesRegex(ValueError, "Wrong input size or SHA-256"):
                prepare_inputs.fetch(prepare_inputs.WCS_NRAO, info, "paper")
            self.assertEqual(get.call_count, 1)
            response.geturl.return_value = "https://example.org/changed"
            with self.assertRaisesRegex(ValueError, "Unexpected response"):
                prepare_inputs.fetch(prepare_inputs.WCS_NRAO, info, "paper")
            self.assertEqual(get.call_count, 2)

    def test_authorized_downloads_are_scoped_and_cached(self):
        # Artificial identifiers and content. No network access or user authorization.
        seed = b"a  \n b\n\n"
        transformed = b"a\n b\n"
        info = dict(
            archive="fixture",
            relative="test/a",
            input_size=len(seed),
            input_sha256=sha(seed),
            git_blob=hashlib.sha1(b"blob " + str(len(seed)).encode() + b"\x00" + seed).hexdigest(),
            normalize_whitespace=True,
            size=len(transformed),
            sha256=sha(transformed),
        )
        spec = {
            "archives": {"fixture": {"repo": "sample/fixture", "revision": "1" * 40}},
            "tasks": {"014": {"a": info, "b": info}, "021": {"c": {**info, "relative": "other"}}},
        }
        with (
            patch.object(prepare_inputs, "fetch", return_value=seed) as request,
            redirect_stderr(io.StringIO()),
        ):
            prepare_inputs.acquire(spec, ["014"], self.root)
            prepare_inputs.acquire(spec, ["014"], self.root)
            request.assert_called_once()
            self.assertFalse((self.root / "fixture/other").exists())
            self.assertEqual(prepare_inputs.source_file(self.root, info), transformed)
            (self.root / "fixture/test/a").write_bytes(b"b" + seed[1:])
            with self.assertRaisesRegex(ValueError, "Wrong input"):
                prepare_inputs.acquire(spec, ["014"], self.root)
            request.assert_called_once()

    def test_pinned_edits_and_pdf_sources_are_checked_first(self):
        self.assertEqual(prepare_inputs.transform(b"abcd", [[1, 3, [[2, 2], "x"]]]), b"acdxd")
        for changes in ([[2, 4, []], [1, 2, []]], [[0, 1, [[3, 3]]]]):
            with self.assertRaises(ValueError):
                prepare_inputs.transform(b"abcd", changes)
        raw = b"source"
        save(self.root, "a/p.pdf", raw)
        info = dict(
            archive="a",
            relative="p.pdf",
            input_sha256=sha(raw),
            input_size=len(raw),
            extraction="pypdf-pages",
            sha256=sha(b"good"),
            size=4,
        )
        side = save(self.root, "a/p.txt", b"good")
        with patch.object(prepare_inputs, "report") as extract:
            self.assertEqual(prepare_inputs.source_file(self.root, info), b"good")
            side.write_bytes(b"nope")
            with self.assertRaises(ValueError):
                prepare_inputs.source_file(self.root, info)
            side.unlink()
            with self.assertRaisesRegex(ValueError, "Wrong input"):
                prepare_inputs.source_file(self.root, {**info, "input_sha256": sha(b"x")})
            extract.assert_not_called()

    def test_source_links_and_cache_links_are_rejected(self):
        inp = save(self.root, "other/input", b"fixture")
        try:
            (self.root / "linked").symlink_to(inp.parent, target_is_directory=True)
        except OSError:
            self.skipTest("Host lacks symlink permissions")
        with self.assertRaises(ValueError):
            prepare_inputs.local_file(self.root, "linked/input")
        spec = {"tasks": {"001": {"a": {"archive": "linked", "relative": "missing"}}}}
        with patch.object(prepare_inputs, "fetch") as request, redirect_stderr(io.StringIO()):
            with self.assertRaises(ValueError):
                prepare_inputs.acquire(spec, ["001"], self.root)
            request.assert_not_called()

    def test_check_and_run_never_fetch_missing_layers(self):
        ext = self.root / "extension"
        dest = self.root / "cache"
        key = sha(b"layer")
        name = "oci/blobs/sha256/" + key
        bundle = SimpleNamespace(
            base=True, root=ext / "overlay", stores=[dest / "oci"], inventory={name: key}
        )
        recipe = {"recipes": {name: {"task": "001", "sha256": key}}}
        with (
            patch.object(assemble_local, "load_recipe", return_value=recipe),
            patch.object(assemble_local, "acquire") as download,
        ):
            for mode in ("check", "run", "preload", "regrade", "replay"):
                with self.assertRaisesRegex(ValueError, "Run prepare first"):
                    assemble_local.prepare_layers(bundle, ["001"], SimpleNamespace(cmd=mode))
            self.assertFalse(dest.exists())
            bad = save(dest, name, b"other")
            with self.assertRaisesRegex(ValueError, "Damaged cached layer"):
                assemble_local.prepare_layers(bundle, ["001"], SimpleNamespace(cmd="prepare"))
            bad.write_bytes(b"layer")
            assemble_local.prepare_layers(bundle, ["001"], SimpleNamespace(cmd="prepare"))
            download.assert_not_called()

    def test_generated_artifacts_and_long_names(self):
        row = {"generated": ["source/a.c"], "source_build": "python_setup"}
        lines = assemble_local.exclude_rules(row).decode().splitlines()
        self.assertEqual(lines[0], "/source/a.c")
        self.assertIn("/source/**/*.so", lines)
        self.assertIn("/source/build/", lines)
        self.assertEqual(assemble_local.exclude_rules({"generated": [], "source_build": ""}), b"")
        # GNU tar records long names using a 0644 pseudo-entry.
        name = "a/" + "b" * 510
        info = assemble_local.LayerInfo(name)
        raw = info.tobuf(tarfile.GNU_FORMAT, "utf-8", "surrogateescape")
        self.assertEqual(raw[156:157], tarfile.GNUTYPE_LONGNAME)
        self.assertEqual(int(raw[100:107], 8), 0o644)
        self.assertEqual(raw[512:1025], name.encode() + b"\0")

    @unittest.skipUnless(sys.platform.startswith("linux") and shutil.which("git"), "Linux and Git")
    def test_deterministic_git_baseline(self):
        row = {"generated": ["source/gen.c"], "source_build": True}
        objects = []
        for n in range(2):
            folder = self.root / str(n)
            for i in range(28):
                save(folder, f"source/f{i}.txt", b"example" * 600 + str(i).encode())
            gitdir = assemble_local.baseline(folder, row)
            self.assertEqual(
                (gitdir / "info/exclude").read_bytes(), assemble_local.exclude_rules(row)
            )
            objects.append(
                {
                    p.relative_to(gitdir): sha(p.read_bytes())
                    for p in gitdir.rglob("*")
                    if p.is_file()
                }
            )
        self.assertEqual(objects[0], objects[1])


class Inputs(Scratch):
    def test_permissions_are_independent(self):
        rows = {
            t: {"release_hold": h, "restricted_license": r}
            for t, h, r in [
                ("001", "", False),
                ("002", "", True),
                ("003", "review", True),
                ("004", "", False),
            ]
        }
        self.assertEqual(selection(None, rows), ["001", "004"])
        self.assertEqual(selection("task_001-2,4", rows, restricted=True), ["001", "002", "004"])
        for query in ("", "1,1", "1-2,2", "4-3", "0", "120", "2", "5", "003"):
            with self.assertRaises(ValueError):
                selection(query, rows)
        for options in ({"restricted": True}, {"internal": True}):
            with self.assertRaises(ValueError):
                selection("003", rows, **options)
        self.assertEqual(selection("003", rows, internal=True, restricted=True), ["003"])

    def test_release_pin_and_blob_hash(self):
        save(self.root, "release.json", {"version": "local"})
        with self.assertRaises(ValueError):
            Release(self.root)
        key = sha(b"old")
        f = save(self.root, "blobs/sha256/" + key, b"old")
        desc = {"digest": "sha256:" + key, "size": 3}
        self.assertEqual(validated_blob(self.root, desc), f)
        f.write_bytes(b"new")
        with self.assertRaises(ValueError):
            validated_blob(self.root, desc)

    def test_reconstruction_only_accepts_original(self):
        data = b"a\nb\nc\n"
        f = save(self.root, "fixture/a.txt", data)
        target = b"a\nNEW\nc\n"
        info = {
            "archive": "fixture",
            "relative": "a.txt",
            "git_blob": hashlib.sha1(b"blob 6\x00" + data).hexdigest(),
            "size": len(target),
            "sha256": sha(target),
            "adjustments": [[2, 4, ["NEW\n"]]],
        }
        self.assertEqual(assemble_local.source_file(self.root, info), target)
        f.write_bytes(b"x\nb\nc\n")
        with self.assertRaises(ValueError):
            assemble_local.source_file(self.root, info)
        with self.assertRaises(ValueError):
            assemble_local.local_file(self.root, "../a.txt")

    def test_submission_flags_and_hash(self):
        row = dict(
            task_id="032",
            status="agent_time_limit",
            pass_at_1="1",
            patch_bytes="2",
            patch_sha256=sha(b"ab"),
            private_total="6",
            private_passed="6",
            public_total="1",
            public_passed="1",
            public_reproduction_pass="1",
        )
        ref = {"032": dict(release_id="032", expected_count=21)}
        patch = save(self.root, "task_032/model.patch", b"ab")
        self.assertEqual(read_patch(patch, row["patch_sha256"])[0], b"ab")
        with self.assertRaises(ValueError):
            read_patch(patch, sha(b"cd"))
        with self.assertRaises(ValueError):
            check_submission.audit({}, ref)
        flags = check_submission.audit({"032": row}, ref, self.root)["issues"]
        self.assertEqual(
            flags, {"review_agent_time_limit": ["032"], "different_private_inventory": ["032"]}
        )
        row.update(status="verifier_timeout", private_total="")
        self.assertIn("missing_test_counts", check_submission.audit({"032": row}, ref)["issues"])

    def test_export_refuses_invalid_batches(self):
        job = self.root / "job"
        (job / "trials").mkdir(parents=True)
        out = self.root / "packet"
        for rec in (
            [],
            [{"task_id": "001", "invalid": "Incomplete"}],
            [{"task_id": "001", "score_status": "review_required"}],
            [{"task_id": "001", "reward": 1}],
        ):
            save(job, "summary.json", rec)
            with self.assertRaises(ValueError):
                export_submission.collect(None, job)
            self.assertFalse(out.exists())

    def test_release_and_client_mismatches(self):
        row = dict(
            task_id="070",
            status="completed",
            pass_at_1="1",
            patch_bytes="0",
            patch_sha256=sha(),
            private_total="9",
            private_passed="9",
            public_total="1",
            public_passed="1",
            public_reproduction_pass="1",
        )
        release = dict(release_id="070", expected_count=9, agent_cli=agent_clients.VERSIONS)
        config = dict(
            version="v",
            score_mode="private_only",
            test_inventory_sha256=sha(),
            public_payload_sha256=sha(),
            private_suite_sha256=sha(),
            environment_image_digest="sha256:" + sha(),
            verifier_image_digest="sha256:" + sha(),
            agent_timeout_sec=7200,
            verifier_timeout_sec=1800,
            agent_network="harbor-inference-only",
            verifier_network="none",
        )
        ref = release | config
        legacy = check_submission.inspect(row, ref, None)["issues"]
        self.assertIn("missing_release_fields", legacy)
        self.assertIn("review_client_version", legacy)
        full = (
            row
            | {k: str(v) for k, v in config.items()}
            | {
                "agent": "claude",
                "agent_cli": "2.1.221",
                "model": "anthropic/example",
                "effort": "max",
                "public_return_code": "0",
                "score_status": "scored",
                "client_settings": json.dumps({"bare": True, "max_output_tokens": 65536}),
            }
        )
        self.assertFalse(check_submission.inspect(full, ref, None)["issues"])
        stale = dict(full)
        stale.pop("score_status")
        self.assertIn(
            "missing_release_fields", check_submission.inspect(stale, ref, None)["issues"]
        )
        pending = full | {"score_status": "review_required"}
        audit = check_submission.audit({"070": pending}, {"070": ref})
        self.assertEqual(audit["issues"], {"unscored_evaluation": ["070"]})
        self.assertIsNone(audit["reported_passes"])
        for key in ("review_required", "public_review", "review_reasons", "invalid"):
            report = check_submission.audit({"070": full | {key: "true"}}, {"070": ref})
            self.assertIsNone(report["reported_passes"])
            self.assertIn("unscored_evaluation", report["issues"])
        for change, flag in (
            ({"client_settings": "{}"}, "review_client_settings"),
            ({"model": ""}, "review_client_settings"),
            ({"public_return_code": "1"}, "inconsistent_public_diagnostic"),
        ):
            self.assertIn(flag, check_submission.inspect(full | change, ref, None)["issues"])
        for key in config:
            self.assertIn(
                "different_release",
                check_submission.inspect(full | {key: "incorrect"}, ref, None)["issues"],
            )
        for change, flag in (
            ({"agent_cli": "latest"}, "review_client_version"),
            ({"public_return_code": "2"}, "inconsistent_public_diagnostic"),
            ({"status": "agent_event"}, "review_agent_event"),
        ):
            self.assertIn(flag, check_submission.inspect(full | change, ref, None)["issues"])

    def test_client_profile_review(self):
        c = dict(
            agent="claude",
            model="anthropic/ds",
            effort="high",
            client_settings='{"bare":true,"max_output_tokens":null}',
        )
        d = dict(
            agent="codex", model="openai/gpt", effort="", client_settings='{"unified_exec":true}'
        )
        for good in (c, d):
            self.assertTrue(check_submission.valid_profile(good))
            for info in (
                "{}",
                "[]",
                "null",
                "bad",
                '{"unified_exec":1}',
                '{"bare":true,"max_output_tokens":false}',
            ):
                self.assertFalse(check_submission.valid_profile(good | {"client_settings": info}))
        self.assertFalse(check_submission.valid_profile(c | {"model": d["model"]}))
        self.assertFalse(
            check_submission.valid_profile(
                d
                | {
                    "client_settings": '{"unified_exec":true,"model_context_window":200,"model_auto_compact_token_limit":201}'
                }
            )
        )

    def test_explicit_profiles(self):
        for agent, model, option in [
            ("claude", "sample-claude", "CLAUDE_API_KEY"),
            ("codex", "sample-codex", "CODEX_API_KEY"),
        ]:
            source = (BASE / "profiles" / ("harbor-" + agent + ".env.example")).read_text()
            value = source.replace("\nMODEL=\n", "\nMODEL=" + model + "\n").replace(
                "\n" + option + "=\n", "\n" + option + "=unit-test\n"
            )
            file = save(self.root, agent + ".env", value.encode())
            client = profile(agent, env_file=file)
            self.assertEqual(client.agent, agent)
            self.assertTrue(client.model.endswith("/" + model))
            self.assertIsNone(client.effort)
            self.assertNotIn("unit-test", repr(client.arguments()))
            self.assertTrue(
                check_submission.valid_profile(
                    dict(
                        agent=agent,
                        model=client.model,
                        effort="",
                        client_settings=json.dumps(client.client_settings),
                    )
                )
            )

    def test_prepared_task_inventory(self):
        row = {"instruction_sha256": sha(b"sample")}
        save(self.root, "metadata.json", row)
        save(self.root, "instruction.md", b"sample")
        f = save(self.root, "task.toml", b"one")
        for path in ("environment", "tests"):
            save(self.root, path + "/docker-compose.yaml", {})
        before = task_digest(self.root, row)
        f.write_bytes(b"two")
        self.assertNotEqual(before, task_digest(self.root, row))
        save(self.root, "extra", b"unexpected")
        with self.assertRaises(ValueError):
            task_digest(self.root, row)


@unittest.skipUnless(GRADE is not None, "the verifier runs on Linux")
class Task052Assembly(Scratch):
    def setUp(self):
        super().setUp()
        self.templates = BASE / "templates" / "harbor_release"
        self.builder = self.load_tool("prepare")
        self.health = self.load_tool("verifier_health")
        self.source = (
            "def _inline_kernel_emulator(code, *args, **kwargs):\n"
            "    return None\n\n\n"
            "def test_example():\n"
            "    assert 2 * 3 == 6\n"
        )

    def load_tool(self, name):
        spec = importlib.util.spec_from_file_location(name, self.templates / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_bridge_installs_only_one_helper(self):
        bridge = (self.templates / "inline_fipy.py").read_text(encoding="utf-8")
        installed = self.builder._replace_fipy_helper(self.source, bridge)
        self.assertEqual(self.builder.checks(installed), self.builder.checks(self.source))
        self.assertTrue(installed.endswith(self.source[self.source.index("def test_example"):]))
        self.assertIn("/usr/bin/g++", installed)
        self.assertNotIn("import numpy", installed)

    def test_ambiguous_changed_or_asserting_helper_is_refused(self):
        for code in (
            "", self.source * 2, self.source.replace("code,", "unused,"),
            self.source.replace("return None", "assert False"), "@decorate\n" + self.source,
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                self.builder._replace_fipy_helper(self.source, code)

    def test_other_suites_are_passed_through_without_edits(self):
        original = self.root / "snapshot"
        original.mkdir()
        data = self.source.encode()
        (original / "test_fixture.py").write_bytes(data)
        suite = {"test_fixture.py": hashlib.sha256(data).hexdigest()}
        contract = {"task_id": "051", "suite": suite.copy()}
        out = self.root / "prepared"
        self.assertEqual(self.builder.materialize_suite(original, out, contract), out)
        self.assertEqual((out / "test_fixture.py").read_bytes(), data)
        self.assertEqual(contract, {"task_id": "051", "suite": suite})
        with self.assertRaises(ValueError):
            self.builder.materialize_suite(original, out, contract)

    def test_unknown_snapshot_is_rejected_before_writing(self):
        src = self.root / "snapshot"
        src.mkdir()
        fixture = src / "test_nonuniform_finite_volume_geometry.py"
        fixture.write_bytes(self.source.encode())
        out = self.root / "prepared"
        for digest in ("0" * 64, hashlib.sha256(fixture.read_bytes()).hexdigest()):
            contract = {"task_id": "052", "suite": {fixture.name: digest}}
            with self.assertRaises(ValueError):
                self.builder.materialize_suite(src, out, contract)
            self.assertFalse(out.exists())

    def test_compiler_preflight_propagates_a_failed_build(self):
        self.assertIn("g++", self.health.requirements("052", False))
        self.assertNotIn("g++", self.health.requirements("051", False))
        failure = subprocess.CalledProcessError(1, "compiler")
        with patch.object(self.health.subprocess, "run", side_effect=failure) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                self.health.check_inline_compiler()
        self.assertEqual(run.call_args.args[0][0], "/usr/bin/g++")
        self.assertTrue(run.call_args.kwargs["check"])

@unittest.skipUnless(GRADE, "Linux verifier")
class Verifier(Scratch):
    def test_framework_and_inputs(self):
        path = BASE / "templates/harbor_release/prepare.py"
        spec = importlib.util.spec_from_file_location("contract_builder", path)
        builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(builder)
        lock = "pytest==8.4.1\npluggy==1.6.0\n"
        self.assertEqual(builder.framework_versions(lock), {"pytest": "8.4.1", "pluggy": "1.6.0"})
        for text in ("", lock.replace("==", ">="), lock + "pytest==7.0\n", lock.splitlines()[0]):
            with self.assertRaises(ValueError):
                builder.framework_versions(text)
        public = {"source/visible": sha(b"a"), "fixtures/input": sha(b"b"), "reproduce.py": sha()}
        contract = {
            "roots": ["source/"],
            "public_sha256": sha(
                json.dumps(public, sort_keys=True, separators=(",", ":")).encode()
            ),
        }
        self.assertEqual(
            builder.protected_inventory(public, contract),
            {"fixtures/input": sha(b"b"), "reproduce.py": sha()},
        )
        with self.assertRaises(ValueError):
            builder.protected_inventory(public | {"fixtures/input": sha()}, contract)

    def test_discard_stale_results(self):
        log = self.root / "log"
        markers = {
            "reward.json",
            "reward.txt",
            "details.json",
            "error.json",
            "review.json",
            "reward.tmp",
        }
        for name in markers:
            save(log, name, b"stale")
        # A startup failure must clear every stale score before checking preconditions.
        with (
            patch.object(GRADE, "LOG", log),
            patch.object(GRADE.os, "getuid", return_value=1),
            patch.object(GRADE.os, "umask"),
        ):
            with self.assertRaisesRegex(ValueError, "controller"):
                GRADE.main()
        self.assertEqual([p.name for p in log.iterdir()], ["error.json"])
        err = json.loads((log / "error.json").read_bytes())
        self.assertEqual(err["score_status"], "invalid")
        self.assertNotIn("reward", err)

    def test_no_review_export(self):
        (self.root / "trials").mkdir()
        for item in [
            {"score_status": "review_required"},
            {"score_status": "scored", "review_required": True},
            {"score_status": "scored", "review_reasons": ["private_exception"]},
            {"score_status": "invalid"},
            {},
        ]:
            save(self.root, "summary.json", [item])
            with self.assertRaisesRegex(ValueError, "invalid or pending"):
                export_submission.collect(None, self.root)

    def test_stage_order_and_categories(self):
        ids = ["first", "second"]
        contract = {"expected_count": 2, "nodeids_sha256": sha(b"first\nsecond\n")}
        parts = [
            ["result", name, phase, "passed", False, None]
            for name in ids
            for phase in ("setup", "call", "teardown")
        ]
        events = [["collection", ids], *parts, ["exit", 0]]
        self.assertEqual(GRADE.validate(events, contract, 0)["failure_kinds"], [None, None])
        for order in ([0, 3, 1, 4, 2, 5], [3, 4, 5, 0, 1, 2]):
            with self.assertRaises(ValueError):
                GRADE.validate([events[0], *(parts[i] for i in order), events[-1]], contract, 0)
        for bad in (True, 0, [], "assertion"):
            parts[1][5] = bad
            with self.assertRaises(ValueError):
                GRADE.validate(events, contract, 0)
        parts[1][5] = None
        parts[1][3] = "failed"
        events[-1] = ["exit", 1]
        with self.assertRaises(ValueError):
            GRADE.validate(events, contract, 1)
        parts[1][5] = "exception"
        self.assertEqual(GRADE.validate(events, contract, 1)["failure_kinds"], ["exception", None])
        for code in (True, 0, 2, 3, 5, -1):
            with self.assertRaises(ValueError):
                GRADE.validate(events, contract, code)

    def test_material_inventory(self):
        work = self.root / "work"
        fixed = {"reproduce.py": sha(), "fixtures/a": sha()}
        save(work, "reproduce.py", b"")
        fixture = save(work, "fixtures/a", b"")
        save(work, "source/module.py", b"changed")
        save(work, "outputs/new", b"output")
        self.assertEqual(GRADE.verify_materials(work, fixed), {"reproduce.py", "fixtures"})
        fixture.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            GRADE.verify_materials(work, fixed)
        fixture.write_bytes(b"")
        extra = save(work, "fixtures/extra", b"")
        with self.assertRaises(ValueError):
            GRADE.verify_materials(work, fixed)
        extra.unlink()
        extra.hardlink_to(fixture)
        with self.assertRaises(ValueError):
            GRADE.verify_materials(work, fixed)
        extra.unlink()
        fixture.unlink()
        fixture.symlink_to(work / "reproduce.py")
        with self.assertRaises(ValueError):
            GRADE.verify_materials(work, fixed)

    def test_decisions(self):
        save(self.root, "reproduce.py", b"")
        spec = dict(
            expected_count=1, nodeids_sha256=sha(b"one\n"), protected={"reproduce.py": sha()}
        )
        for public in (0, 1, 2):
            for kind in (None, "assertion", "exception"):
                code = int(kind is not None)
                events = [
                    ["collection", ["one"]],
                    ["result", "one", "setup", "passed", False, None],
                    ["result", "one", "call", "failed" if code else "passed", False, kind],
                    ["result", "one", "teardown", "passed", False, None],
                    ["exit", code],
                ]
                item = GRADE.finish(
                    {"public": {"return_code": public}}, events, code, spec, self.root
                )
                self.assertEqual(item["score_status"], "scored")
                self.assertEqual(item["reward"], 1 - code)

    def test_complete_report(self):
        ids = ["test_x.py::a", "test_x.py::b"]
        contract = {"expected_count": 2, "nodeids_sha256": sha(("\n".join(ids) + "\n").encode())}
        events = [["collection", ids]]
        for node in ids:
            for phase in ("setup", "call", "teardown"):
                events.append(
                    [
                        "result",
                        node,
                        phase,
                        "failed" if node == ids[1] and phase == "call" else "passed",
                        False,
                        "assertion" if node == ids[1] and phase == "call" else None,
                    ]
                )
        events.append(["exit", 1])
        self.assertEqual(GRADE.validate(events, contract, 1)["error_mask"], "01")
        for idx, field, replacement in (
            (1, 3, "failed"),
            (3, 3, "failed"),
            (2, 3, "skipped"),
            (4, 4, True),
            (0, 1, ids[::-1]),
            (0, 1, [ids[0]] * 2),
            (-1, 1, 0),
        ):
            bad = copy.deepcopy(events)
            bad[idx][field] = replacement
            with self.assertRaises((RuntimeError, ValueError)):
                GRADE.validate(bad, contract, 1)
        for bad in ([], events[:-1], events[:2] + events[3:], events[:2] + events[1:]):
            with self.assertRaises(ValueError):
                GRADE.validate(bad, contract, 1)

    def make_checkout(self):
        self.repo = self.root / "task_001"
        for name in [
            "source/code.py",
            "source/gen.cpp",
            "source/hand.cpp",
            "source/old",
            "public/test.py",
        ]:
            save(self.repo, name, b"initial\n")

        def git(*args):
            return subprocess.check_output(["git", *args], cwd=self.repo)

        git("init", "-q")
        git("add", "-A")
        git(
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "user.name=unit",
            "commit",
            "-qm",
            "initial",
        )
        self.git = git
        self.contract = dict(
            roots=["source/"],
            tree=git("rev-parse", "HEAD^{tree}").decode().strip(),
            commit=git("rev-parse", "HEAD").decode().strip(),
            task_id="001",
            generated=["source/gen.cpp"],
            source_build=True,
            build_directories=[],
        )

    def apply_changes(self):
        self.git("add", "-A")
        submitted = save(
            self.root, "artifacts/model.patch", self.git("diff", "--binary", "--cached", "HEAD")
        )
        base = self.root / "work"
        base.mkdir()
        with patch.object(GRADE, "PATCH", submitted):
            return GRADE.checkout(self.repo, self.contract, base)

    def test_keep_source_and_removals_exclude_generated_files(self):
        self.make_checkout()
        for name in ["code.py", "gen.cpp", "hand.cpp", "new.cpp", "lib.so", "build/output"]:
            save(self.repo, "source/" + name, b"updated\n")
        (self.repo / "source/old").unlink()
        work, info = self.apply_changes()
        self.assertEqual(
            info["changed_files"],
            ["source/code.py", "source/hand.cpp", "source/new.cpp", "source/old"],
        )
        self.assertEqual((work / "source/hand.cpp").read_bytes(), b"updated\n")
        for name in ["gen.cpp", "build/output", "lib.so", "old"]:
            self.assertFalse((work / "source" / name).exists())

    def test_protected_file(self):
        self.make_checkout()
        save(self.repo, "public/test.py", b"changed\n")
        with self.assertRaisesRegex(ValueError, "protected"):
            self.apply_changes()

    def test_only_build_outputs(self):
        self.make_checkout()
        save(self.repo, "source/gen.cpp", b"regenerated\n")
        with self.assertRaisesRegex(ValueError, "source edits"):
            self.apply_changes()


class Reports(Scratch):
    def setUp(self):
        super().setUp()
        self.inventory = sha(b"a\nb\n")
        self.row = dict(
            release_id="070",
            tree="a" * 40,
            version="0.2.0",
            private_suite_sha256=sha(b"suite"),
            public_payload_sha256=sha(b"public"),
            report_profile="isolated-pytest",
            verifier_image_digest="sha256:" + sha(b"verifier"),
            score_mode="private_only",
            agent_cli=agent_clients.VERSIONS,
            expected_count=2,
            test_inventory_sha256=self.inventory,
        )
        self.report = dict(
            task_id="070",
            score_mode="private_only",
            baseline_tree="a" * 40,
            candidate_tree="b" * 40,
            version=self.row["version"],
            report_profile="isolated-pytest",
            private_sha256=sha(b"suite"),
            public_sha256=sha(b"public"),
            patch_sha256=sha(),
            reward=1,
            score_status="scored",
            private=dict(
                failure_kinds=[None, None],
                nodeids=["a", "b"],
                nodeids_sha256=self.inventory,
                outcomes=["passed", "passed"],
                passed=2,
                failed=0,
                collected=2,
                return_code=0,
                error_mask="00",
            ),
            public=dict(return_code=0, passed=1, collected=1),
        )

    def test_public_only_diagnostic(self):
        for rc in (1, 2):
            self.report["public"].update(passed=0, return_code=rc)
            self.assertEqual(checked_report(self.report, {"reward": 1}, self.row), 1)
        with self.assertRaises(ValueError):
            checked_report(self.report | {"score_status": "review_required"}, {"reward": 1}, self.row)

    @unittest.skipUnless(GRADE, "Linux verifier")
    def test_stopped_candidate_is_zero_without_fake_failures(self):
        config = dict(expected_count=2, nodeids_sha256=self.inventory)
        for phase, code in (("build", 1), ("submission", None), ("private", -9), ("private", 124)):
            record = copy.deepcopy(self.report)
            if phase != "private":
                record.pop("public")
            if phase == "submission":
                record["candidate_tree"] = None
            events = [["collection", ["a", "b"]]] + [
                ["result", "a", p, "passed", False, None]
                for p in ("setup", "call", "teardown")
            ]
            GRADE.interruption(record, config, phase, code, events if phase == "private" else [])
            self.assertEqual(checked_report(record, {"reward": 0}, self.row), 0)
            self.assertEqual(record["private"]["error_mask"], "0?" if phase == "private" else "??")
            self.assertEqual(record["private"]["failed"], 0)
            with self.assertRaises(ValueError):
                checked_report(record | {"reward": 1}, {"reward": 1}, self.row)
            record["private"]["error_mask"] = "11"
            with self.assertRaises(ValueError):
                checked_report(record, {"reward": 0}, self.row)

    def test_public_error_does_not_block_export(self):
        self.report["public"].update(passed=0, return_code=2, status="runner_failure")
        root, _, _ = self.original_trial()
        self.assertEqual(validate_trial(root, self.row, "codex")["reward"], 1)

    def test_private_observations(self):
        self.report["private"].update(
            outcomes=["failed", "passed"],
            failed=1,
            passed=1,
            error_mask="10",
            return_code=1,
            failure_kinds=["assertion", None],
        )
        self.report["reward"] = 0
        self.assertEqual(checked_report(self.report, {"reward": 0}, self.row), 0)
        self.report["private"]["failure_kinds"] = ["exception", None]
        self.assertEqual(checked_report(self.report, {"reward": 0}, self.row), 0)
        for category in ([], ["assertion", "assertion"], [None, None]):
            self.report["private"]["failure_kinds"] = category
            with self.assertRaises(ValueError):
                checked_report(self.report, {"reward": 0}, self.row)

    def test_bad_rewards(self):
        for k, v in (
            ("nodeids", ["a", "a"]),
            ("nodeids", ["b", "a"]),
            ("error_mask", "10"),
            ("collected", 1),
            ("passed", 1),
            ("outcomes", ["passed", "skipped"]),
            ("return_code", 1),
        ):
            bad = copy.deepcopy(self.report)
            bad["private"][k] = v
            with self.assertRaises(ValueError):
                checked_report(bad, {"reward": 1}, self.row)
        for reward in ({"reward": True}, {"reward": 0}, {"reward": 1, "extra": 3}):
            with self.assertRaises(ValueError):
                checked_report(self.report, reward, self.row)
        with self.assertRaises(ValueError):
            checked_report(self.report, {"reward": 1}, self.row | {"expected_count": 1})

    def original_trial(self):
        info = dict(
            task_name="openmoss/swe-bench-science-070",
            reward_valid=True,
            exception_info=None,
            config={},
            verifier={"started_at": "t1", "finished_at": "t2"},
            verifier_environment_mode="separate",
            verifier_result={"rewards": {"reward": 1.0}},
            agent_info={"name": "codex", "version": agent_clients.VERSIONS["codex"]},
        )
        lock = dict(
            task=dict(
                name="task_070", version=self.row["version"], digest="sha256:" + sha(b"task")
            ),
            verifier=dict(environment_mode="separate", disable=False),
            environment={"type": "docker"},
            agent=dict(
                name="codex",
                kwargs=dict(
                    skip_install=True,
                    disable_web_search=True,
                    version=agent_clients.VERSIONS["codex"],
                ),
            ),
        )
        r = self.root
        save(r, "result.json", info)
        save(r, "lock.json", lock)
        save(r, "trial.log", b"Collect hook in service 'main' completed\n")
        save(
            r,
            "artifacts/manifest.json",
            [
                dict(
                    source="/logs/artifacts",
                    destination="artifacts/logs/artifacts",
                    type="directory",
                    status="ok",
                    service=None,
                    exclude=[],
                )
            ],
        )
        save(r, "artifacts/logs/artifacts/model.patch", b"")
        save(r, "verifier/details.json", self.report)
        save(r, "verifier/reward.json", {"reward": 1})
        return r, info, lock

    def test_refuse_conflicting_results(self):
        root, _, _ = self.original_trial()
        save(root, "verifier/review.json", {})
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            validate_trial(root, self.row, "codex")

    def test_validate_trial(self):
        r, info, lock = self.original_trial()
        self.assertEqual(validate_trial(r, self.row, "codex"), self.report)
        for kwargs in (
            dict(expected_patch=sha(b"other")),
            dict(expected_task="sha256:" + sha(b"other")),
        ):
            with self.assertRaises(ValueError):
                validate_trial(r, self.row, "codex", **kwargs)
        with self.assertRaises(ValueError):
            validate_trial(r, self.row, "claude")
        save(r, "artifacts/logs/artifacts/model.patch", b"other")
        with self.assertRaises(ValueError):
            validate_trial(r, self.row, "codex")

    def test_timeout_and_regrade(self):
        src = self.root / "a"
        dst = self.root / "b"
        event = {
            "exception_type": "AgentTimeoutError",
            "policy": dict(should_grade=True, has_valid_reward=True),
        }
        a = dict(id="a", exception_info=event, config={})
        b = dict(id="b", exception_info=event, config={"source_trial": {"trial_id": "a"}})
        save(src, "result.json", a)
        save(dst, "result.json", b)
        self.assertEqual(verify_harbor_exit(dst, src, 1), "AgentTimeoutError")
        self.assertIsNone(usage(src)["n_output_tokens"])
        self.assertIsNone(usage(src)["trajectory_sha256"])
        for change in (
            dict(exception_type="VerifierTimeoutError"),
            dict(policy_override=True),
            dict(policy={}),
        ):
            with self.assertRaises(ValueError):
                agent_event(a | {"exception_info": event | change})
        save(dst, "result.json", b | {"exception_info": None})
        with self.assertRaises(ValueError):
            verify_harbor_exit(dst, src, 1)


if __name__ == "__main__":
    unittest.main()
