# Task 030 materials and provenance

Reviewed on 2026-12-15 · opt-in · gpl-family

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/materialsproject/pymatgen](https://github.com/materialsproject/pymatgen) at `585bb673c4aa222669c4b0d72ffeec3dbf092630`. Source form · pinned snapshot or excerpt. The primary license record is `MIT`.

See `source/LICENSE`.

## Selection

A retained component has GPL or LGPL terms or a conflicting notice. Review the component and its source obligations separately from the primary project license.

## 1. Source snapshot

**Included** · source · MIT

`source`

pymatgen contributors. See the retained notices in source/LICENSE.

Modified or converted.

<https://github.com/materialsproject/pymatgen/tree/585bb673c4aa222669c4b0d72ffeec3dbf092630>

The selected source omits an unrelated magnetic database and duplicate YAML. Preserve the separate cod-tools notice for ordinary symmetry operations.

## 2. Citation only

**Reference only** · citation · Citation only

`paper.md`

Ab initio random structure searching

<https://doi.org/10.1088/0953-8984/18/24/201>

Bibliographic reference in the task context. Copied material and independently authored examples, where applicable, are tracked separately.

## 3. Scientific context

**Included** · project · No separate third-party license stated

`paper.md`

SWE-bench Science contributors

No modification recorded.

<https://github.com/OpenMOSS/SWE-bench-Science>

Task notes or reading guide. See the citations and any material-specific notices. This entry assigns no separate rights to quoted works.

## 4. Space group operations

**Restricted** · component · GPL-2.0 provenance (cod-tools)

`source/pymatgen/symmetry/symm_ops.json`

COD developers and pymatgen contributors

Modified or converted.

<https://github.com/materialsproject/pymatgen/tree/585bb673c4aa222669c4b0d72ffeec3dbf092630>

This ordinary space-group table is used by the runtime. The upstream YAML attributes the conversion to cod-tools, with constraints removed. Treat the JSON as carrying that provenance. Retain GPLv2 and review https://github.com/cod-developers/cod-tools. This table is separate from the magnetic database.

## 5. Magnetic database

**Excluded** · component · LicenseRef-ISO-MAG-Review

`source/pymatgen/symmetry/symm_data_magnetic.sqlite`

ISOTROPY Software Suite and original data authors

<https://github.com/materialsproject/pymatgen/tree/585bb673c4aa222669c4b0d72ffeec3dbf092630>

Omitted from this snapshot. The original permission credit does not specify onward distribution rights.

## 6. Duplicate symmetry table

**Excluded** · component · GPL-2.0

`source/pymatgen/symmetry/symm_ops.yaml`

COD developers and pymatgen contributors

<https://github.com/materialsproject/pymatgen/tree/585bb673c4aa222669c4b0d72ffeec3dbf092630>

Duplicate YAML omitted. Provenance of the runtime JSON is retained separately.
