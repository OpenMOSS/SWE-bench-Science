# Task 091 materials and provenance

Reviewed on 2026-12-15 · opt-in · gpl-family

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/materialsproject/pymatgen-core](https://github.com/materialsproject/pymatgen-core) at `c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495`. Source form · pinned snapshot or excerpt. The primary license record is `MIT`.

See `source/LICENSE`.

## Selection

A retained component has GPL or LGPL terms or a conflicting notice. Review the component and its source obligations separately from the primary project license.

## 1. Source snapshot

**Included** · source · MIT

`source`

pymatgen-core contributors; root LICENSE retained

Modified or converted.

<https://github.com/materialsproject/pymatgen-core/tree/c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495>

The selected source omits the magnetic database and the duplicate YAML. Ordinary symmetry operations and the Materialyze.AI test tree are recorded separately.

## 2. Upstream test fixture

**Included** · material · MIT

`source/test-files/electronic_structure/boltztrap/fermi/boltztrap_BZ.cube`

Materialyze.AI

No modification recorded.

<https://github.com/materialsproject/pymatgen-core/tree/c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495/test-files>

The separate test-files LICENSE is retained.

## 3. Benchmark fixture

**Included** · project · MIT

`fixtures`

SWE-bench Science contributors

Modified or converted.

<https://github.com/OpenMOSS/SWE-bench-Science>

Deterministic public input.

## 4. Space group operations

**Restricted** · component · GPL-2.0 provenance (cod-tools)

`source/src/pymatgen/symmetry/symm_ops.json`

COD developers and pymatgen contributors

Modified or converted.

<https://github.com/materialsproject/pymatgen-core/tree/c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495>

This ordinary space-group table is used by the runtime. The upstream YAML attributes the conversion to cod-tools, with constraints removed. Treat the JSON as carrying that provenance. Retain GPLv2 and review https://github.com/cod-developers/cod-tools. This table is separate from the magnetic database.

## 5. Magnetic database

**Excluded** · component · LicenseRef-ISO-MAG-Review

`source/src/pymatgen/symmetry/symm_data_magnetic.sqlite`

ISOTROPY Software Suite and original data authors

<https://github.com/materialsproject/pymatgen-core/tree/c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495>

Omitted from this snapshot. The original permission credit does not specify onward distribution rights.

## 6. Duplicate symmetry table

**Excluded** · component · GPL-2.0

`source/src/pymatgen/symmetry/symm_ops.yaml`

COD developers and pymatgen contributors

<https://github.com/materialsproject/pymatgen-core/tree/c8cfee71f3ce5d92c5b5f6ca3d363f8f3a9f4495>

Duplicate YAML omitted. Provenance of the runtime JSON is retained separately.
