# Running SWE-bench Science with Harbor

Release `0.2.0` includes scientific materials. Each task has two independent Linux images. Claude Code and Codex run as the unprivileged `solver` in the environment image. A fresh verifier starts from its own baseline and receives one file, `model.patch`. The verifier never resumes an agent session.

## Host and images

Use a dedicated Linux x86-64 machine, CPython 3.12, local rootful Docker with Compose, and a new virtual environment. The client executable must be readable at the same absolute path by the Docker daemon. Local native runs were checked with Docker 29 and the Compose plugin. The complete OCI layout contains about 12.3 GB of compressed blobs. For a full installation, we recommend at least 65 GiB of free space plus storage for trials and logs. Allow additional space for Docker's unpacked layers, trial workspaces, temporary archives and logs. Check Docker's data root as well as the current filesystem. Start with one worker.

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-harbor.txt
python -m pip check
docker version
docker compose version
docker info --format '{{.DockerRootDir}} {{.OSType}}/{{.Architecture}}'
python scripts/fetch_bundle.py
export BUNDLE="$PWD/.science-bundles/default-73"
python scripts/science_release.py check --bundle "$BUNDLE"
python scripts/science_release.py list --bundle "$BUNDLE"
python scripts/science_release.py preload --bundle "$BUNDLE" --tasks 070
```

The [release pins](../manifests/harbor-rc.json) authenticate the expected `release.json` relative to this checkout. Use trusted copies of both. A full check validates the inventory, task files, image pairs and referenced layers, including the absence of unlisted files. A check with `--tasks` examines a selection. A normal run preloads selected pairs automatically. It rejects a conflicting local tag. Use a clean daemon or a separate data root to keep other experiments intact. `preload --expand` streams expanded layers into a temporary archive for Docker installations that require them.

Task image import uses local files. Initial Python installation, client acquisition and Harbor's own Docker sidecar build may need access to their package sources. Prepare these on the target host before an air-gapped test. The [Harbor network policy](https://docs.harborframework.com/tasks/network-policies) requires compatible Docker networking and kernel support for nftables. On a host where Harbor's native controller cannot start, keep the network policy intact and move live evaluation to a compatible host. Offline patch replay still works with Docker networking disabled.

## Selection and materials

Use `list` to see each task's ID, required option, gate, licenses, redistribution status, review note and title. Read the [preparation policy](../manifests/prepare.json) and the task notice before opting in. The pinned bundles' `manifests/tasks.jsonl` records the source, task checkout, editable roots, inputs, test inventory and image digests. `science_knowledge_ablation` identifies the 91-task comparison. The supplied images use the with-materials condition throughout.

| Requested tasks | Required files | Option after checking the applicable terms |
| --- | --- | --- |
| 73 default tasks | Either prebuilt bundle | None |
| 24 additional prebuilt tasks with GPL-family components | `review-97` | `--allow-restricted-licenses` |
| 21 tasks with separate upstream files | `review-97` and `local-inputs` | Explicit IDs and `--allow-restricted-licenses` |
| Tasks marked `requires_authorization` (currently 019) | `review-97` and `local-inputs` | Explicit IDs and `--authorized` |

Omitting `--tasks` selects the 73 default tasks. On `review-97`, omitting IDs and adding `--allow-restricted-licenses` selects all 97 prebuilt tasks. Tasks assembled locally always require explicit selection. Use comma-separated IDs or ranges, such as `--tasks 001,070,072-074`. A private installation of `internal-119` follows the same selection rules.

### Prepare an additional task

After reviewing applicable terms, run `python scripts/fetch_bundle.py --layout review-97 --allow-restricted-licenses --with-local-inputs` to restore both directories side by side. If the extension lives elsewhere, add `--extension /path/to/local-inputs`. Install the Python dependencies above. Local assembly was tested on Ubuntu 24.04 x86-64 with Python 3.12.3, Git 2.43.0, pigz 2.8 and zlib 1.3. Install Git and pigz from the OS packages. For 035, install `pdftotext` from `poppler-utils` (tested with Poppler 24.02 and 25.02). PDF extraction also uses the pinned pypdf 6.10.2.

```bash
export BUNDLE="$PWD/.science-bundles/review-97"
python scripts/science_release.py list --bundle "$BUNDLE"
python scripts/release_licenses.py --task 019
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks 019 \
  --out .science-trials/inspect-019
