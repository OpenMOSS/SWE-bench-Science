# Task 086 materials and provenance

Reviewed on 2026-12-15 · opt-in · gpl-family

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/materialyzeai/matgl](https://github.com/materialyzeai/matgl) at `02b415ba8bb25244bc5e3ad970491f0fbbea0292`. Source form · pinned snapshot or excerpt. The primary license record is `BSD-3-Clause`.

See `source/LICENSE`.

## Selection

A retained component has GPL or LGPL terms or a conflicting notice. Review the component and its source obligations separately from the primary project license.

## 1. Source snapshot

**Included** · source · BSD-3-Clause

`source`

matgl contributors. See the retained notices in source/LICENSE.

Modified or converted.

<https://github.com/materialyzeai/matgl/tree/02b415ba8bb25244bc5e3ad970491f0fbbea0292>

The task contains a selected working tree. Retain source headers and the individual notices bundled with components.

## 2. Citation only

**Reference only** · citation · Citation only

`paper.md`

Materials Graph Library (MatGL), an Open-Source Graph Deep Learning Library for Materials Science and Chemistry

<https://doi.org/10.1038/s41524-025-01742-y>

Bibliographic reference in the task context. Copied material and independently authored examples, where applicable, are tracked separately.

## 3. Scientific context

**Included** · project · No separate third-party license stated

`paper.md`

SWE-bench Science contributors

No modification recorded.

<https://github.com/OpenMOSS/SWE-bench-Science>

Task notes or reading guide. See the citations and any material-specific notices. This entry assigns no separate rights to quoted works.

## 4. Space group operations

**Restricted** · runtime · GPL-2.0 provenance (cod-tools)

`/opt/swe/site/pymatgen/symmetry/symm_ops.json`

COD developers and pymatgen contributors

Modified or converted.

<https://pypi.org/project/pymatgen-core/2026.9.23/>

This ordinary space-group table is used by the runtime. The upstream YAML attributes the conversion to cod-tools, with constraints removed. Treat the JSON as carrying that provenance. Retain GPLv2 and review https://github.com/cod-developers/cod-tools. This table is separate from the magnetic database.

## 5. Magnetic database

**Excluded** · runtime · LicenseRef-ISO-MAG-Review

`/opt/swe/site/pymatgen/symmetry/symm_data_magnetic.sqlite`

ISOTROPY Software Suite and original data authors

<https://pypi.org/project/pymatgen-core/2026.9.23/>

Omitted from this snapshot. The original permission credit does not specify onward distribution rights.

## 6. Duplicate symmetry table

**Excluded** · runtime · GPL-2.0

`/opt/swe/site/pymatgen/symmetry/symm_ops.yaml`

COD developers and pymatgen contributors

<https://pypi.org/project/pymatgen-core/2026.9.23/>

Duplicate YAML omitted. Provenance of the runtime JSON is retained separately.
