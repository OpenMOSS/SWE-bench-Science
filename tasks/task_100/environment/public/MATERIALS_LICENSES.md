# Task 100 materials and provenance

Reviewed on 2026-12-15 · local-inputs-only · gpl-family

The upstream terms apply separately to each item. A selection flag cannot confer rights. A citation identifies a source and carries no copy of that work. Exclusions describe omitted material. Consult the original notices before reuse or redistribution.

Paths refer to the task checkout in the image. Runtime paths start with /opt/. Package inventories and the full file hashes accompany the matching image bundle.

## Upstream source

[https://github.com/DCoupry/autografs](https://github.com/DCoupry/autografs) at `c2f22341f2b1eb2f619b76534cf4abe2e5e6b3a3`. Source form · pinned snapshot or excerpt. The primary license record is `LGPL-2.1-family and MIT (upstream conflict)`.

See `source/COPYING`, `source/COPYING.LESSER`, `source/LICENSE.txt`.

## Selection

The repository license and package metadata differ. Library data and runtime tables have separate notices.

**Local inputs only.** Resolve the code license conflict and review the topology and parameter sources before redistribution.

## 1. Source snapshot with upstream data

**Restricted** · source · LGPL-2.1-family and MIT (upstream conflict)

`source`

AuToGraFS contributors and the credited data authors

Modified or converted.

<https://github.com/DCoupry/autografs/tree/c2f22341f2b1eb2f619b76534cf4abe2e5e6b3a3>

LICENSE.txt and COPYING.LESSER refer to LGPL. The package metadata refers to MIT. Four files have local edits. No blanket relicense is asserted.

## 2. Topologies and parameters

**Restricted** · material · LicenseRef-AuToGraFS-Data-Review

`source/src/autografs/data`

AuToGraFS and the upstream data authors

No modification recorded.

<https://github.com/DCoupry/autografs/tree/c2f22341f2b1eb2f619b76534cf4abe2e5e6b3a3/src/autografs/data>

Resolve RCSR, UFF4MOF and IZA-related terms separately. PORMAKE has a separate MIT notice. Preserve the complete local data for authorized verification.

## 3. Source component

**Included** · component · MIT

`source/src/autografs/data/PORMAKE_LICENSE.md`

PORMAKE contributors

No modification recorded.

<https://github.com/DCoupry/autografs/tree/c2f22341f2b1eb2f619b76534cf4abe2e5e6b3a3/src/autografs/data/PORMAKE_LICENSE.md>

This license applies to the indicated data only.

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
