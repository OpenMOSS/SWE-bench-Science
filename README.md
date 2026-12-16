<div align="center">

<a href="https://swescience.github.io/"><img src="assets/og-20-domains.png" alt="SWE-bench Science: 119 tasks across 20 scientific domains" width="860"></a>

# SWE-bench Science

<p>
  <strong>Paper:</strong> <a href="https://arxiv.org/abs/2608.19799">https://arxiv.org/abs/2608.19799</a><br>
  <strong>Data:</strong> <a href="https://huggingface.co/datasets/OpenMOSS-Team/SWE-bench-Science">https://huggingface.co/datasets/OpenMOSS-Team/SWE-bench-Science</a><br>
  <strong>Leaderboard:</strong> <a href="https://swescience.github.io/">https://swescience.github.io/</a>
</p>

Can a coding agent repair scientific software while preserving units, coordinate systems, numerical invariants and physical assumptions?

<p>
  <a href="https://swescience.github.io/"><img src="https://img.shields.io/badge/Leaderboard-0f766e?style=for-the-badge&amp;logo=githubpages&amp;logoColor=white" alt="Website and leaderboard"></a>
  <a href="https://github.com/OpenMOSS/SWE-bench-Science"><img src="https://img.shields.io/badge/GitHub-181717?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="GitHub repository"></a>
  <a href="https://huggingface.co/datasets/OpenMOSS-Team/SWE-bench-Science"><img src="https://img.shields.io/badge/Dataset-ffd21e?style=for-the-badge&amp;logo=huggingface&amp;logoColor=black" alt="Hugging Face dataset"></a>
  <a href="https://hub.docker.com/r/kevinxulearning/swe-bench-science"><img src="https://img.shields.io/badge/Docker_Images-2496ed?style=for-the-badge&amp;logo=docker&amp;logoColor=white" alt="Docker images"></a>
  <a href="https://github.com/harbor-framework/harbor"><img src="https://img.shields.io/badge/Harbor_0.28.0-2563eb?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="Harbor 0.28.0"></a>
</p>

<p>
  <img src="https://img.shields.io/badge/119_tasks-2563eb?style=flat-square" alt="119 tasks">
  <img src="https://img.shields.io/badge/73_default_tasks-059669?style=flat-square" alt="73 default tasks">
  <img src="https://img.shields.io/badge/20_scientific_domains-0891b2?style=flat-square" alt="20 scientific domains">
  <img src="https://img.shields.io/badge/linux%2Famd64-7c3aed?style=flat-square&amp;logo=linux&amp;logoColor=white" alt="linux amd64">
  <img src="https://img.shields.io/badge/MIT_tooling-16a34a?style=flat-square&amp;logo=opensourceinitiative&amp;logoColor=white" alt="MIT licensed runner">
</p>

</div>

<p align="center">
  <a href="https://swescience.github.io/">
    <img src="assets/leaderboard-pass-at-1.png" alt="Pass at 1 comparison of coding agents on SWE-bench Science" width="860">
  </a>
</p>

## Release history and reproducibility

We obtained the results reported in our paper and on the original leaderboard using our internal evaluation pipeline. We subsequently released the v0.1.x public preview to help others evaluate agents and reproduce our experiments.

Version 0.2.0 improves task packaging, verifier reliability, execution isolation, and reproducibility. It retains all 119 tasks and the same [91-task ablation subset](selections/science-91.json), with targeted corrections to task materials and evaluation logic.

Historical results are preserved as originally reported. When reporting new results, please record the release version, the task IDs, and the environment and verifier image digests. See the [release notes and migration guide](RELEASE_NOTES.md) for changes since the preview.