```

The last command intentionally stops with a nonzero exit. It prints `INFO` to stderr with the applicable sources, terms and a copyable retry command. No download, output directory or Docker operation occurs when a required option is missing. This also applies to a mixed selection. The runner checks the whole request before starting any task.

If you have confirmed permission for 019, including local copies, modifications and any disclosure to your provider, repeat the last command with `--authorized`. The flag applies only to authorization-required tasks in that explicit request. It confers no rights and does not persist. A selection such as `019,032` requires both options. The following example illustrates the separate opt-in for 032 after review of its terms.

```bash
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks 032 \
  --allow-restricted-licenses --out .science-trials/inspect-032
python scripts/science_release.py check --bundle "$BUNDLE" --tasks 032
```

Only `prepare` can fetch upstream task inputs. For missing layers it obtains the selected originals over HTTPS, checks the expected sizes and digests, applies only the declared edits or text extraction and verifies the resulting layers. A changed source, unexpected redirect or digest mismatch stops preparation. The process never executes an upstream build script. `run`, `preload`, `regrade` and `replay_patch.py` require the corresponding options and reuse previously prepared layers. Regrading selects the ID recorded in the source trial. `check` and `audit` do not fetch material. Without `--tasks`, `check` validates the base bundle.

Keep the private cache at `~/.cache/swe-bench-science/<version>` or pass the same `--cache-dir DIR` on each invocation. Use separate directories for the cache, output, originals and bundles. A new output path is required on each invocation, even when the cache is reused. Never publish a cache or reconstructed images. Removing a cache does not remove copies imported into Docker.

### Prepare from local originals

Supply `--sources "$SOURCES"` to `prepare` to forbid upstream downloads. The runner expects the raw original files under `$SOURCES/<archive>/<relative path>`. In the extension's `recipe.json`, `sources.archives` identifies each upstream revision or URL. The `archive`, `relative`, `input_size` and `input_sha256` fields of `sources.tasks` specify each original. For a PDF with extracted text you may add the exact verified text file alongside the PDF with a `.txt` suffix. Both files are checked. Authorization and selection work identically with local originals and cached layers.

```bash
export EXT=/absolute/path/to/local-inputs
export SOURCES=/absolute/path/to/local-sources
python scripts/assemble_local.py --extension "$EXT" --list-sources
python scripts/science_release.py prepare --bundle "$BUNDLE" --extension "$EXT" \
  --sources "$SOURCES" --tasks 032 --allow-restricted-licenses \
  --out .science-trials/inspect-local-032
```

### Full private reconstruction

After reviewing every source and obtaining the necessary permissions for all selected uses, use `--tasks 001-119` with both options on `prepare` to prepare the full benchmark. For a standalone private copy with all 238 images, the following separate command expects all 137 original files already present. It builds 44 layers for 154 destinations and checks the resulting full OCI inventory. The command always reconstructs the complete layout, so both choices apply to all 22 local task IDs. Only add `--link-immutable-blobs` to share read-only objects on one filesystem if both layouts will remain immutable.

```bash
python scripts/assemble_local.py --extension "$EXT" --review-bundle "$BUNDLE" \
  --sources "$SOURCES" --allow-restricted-licenses --authorized \
  --out .science-bundles/full
python scripts/science_release.py check --bundle .science-bundles/full
```

## Configure the clients

```bash
umask 077
mkdir -p "$HOME/.config/swe-science"
cp -n profiles/harbor-claude.env.example "$HOME/.config/swe-science/claude.env"
cp -n profiles/harbor-codex.env.example "$HOME/.config/swe-science/codex.env"
python scripts/agent_clients.py claude
python scripts/agent_clients.py codex
```

Install only the clients you need. `--client-dir DIR` selects a different directory for installation and for `run` or `prepare`. `--archive FILE.tgz` supplies the official Linux x86-64 npm archive offline. The installer checks the archive's SHA-512 and the executable's SHA-256. The runner rechecks the binary and mounts it read-only into the environment image.

Enter a model ID and one matching credential in each private file. A profile file is self-contained. Settings from your login shell are ignored when you supply a file. Without a file, model-related settings come from the process environment. Use `--model` and `--reasoning-effort` to override the model ID and effort. Choose an effort supported by the endpoint. Omit an unset value to keep the client default.

| Client | Protocol | Key and endpoint | Client controls |
| --- | --- | --- | --- |
| `--agent claude` | Anthropic Messages | `CLAUDE_API_KEY` or `CLAUDE_AUTH_TOKEN` and `CLAUDE_BASE_URL` | `CLAUDE_REASONING_EFFORT`, `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW` |
| `--agent codex` | OpenAI Responses | `CODEX_API_KEY` and `CODEX_BASE_URL` | `CODEX_REASONING_EFFORT`, `CODEX_CONTEXT_WINDOW`, `CODEX_AUTO_COMPACT_TOKEN_LIMIT` |

Claude Code 2.1.221 uses [simple mode](https://code.claude.com/docs/en/env-vars) with Bash, Read and Edit. The example sets 65,536 output tokens for models that support this value. Omit it for the client default. The optional compaction window is at least 100,000. Set a Messages base such as `https://api.anthropic.com` or a dedicated proxy prefix. The client appends `/v1/messages`. Codex 0.144.5 uses unified execution. Its default API base is `https://api.openai.com/v1`. When specifying both limits, keep the compaction limit below the context window. The runner leaves temperature and top-p to the client and provider.

