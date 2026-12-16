# SWE-bench Science notices

## SWE-bench Science 0.2.0

The root [MIT license](LICENSE) covers project-owned tooling and documentation unless a file specifies other terms. Each upstream snapshot, dependency, paper excerpt, fixture and figure retains its applicable terms. License gates help select tasks. Consult the actual terms for your intended use and distribution.

Read the selected bundle's `manifests/tasks.jsonl`, `tasks/task_NNN/metadata.json`, `inventories/`, `locks/` and `packages/`. Source attribution and material records also live in the task filesystem under `/app/task_NNN`. Some tasks contain excerpts or independent implementations. `base_commit` identifies upstream provenance, `baseline_revision` identifies the curated evaluation checkout, and `source_kind` distinguishes an independent implementation. See the [release guide](docs/harbor-release.md#selection-and-materials).

- Tasks 008–014 retain the original TERPSICHORE notice. Its relative links to LICENSE, README.md, README_tags.md and CONTRIBUTING.md refer to the [pinned upstream tree](https://gitlab.epfl.ch/spc/public/terpsichore/-/tree/04dcf9af3ceea7ef36198508f2beb5fafd9cef20). The snapshot contains `source/THIRD_PARTY_NOTICES.md`, `source/LICENSES/TERPSICHORE-Apache-2.0.txt` and `source/LICENSES/TERPSICHORE-NOTICE.md`.
- The [preparation policy](manifests/prepare.json) identifies tasks requiring an explicit choice. The [material index](manifests/harbor-materials.jsonl) records sources, modifications, license references, citations and exclusions. Run `python scripts/release_licenses.py --task 019` to inspect a notice before preparation.
- For 019, read the [VIB license file in the pinned pycisTopic revision](https://github.com/aertslab/pycisTopic/blob/cb5f54111d2affd89ad732c20c14dab6138026f0/LICENSE.txt). The definition names SCENIC+. Sections 2, 7, 8 and 10 address use, copies, transfer and modification. Confirm applicability and obtain permission for your intended activities, including modifications and any processing by an inference provider. The `--authorized` option records your confirmation for the current command only. It grants no rights.
- For 026, the separate review of the [UCAR technical note](https://www2.mmm.ucar.edu/wrf/users/docs/technote/v4_technote.pdf) concerns the WRF reference material. MetPy retains BSD-3-Clause terms. For 037, only the selected chapters of the published standard are prepared locally. Supplement 49 remains a citation.
- Tasks 032, 064, 094, 100 and 102 use local inputs for original topology files, example output, the magnetic space-group catalogue, library data and force-field records respectively. For 044 and 101 the same experimental data require review in both tasks. Consult each notice. The software license alone cannot settle rights to third-party material.
- The 22 locally assembled tasks use a pinned recipe. The two prebuilt layouts exclude these image pairs. The extension includes metadata and the components needed alongside the user's originals. Keep the originals, locally assembled layers and full layout private. Review any proposed onward distribution separately.
- For GPL-family components, follow the applicable version's source, notice and other requirements when conveying copies. The opt-in also allows users to select tasks according to their own policies. See the [GNU GPL FAQ](https://www.gnu.org/licenses/gpl-faq.html#DoesTheGPLAllowMoney) on commercial activity.
- The installed client packages follow their respective providers' terms. They are acquired separately. Do not include a client cache, an internal layout, maintainer build inputs, private patches, logs or provider profiles in a public source archive.
- Held-out checks reside in the verifier image. People who control or download that image can inspect it. The solver receives only the environment image during standard evaluation. Retain the verifier privately when blind evaluation is required.

## Task-Specific Material Provenance

Tasks 076-090 do not redistribute article or supporting-information PDFs. The
paper references in their public notes are citations, not bundled copies.

- Task 084 includes selected ABACUS relaxation test fixtures from
  `deepmodeling/dpdata`. The source commits and reorganization note are recorded
  in `fixtures/PROVENANCE.md` inside the environment image; the files remain
  LGPL-3.0-or-later.
- Task 085 includes 16 C/H/N/O files from the official MIO 1-1 v1.1.0 parameter
  release. They are byte-identical to the release files and remain CC BY-SA
  4.0; the full license and attribution are bundled with them.
- Task 089 formats selected numerical values from the [cclib example](https://github.com/cclib/cclib/blob/6ba33bdd48bf336a81400147d2870323b241e457/data/ORCA/basicORCA4.2/dvb_td.out#L3245-L3269)
  for states 1, 2 and 4. See fixtures/PROVENANCE.md for attribution.
- Task 119 retains the BSD-3-Clause terms for Cartesian Hessian data from
  [QCEngine](https://github.com/MolSSI/QCEngine/blob/7cedd7ec85cd7ba9ffb429fbec3a18698bf988b7/qcengine/programs/tests/test_turbomole.py#L177-L205).
  See source/LICENSE and fixtures/README.md for details.

Task 083 excludes the unrelated upstream methane tutorial that cited a book
chapter and linked an externally hosted figure. It is not needed to build or
evaluate the task.