The original preview is archived on the [GitHub v0.1.x branch](https://github.com/OpenMOSS/SWE-bench-Science/tree/v0.1.x) and the [Hugging Face v0.1.x branch](https://huggingface.co/datasets/OpenMOSS-Team/SWE-bench-Science/tree/v0.1.x). For historical runs, use the same version on both platforms.

## Start here

**Release v0.2.0**

This release uses Harbor 0.28.0 with Claude Code 2.1.221 or Codex 0.144.5. Choose **one checkout**. GitHub is the home for the runner, releases, and issues. Hugging Face provides the dataset, task browser, and a runnable snapshot of the same release. Docker Hub supplies the image layers. Public downloads work without signing in.

| Goal | Resource |
| --- | --- |
| Read the paper or view published results | [Paper](https://arxiv.org/abs/2608.19799) · [Leaderboard](https://swescience.github.io/) · [Task matrix and traces](https://swescience.github.io/task-matrix/) |
| Inspect the 119 tasks | [Browse all tasks](data/tasks.md) · [Task table](data/tasks.csv) · [Statistics](data/statistics.md) |
| Find environment and verifier images | [Docker Hub](https://hub.docker.com/r/kevinxulearning/swe-bench-science/tags) · [Digest references](data/images.csv) |
| Run a task or batch | [Quick start](#quick-start) · [Provider profiles](docs/harbor-release.md#configure-the-clients) · [Batch guide](docs/run-batch.md) |
| Understand what gets scored | [Architecture](docs/architecture.md) · [Scoring rules](docs/harbor-release.md#score-status-and-review) |
| Check materials and reproducibility | [Dataset contract](docs/dataset-contract.md) · [Provenance](manifests/release_provenance.json) · [Notices](NOTICE.md) |

The [browsable task index](data/tasks.md) links each title to the task instructions and terms, including when the hosted Dataset Viewer is unavailable.

## Why this benchmark

Scientific software can run without errors while reporting a result in the wrong units or coordinate system. Each task starts from a fixed scientific repository and a public reproduction. The agent investigates the problem, edits the allowed source files and submits a patch. A separate verifier checks the resulting scientific behavior and software requirements on a fresh baseline.

The 119 tasks span 20 broad scientific domains. The task table uses more specific field labels. The [91-task comparison](selections/science-91.json) comprises IDs `002–082`, `084`, `086`, `090`, `097–101`, `111` and `114`. This release supplies the with-materials condition for every task. The subset flag identifies membership in the paper's comparison.

## Choose a bundle

| Layout | Total tasks | Private checks | In the 91-task subset | What it adds |
| --- | ---: | ---: | ---: | --- |
| `default-73` | 73 | 943 | 55 | Default selection |
| `review-97` | 97 | 1,153 | 73 | 24 additional prebuilt pairs requiring license review |
| `review-97` with `local-inputs` | 119 | 1,405 | 91 | 22 tasks assembled with additional upstream files |

The 97 prebuilt pairs include the 73 default tasks. The remaining [22 tasks](selections/local-22.json) require local assembly. Of the preview's 96 default tasks, 73 remain in the default set, 10 require a license opt-in, and 13 require local assembly. [Reuse the 96 preview IDs](RELEASE_NOTES.md#prepare-the-same-96-task-ids-as-the-preview) to keep the selection fixed across versions.

## Quick start

Use a dedicated Linux x86-64 host with CPython 3.12, Docker, Compose and Buildx. Live runs require the [kernel support for Harbor networking](docs/harbor-release.md#host-and-images). The following commands retrieve and prepare task 001 without calling a model.

```bash
git clone https://github.com/OpenMOSS/SWE-bench-Science.git
cd SWE-bench-Science
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-harbor.txt
python -m pip check
python scripts/check_catalogue.py
python scripts/fetch_bundle.py --tasks 001
export BUNDLE="$PWD/.science-bundles/default-73"
python scripts/science_release.py check --bundle "$BUNDLE" --tasks 001
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks 001 \
  --out .science-trials/inspect-001
```

If you already downloaded this repository from Hugging Face, start at the virtual environment step in its root. The downloader supports anonymous pulls. If you reach Docker Hub rate limits, run `docker login` or set `DOCKERHUB_USERNAME` and a read-only `DOCKERHUB_TOKEN`. Keep credentials outside the repository. Repeat a download command to resume. If a proxy slows large layers, try `--workers 2 --segments 8` for parallel byte ranges. The runner validates manifests, files and layer digests before use.

### Download more tasks

```bash
# Complete the default bundle and check all 146 images.
python scripts/fetch_bundle.py
python scripts/science_release.py check --bundle "$BUNDLE"
python scripts/science_release.py list --bundle "$BUNDLE"
```

For the full catalogue, review [source terms](NOTICE.md) and the [material guide](docs/harbor-release.md#selection-and-materials) before using the additional selection. The extension supplies the reusable components and assembly recipe. It excludes the separate original inputs. Only `prepare` can retrieve those inputs for the requested tasks.

```bash
python scripts/fetch_bundle.py --layout review-97 --allow-restricted-licenses --with-local-inputs
export BUNDLE="$PWD/.science-bundles/review-97"
python scripts/science_release.py list --bundle "$BUNDLE"
python scripts/release_licenses.py --task 019
```

For a selected task, run `prepare` first without additional flags to see any applicable requirements. The runner prints an `INFO` message and exits before fetching files when an option is missing. Use `--authorized` for 019 only after confirming permission. For other opt-in tasks use `--allow-restricted-licenses` after reviewing the terms. Neither flag grants rights. See [preparing from local originals](docs/harbor-release.md#prepare-from-local-originals) for an offline alternative.

## Run an agent

The examples below assume task 001 is available in `$BUNDLE`. Choose one client. Copy its [profile template](profiles/) outside your checkout and set the model, endpoint, credential and effort as described in the [configuration guide](docs/harbor-release.md#configure-the-clients). Live execution may incur provider charges. Each run requires a fresh output path.

### Claude Code

```bash
python scripts/agent_clients.py claude
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 001 \
  --agent claude --env-file "$HOME/.config/swe-science/claude.env" \
  --out .science-trials/claude-001
```

### Codex

```bash
python scripts/agent_clients.py codex
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 001 \
  --agent codex --env-file "$HOME/.config/swe-science/codex.env" \
  --out .science-trials/codex-001
```

## Results and reproducibility

Inspect `summary.json` and each trial's verifier report. A score of 1 requires every private check to pass. Public checks are diagnostic. Keep raw trials private and retain the original patch for [regrading](docs/harbor-release.md#running-and-regrading). Compare runs using matching tasks, client settings, time budgets and image digests. Published historical scores retain their original evaluator versions.

The [release checklist](docs/release-checklist.md) records how to confirm the catalogue, verify a bundle and check a run. Please report reproducibility problems through [GitHub Issues](https://github.com/OpenMOSS/SWE-bench-Science/issues) with task IDs, release version and redacted diagnostics. Keep answer patches, credentials and detailed verification findings out of public issue reports.

## Data, licensing and attribution

The [MIT license](LICENSE) covers project-owned tooling and documentation. Task snapshots, papers, fixtures and dependencies retain their own terms. See [NOTICE.md](NOTICE.md) and each task's material records. The solver has no access to held-out checks during standard evaluation. Recipients of a verifier image can inspect it. Reference patches, raw trajectories and maintainer-only records are excluded from the distribution.
