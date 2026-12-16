# Dataset contract

The [task table](../data/tasks.csv) supplies the Hugging Face `default/test` split. Its 119 rows describe the full benchmark. The split name is independent of the default 73-task execution selection. Read `task_id` as a three-character string to preserve leading zeros. Join it to `release_id` in [tasks.jsonl](../manifests/tasks.jsonl).

| Fields | Meaning |
| --- | --- |
| `title`, `domain`, `language` | Task description, fine-grained scientific field and implementation language. The 20 broader scientific domains are summarized in the paper. |
| `repository_url`, `base_commit`, `source_kind` | Attribution of upstream content. The curated Git checkout is identified separately by `baseline_revision` and `tree` in the manifest. |
| `task_path`, `version`, `status`, `profile` | Relative directory, evaluator version, release stage and materials profile. The status `published` describes the task record. Check `local_assembly` for image availability. |
| `science_knowledge_ablation` | Boolean membership in the 91-task subset. The supplied tasks include auxiliary materials. |
| `expected_count`, `test_inventory_sha256`, `private_suite_sha256` | Number of private cases, ordered node inventory and private test file inventory. |
| `environment_image_digest`, `verifier_image_digest` | Digests of OCI manifests. See [image references](../data/images.csv) for the prebuilt pairs. Blank references indicate local assembly. |
| `source_license`, `material_licenses`, `component_licenses`, `license_source` | Separate records for the project snapshot, materials, components and notices. |
| `restricted_license`, `license_gate`, `requires_authorization`, `local_assembly` | Review requirement, selection category, need for confirmation of existing permission and whether separate local assembly is required. |
| `materials_manifest_sha256`, `materials_provenance` | Hash of the task's material record and its notice path. See [the material index](../manifests/harbor-materials.jsonl). |
| `score_mode`, `agent_network`, `verifier_network` | Private-only score, live inference policy and offline verifier. |

## Image references and migration

The historical preview placed registry URLs, tags and a schema field directly in its manifest. The 0.2.0 manifest is sealed and matches the runner's task metadata. The [registry index](../manifests/registry.json) maps IDs and roles to immutable digests and readable tags. [images.csv](../data/images.csv) includes the preview-style `environment_image`, `verifier_image`, `environment_image_tag` and `verifier_image_tag` columns. Join by ID. The [release provenance record](../manifests/release_provenance.json) versions this mapping. A digest alone does not grant permission to use third-party material.

## Selections

[Preview default IDs](../selections/preview-96.json) records the original 96 IDs for comparison only. Current preparation rules still apply. See [the migration guide](../RELEASE_NOTES.md#why-the-default-changed-from-96-to-73).

The exact lists are [73 default](../selections/default-73.json), [97 prebuilt](../selections/review-97.json), [22 local](../selections/local-22.json), [119 total](../selections/all-119.json) and [91 comparison tasks](../selections/science-91.json). All selections use the same task identifiers. The comparison set overlaps both prebuilt and local groups. See the [license and preparation rules](harbor-release.md#selection-and-materials).
