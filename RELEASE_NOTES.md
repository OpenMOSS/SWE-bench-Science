# SWE-bench Science 0.2.0 release notes

**Version 0.2.0** · Migration from the v0.1.x public preview

## Release history and reproducibility

The results reported in our paper and on the original leaderboard were obtained using our internal evaluation pipeline. We subsequently released the v0.1.x public preview to help others evaluate agents and reproduce our experiments.

Version 0.2.0 revises the public evaluation package to improve task packaging, verifier reliability, execution isolation, and reproducibility. It retains all 119 task IDs and the same [91-task ablation subset](selections/science-91.json), with targeted corrections to task materials and evaluation logic.

We preserve historical results as originally reported. For new evaluations, record the release version, selected task IDs, environment and verifier image digests, client and model versions, reasoning effort, and time limits. Use the same evaluator and selection when comparing runs. The distributed tasks include the scientific materials. The 91-task flag identifies membership in the paper's comparison.

## Changes that affect existing users

- **Runner.** Harbor 0.28.0 runs Claude Code 2.1.221 or Codex 0.144.5 in a task environment. A separate verifier applies the collected patch to a fresh baseline. The solver works in the declared source directories. Generated build products are filtered during collection. Compiled tasks rebuild the required extensions for evaluation.
- **Network.** The agent uses Harbor's native network policy with access to its inference host. The verifier uses Docker network mode `none`. Use a Linux x86-64 Docker host with Compose, Buildx and a kernel supporting the nftables operations required by Harbor. A successful offline preparation checks the task files. Verify live execution separately.
- **Task materials.** Each task has a material notice. Task 032 restores the archived peptide calculation in place of the preview's synthetic two-particle example. Task 071 now tells the solver to edit `source/` directly. Tasks 025, 089, 106 and 119 include targeted corrections to implementation details, fixtures or supporting documentation.
- **Evaluation.** Changes include portable paths, cleaner public and private execution, compiled-kernel evaluation for 052, and narrower checks for invalid-input or analysis failures in 074, 115, 116 and 119. A score of one still requires every private check to pass. Public reproduction is diagnostic. Follow the [review rules](docs/harbor-release.md#score-status-and-review) for an invalid trial.
- **Distribution.** Choose one checkout, GitHub or Hugging Face. Both contain the runner, task records and notices. The old GitHub `huggingface/` subtree was a generated export. Use the corresponding paths at the repository root. Docker Hub holds the actual prebuilt image pairs and the reusable components for local assembly.

## Why the default changed from 96 to 73

The preview selected 96 tasks by default. A review of bundled components and supporting materials moved 23 of those tasks behind explicit selection. Twelve have a GPL-family component or notice to review, and eleven have a materials gate. No task ID was removed.

| Preview selection | Default now | Additional prebuilt | Local assembly | Total |
| --- | ---: | ---: | ---: | ---: |
| Default | 73 | 10 | 13 | 96 |
| Opt-in | 0 | 14 | 9 | 23 |
| **All** | **73** | **24** | **22** | **119** |

**97 is the number of prebuilt pairs** (73 + 24). It includes 83 of the former default IDs. The remaining 13 former default IDs require local assembly. The [current default](selections/default-73.json), [prebuilt set](selections/review-97.json), [local set](selections/local-22.json) and [complete catalogue](selections/all-119.json) list the exact IDs. An opt-in is a prompt to check the applicable terms. It grants no rights.

## Migrate a preview installation

The original preview is available from [GitHub](https://github.com/OpenMOSS/SWE-bench-Science/tree/v0.1.x) and [Hugging Face](https://huggingface.co/datasets/OpenMOSS-Team/SWE-bench-Science/tree/v0.1.x) on branch `v0.1.x`. Pin both sources when reproducing the preview. Use `v0.2.0` to pin this release on either platform.

Start in a fresh checkout. Keep old trials, their manifests and the exact image references with the old evaluator. Use a new virtual environment, bundle directory and job path. The [quick start](README.md#quick-start) covers installation. If a package mirror lacks the pinned Harbor wheel, retry against the official index with `python -m pip install --index-url https://pypi.org/simple -r requirements-harbor.txt`. Keep the version pins unchanged.

| v0.1.x workflow | 0.2.0 workflow |
| --- | --- |
| Download HF data into a GitHub clone | Start from either complete checkout and run `scripts/fetch_bundle.py` |
| `scripts/materialize.py --task-id … --output … --force` | `scripts/science_release.py prepare --bundle "$BUNDLE" --tasks … --out NEW_DIR` |
| `scripts/run_batch.py --path …` | `scripts/science_release.py run --bundle "$BUNDLE" --tasks …` with a fresh `--out` |
| `--agent claude-code`, `--agent codex` | `--agent claude` (Messages), `--agent codex` (Responses) |
| `--agent nop`, `mini-swe-agent` | Use `check` and `prepare` for file validation. The supported live clients are Claude Code and Codex |
| `--n-concurrent N`, `--n-attempts K` | Use `--workers N` and run K separate jobs with distinct output paths |
| Existing environment profile | Copy the new [profile template](profiles/), then enter the model, endpoint, credential and settings outside the checkout |
| Image URLs in task records | Join [images.csv](data/images.csv) by `task_id`. Use [registry.json](manifests/registry.json) for exact digests |
| `summary.csv` and `summarize_results.py` | Read `summary.json`. For per-task CSV and patches use [export_submission.py](docs/harbor-release.md#submissions-and-comparison) |

### Prepare all 97 prebuilt tasks

After reviewing the [notices](NOTICE.md), run the following in the activated environment. The license option is needed at both download and selection time. Omitting it at preparation time selects 73 tasks.

```bash
python scripts/fetch_bundle.py --layout review-97 --allow-restricted-licenses
export BUNDLE="$PWD/.science-bundles/review-97"
python scripts/science_release.py check --bundle "$BUNDLE"
python scripts/science_release.py prepare --bundle "$BUNDLE" \
  --allow-restricted-licenses --out .science-trials/prebuilt-97
```

### Prepare the same 96 task IDs as the preview

The [historical ID list](selections/preview-96.json) reproduces the selection only. It uses the current task materials and evaluator. Installing the extension also makes the other local tasks available for explicit selection. Install Git, pigz and poppler-utils as described in the [local preparation guide](docs/harbor-release.md#prepare-an-additional-task).

```bash
python scripts/fetch_bundle.py --layout review-97 --allow-restricted-licenses --with-local-inputs
export BUNDLE="$PWD/.science-bundles/review-97"
IDS=$(python -c 'import json; print(",".join(json.load(open("selections/preview-96.json"))["task_ids"]))')
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks "$IDS" \
  --allow-restricted-licenses --out .science-trials/preview-96
python scripts/science_release.py check --bundle "$BUNDLE" --tasks "$IDS"
```

Pass the same `--tasks "$IDS" --allow-restricted-licenses` to `run`. The runner selects tasks from the bundle on each invocation. A previous `prepare` directory does not set the next selection.

### Prepare all 119 tasks

Use the same `review-97` bundle and `local-inputs` extension. Review the [local inputs](manifests/prepare.json) first. Task 019 requires confirmation of existing permission for your intended use. Only use `--authorized` after confirming that permission. To inspect the requirements first, omit both flags. The runner will stop before acquiring any inputs.

```bash
python scripts/science_release.py prepare --bundle "$BUNDLE" --tasks 001-119 \
  --allow-restricted-licenses --authorized --out .science-trials/all-119
python scripts/science_release.py check --bundle "$BUNDLE" --tasks 001-119
```

The full selection checks 238 image references, including the 44 assembled locally. Without explicit IDs, `check` inspects the base bundle. For task 061 the downloader checks a copy of WCS Paper II at [CSIRO ATNF](https://www.atnf.csiro.au/computing/software/wcs/ccs.pdf) and can retry at [NRAO](https://www.aoc.nrao.edu/~egreisen/AnAII.pdf) if the first source is unreachable. The pinned file length and SHA-256 apply to both. You can also [supply verified originals locally](docs/harbor-release.md#prepare-from-local-originals).

### Run one trial

After configuring the [client profile](docs/harbor-release.md#configure-the-clients), run one task before starting a batch. The following command sends inference requests to the endpoint in your profile.

```bash
python scripts/agent_clients.py codex
python scripts/science_release.py run --bundle "$BUNDLE" --tasks 070 \
  --agent codex --env-file "$HOME/.config/swe-science/codex.env" \
  --workers 1 --out .science-trials/codex-070
```

For Claude Code install `claude`, choose `--agent claude`, and provide its profile and a new output path. See [running and regrading](docs/harbor-release.md#running-and-regrading) for a second verification of the exact same patch.
