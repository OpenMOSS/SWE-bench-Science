# Architecture

## Running a task

1. The catalogue identifies each upstream source, evaluation baseline, material terms, task instruction and pinned image pair.
2. `scripts/fetch_bundle.py` fetches the release metadata and the layers for a full layout or an explicit selection. The two base layouts share identical images for overlapping tasks. The extension includes reusable inputs for the 22 tasks requiring local assembly.
3. `prepare` checks the entire selection before obtaining any separate upstream files. It verifies the original files and reconstructs only the missing task layers from the pinned recipe. Keep local copies and caches private.
4. Harbor starts an environment with an unprivileged solver account. A live Claude Code or Codex client gets the configured inference endpoint through Harbor's network policy. The verifier runs separately with networking disabled. An offline preparation without a client declares Docker network mode `none` for both services.
5. The collector exports the permitted source changes against the frozen baseline. It excludes known build products. The verifier applies the patch to a fresh task checkout, runs the public reproduction on a disposable copy and evaluates the protected test inventory. It reports the public result separately. Only passing all private checks earns a reward of one.
6. Keep the run directory, original patch, version, image digests and client settings for independent replay. The image consumer can inspect the verifier image. Standard execution does not attach its tests to the solver.

## Distribution

| Location | Contents |
| --- | --- |
| GitHub and Hugging Face | Matching catalogue, instructions, license records, runner, tests, profiles and documentation |
| Docker Hub | 194 task images, two layout archives and one local-input component archive |
| User workspace | Runtime layers, separately obtained originals, caches, provider configuration and completed trials |

`v0.2.0-environment-NNN` and `v0.2.0-verifier-NNN` are discovery tags. Use the SHA-256 digests in [the registry index](../manifests/registry.json). Layout archives contain metadata, the exact OCI manifests and configurations. The downloader verifies the manifest and the transport layers before unpacking the catalogue. The original image layers remain Content Addressable Storage objects. The runner's [host and image checks](harbor-release.md#host-and-images) validate the restored release against the checkout's pins.

For the 22 local tasks the extension contains reusable components, inventories and assembly rules. Their final image digests describe the expected local result. These images have no Docker Hub task tag. Check the task-specific licenses before acquiring upstream inputs.

## Evaluator changes

Version 0.2.0 uses Harbor 0.28.0 and separate environment and verifier images. The preview's Pier commands, image tags and 96-task selection apply only to the historical preview. Task 052 checks the compiled FiPy kernel. Invalid-input checks in 074 and 119 now distinguish failures in test preparation from a solver or parser rejecting an input. The 115 and 116 analysis adapter distinguishes a failed attribute lookup with a named built-in AttributeError from an analysis exception. Existing published scores retain their original versions.

See [the dataset contract](dataset-contract.md) and [the execution guide](harbor-release.md) for the file formats and commands.
