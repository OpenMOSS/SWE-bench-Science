# Task 062 materials and provenance

Reviewed on 2026-12-15 · opt-in · gpl-family

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/materialsproject/atomate2](https://github.com/materialsproject/atomate2) at `95b15d576f47923e1f200c0894915a8f46675291`. Source form · pinned snapshot or excerpt. The primary license record is `BSD-3-Clause`.

See `source/LICENSE`.

## Selection

A retained component has GPL or LGPL terms or a conflicting notice. Review the component and its source obligations separately from the primary project license.

## 1. Source snapshot

**Included** · source · BSD-3-Clause

`source`

atomate2 contributors; LICENSE retained

No modification recorded.

<https://github.com/materialsproject/atomate2/tree/95b15d576f47923e1f200c0894915a8f46675291>

Notices retained with source.

## 2. Article and figures

**Included** · material · [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/)

`paper_assets/article.html, article.pdf, and figure_*.jpg`

Maarten de Jong et al., Scientific Data 2, 150009 (2015)

Modified or converted.

<https://doi.org/10.1038/sdata.2015.9>

The conversion/localization and required attribution are documented in paper_assets/README.md.

## 3. Adapted scientific fixtures

**Included** · material · BSD-3-Clause

`fixtures/upstream`

Benchmark-adapted deterministic fixture

Modified or converted.

<https://github.com/materialsproject/atomate2/tree/95b15d576f47923e1f200c0894915a8f46675291>

No VASP POTCAR or separately restricted pseudopotential is bundled.

## 4. Reference software

**Included** · material · MIT

`references/pymatgen_v2023.05.31`

pymatgen contributors

No modification recorded.

<https://github.com/materialsproject/pymatgen/tree/2ecdff614d05907e0e800c3e342ddf6bf710fd23>

See references/pymatgen_v2023.05.31/LICENSE.

## 5. Space group operations

**Restricted** · runtime · GPL-2.0 provenance (cod-tools)

`/opt/swe/site/pymatgen/symmetry/symm_ops.json`

COD developers and pymatgen contributors

Modified or converted.

<https://pypi.org/project/pymatgen/2023.5.31/>

This ordinary space-group table is used by the runtime. The upstream YAML attributes the conversion to cod-tools, with constraints removed. Treat the JSON as carrying that provenance. Retain GPLv2 and review https://github.com/cod-developers/cod-tools. This table is separate from the magnetic database.

## 6. Magnetic database

**Excluded** · runtime · LicenseRef-ISO-MAG-Review

`/opt/swe/site/pymatgen/symmetry/symm_data_magnetic.sqlite`

ISOTROPY Software Suite and original data authors

<https://pypi.org/project/pymatgen/2023.5.31/>

Omitted from this snapshot. The original permission credit does not specify onward distribution rights.

## 7. Duplicate symmetry table

**Excluded** · runtime · GPL-2.0

`/opt/swe/site/pymatgen/symmetry/symm_ops.yaml`

COD developers and pymatgen contributors

<https://pypi.org/project/pymatgen/2023.5.31/>

Duplicate YAML omitted. Provenance of the runtime JSON is retained separately.