Use a dedicated inference host with scoped credentials. Harbor's installed agents receive an endpoint exception during inference. Host-level access does not constrain a gateway to one HTTP path. Keep unrelated data and tools off the allowed host. See [Harbor 0.28.0 trial policy](https://github.com/harbor-framework/harbor/blob/v0.28.0/src/harbor/trial/trial.py#L302-L362). A live provider can receive task content. Check your permission to transmit that material.

## Running and regrading

Each invocation requires a **new output directory**. The following examples use task 070. The `run` command invokes the configured provider.

```bash
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks 070 \
  --out .science-trials/inspect-070
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 070 \
  --agent claude --env-file "$HOME/.config/swe-science/claude.env" \
  --workers 1 --out .science-trials/claude-070
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 070 \
  --agent codex --env-file "$HOME/.config/swe-science/codex.env" \
  --workers 1 --out .science-trials/codex-070
```

`prepare` writes offline task directories after resolving any selected local inputs. Adding `--agent claude` or `--agent codex` writes the corresponding live Harbor configuration. It does not start a trial. To run a batch, specify the desired task IDs and a fresh directory. `--workers` limits simultaneous trials. Each task gets one trial. Keep repeated rounds in separate directories so one pass@1 result remains identifiable per task and round.

Keep the entire local job, including `summary.json`, `tasks/` and `trials/`. Each scored row identifies the trial, client settings, model, effort, digests, timings and available token counters. Missing token values mean unavailable measurements. Trial folders contain the Harbor lock, result, submitted patch, verifier report and any available trace. Keep raw trial directories private. Check the status before using the following scored-trial example.

```bash
JOB=.science-trials/claude-070
TRIAL=$(python -c 'import json,sys;print(json.load(open(sys.argv[1]))[0]["trial"])' "$JOB/summary.json")
python scripts/science_release.py audit --bundle "$BUNDLE" --source-trial "$TRIAL"
python scripts/science_release.py regrade --bundle "$BUNDLE" --source-trial "$TRIAL" \
  --out .science-trials/claude-070-regrade
```

`audit` checks a scored trial and its patch. `regrade` reruns a scored trial in a fresh verifier without a provider call and compares the complete report. Use these commands on trusted local runs. For an unscored trial or a third-party result, replay the original patch on a dedicated machine using the next section.

## Submissions and comparison

```bash
PACKET=packets/claude-070
python scripts/export_submission.py --bundle "$BUNDLE" --job "$JOB" --out "$PACKET"
python scripts/check_submission.py --bundle "$BUNDLE" --tasks 070 \
  --csv "$PACKET/per-task.csv" --patches "$PACKET/patches"
HASH=$(python -c 'import csv,sys;print(next(csv.DictReader(open(sys.argv[1])))["patch_sha256"])' "$PACKET/per-task.csv")
python scripts/replay_patch.py --bundle "$BUNDLE" --task 070 \
  --patch "$PACKET/patches/task_070/model.patch" --sha256 "$HASH" \
  --out .science-trials/independent-070
```

For jobs that include locally assembled tasks, pass `--extension "$EXT"` to both `export_submission.py` and `check_submission.py` when using `review-97`. Replay those tasks with the same extension, private cache and required option. Only complete jobs with every row marked `scored` are eligible for export. The export holds `per-task.csv`, `review.json` and a patch per task. Inspect patches for sensitive content before sharing privately. For a subset, use `--tasks` with exactly the IDs in the CSV. Without it the checker expects all IDs present in the bundle. A nonzero checker exit means the metadata needs review or is malformed. A flagged submission has no pass total. CSV consistency and a matching digest establish the submitted bytes. Independent scoring and a review of the original execution conditions remain necessary for a leaderboard decision.

