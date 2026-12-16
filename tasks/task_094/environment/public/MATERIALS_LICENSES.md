# Task 094 materials and provenance

Reviewed on 2026-12-15 · local-inputs-only · restricted-materials

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/materialsproject/pymatgen](https://github.com/materialsproject/pymatgen) at `ab97479e8da696b33f02cd140fdd16956600f94a`. Source form · pinned snapshot or excerpt. The primary license record is `MIT`.

See `source/LICENSE.rst`.

## Selection

Prepare local copies only after checking the original terms for the magnetic space-group database.

**Local inputs only.** The upstream permission credit in maggroups.py does not establish general onward distribution rights for the database.

## 1. Reduced source snapshot

**Included** · source · MIT

`source`

pymatgen contributors; LICENSE.rst retained

Modified or converted.

<https://github.com/materialsproject/pymatgen/tree/ab97479e8da696b33f02cd140fdd16956600f94a>

The MIT code snapshot credits the separate ISO-MAG database in maggroups.py. Its original data are assembled locally.

## 2. Benchmark fixture

**Included** · project · MIT

`fixtures`

SWE-bench Science contributors

Modified or converted.

<https://github.com/OpenMOSS/SWE-bench-Science>

Synthetic lookup records.

## 3. Magnetic database

**Restricted** · material · LicenseRef-ISO-MAG-Review

`source/pymatgen/symmetry/symm_data_magnetic.sqlite`

ISO-MAG, ISOTROPY Software Suite, original table authors and pymatgen contributors

No modification recorded.

<https://raw.githubusercontent.com/materialsproject/pymatgen/ab97479e8da696b33f02cd140fdd16956600f94a/pymatgen/symmetry/symm_data_magnetic.sqlite>

The upstream permission credit in maggroups.py does not establish general onward distribution rights for the database. See D. B. Litvin, Magnetic Group Tables (IUCr, 2013) and C. J. Bradley and A. P. Cracknell (1972).
