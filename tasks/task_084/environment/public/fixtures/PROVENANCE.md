# Fixture Provenance

The ABACUS relaxation fixtures in this directory are selected from the
`deepmodeling/dpdata` test suite and remain under dpdata's
LGPL-3.0-or-later license. The complete license text is preserved in
`../source/LICENSE`.

- `abacus_relax_normal`, `abacus_relax_abnormal`, and
  `abacus_relax_nostress` come from dpdata commit
  [`80abfc5037876c0e883dcb58cd96521397e3fe36`](https://github.com/deepmodeling/dpdata/tree/80abfc5037876c0e883dcb58cd96521397e3fe36/tests/abacus.relax),
  under `tests/abacus.relax`.
- `abacus_relax_case` comes from dpdata commit
  [`0b6bf2f3a1d5687a4bb4062b7ded34833b869479`](https://github.com/deepmodeling/dpdata/tree/0b6bf2f3a1d5687a4bb4062b7ded34833b869479/tests/abacus.relax.readFromSTRUIOND).

The benchmark reorganizes the selected files into task-specific fixture
directories but does not alter their scientific values. `abacus_relax_case.json`
is benchmark-authored metadata describing the selected inputs.