`replay_patch.py` accepts one raw patch up to 128 MiB, applies it against the fixed baseline in the verifier and rechecks the result. No external task, host script or container definition is imported. A digest from a separate trusted record protects against an accidentally replaced patch. An externally supplied hash alone cannot prove provenance.

## Score status and review

The agent earns one point for a complete, verified run in which all private checks pass. A failed check earns zero, including an unexpected exception or a missing expected exception. The standalone public workflow reports a diagnostic. A private check can independently exercise that workflow.

A rejected submission, a failed candidate build or a confirmed interruption of the submitted code earns zero. The controller records the phase and exit status separately. A question mark in the private mask means the case has no confirmed outcome. These cases earn no credit and remain in the denominator. An empty patch runs the original task.

A failed dependency preflight, a damaged baseline, a failed worker setup or missing evidence without a confirmed cause invalidates the run. Keep the patch and replay exactly those bytes in a healthy isolated environment. Preserve the task version and image digests. A platform outage must not count against the solver. Resolve incomplete trials before publishing totals.

## What is isolated

The live configuration uses Harbor's `no-network` policy with a model-host exception. The verifier always has Docker `network_mode: none`. Offline preparation and patch replay require no model connection. There is no permissive fallback. No task image contains a model client credential, reference patch or solution directory. A repository owner who receives verifier images can inspect their contents. For blind evaluation, keep verifier images and the grading host under maintainer control.

Harbor collects changes against the frozen tree. Editable roots are `source/` and, for 035 and 036, `workflow/`. The collector filters known build products and preserves source edits. The verifier checks the patch and fixed inputs, probes required tools, rebuilds designated extensions and runs the public reproduction on a disposable copy. It checks protected files across these stages. The verifier loads its pinned test framework in an isolated Python interpreter with plugin autoload disabled. It validates the held-out files, ordered test IDs, setup, call, teardown, outcome counts and exit status. A missing stage, skip, unexpected xfail, collection failure or verifier timeout precludes a reward.

Tasks 001, 021, 025, 036, 046, 070, 088, 103, 115 and 116 additionally separate observations from trusted assertions using Harbor RewardKit. The remaining 109 use an unprivileged pytest worker. In those tests, Python under evaluation can share an interpreter with test code. This limits guarantees against deliberately adversarial submissions. Use a dedicated, disposable grading host with no unrelated secrets, review suspicious patches and retain evidence. Local results alone cannot certify a submission.

A solver timeout can still leave a valid, collected patch. The runner records the event separately and accepts a score only when Harbor marks it valid and all checks succeed. The submission checker flags such events for a separate review of the execution conditions.

## FiPy inline verification in 0.2.0

In task 052, the offline FiPy version calls an obsolete compiler interface. The verifier now compiles the submitted C++ kernel with the task runtime and invokes it on the actual strided arrays. The previous interface inferred the numerical operation from argument names, which could misgrade two implementations of the same operation. The 16 test identities, order, scientific assertions and tolerances stay fixed. The private suite digest changes because the binding is part of the test module.

The assembler checks the original module and ordered test inventory before installing the binding. It checks that the rest of the syntax tree is unchanged and verifies the resulting digest. A fresh, unprivileged preflight builds and loads a small independent shared library before any submitted code runs. Failure at that stage invalidates the run. The kernel itself executes only in the offline test worker.

The verifier image can be inspected by its recipient. The split between solver and verifier keeps grading files out of the solver workspace during evaluation. Reference implementations and internal review records are excluded from both images. Existing source and material distribution conditions still apply to each image pair. Compare scores within one evaluator version and retain the original identifiers with older results.

## Task construction

Researchers supplied real workflows and relevant literature. Candidate tasks drew on those workflows, upstream issues and fixes, and exploratory scenarios. Domain reviewers assessed scientific relevance. The team used model-assisted exploration and trial solutions to refine specifications and checks. Human judgments about scientific value and scope are part of construction.

For example, an exploratory task may present an observation that changes after a coordinate transformation, together with a reproduction. The agent must determine what caused the discrepancy and fix the implementation while preserving other scientific cases. The prompt can describe the symptom without naming the responsible function. See the [maintainers' discussion](https://github.com/OpenMOSS/SWE-bench-Science/issues/1).
