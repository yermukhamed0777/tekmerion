# Local validation

The O–V source snapshot was tested locally on Windows with CPython 3.14.6. The
full suite passed 660 tests with 91.32% coverage; one POSIX FIFO test was skipped
on Windows. Ruff lint and format checks and mypy passed. A local sdist/wheel
build and fresh isolated-wheel installation were verified; module CLI commands
passed, including invalid-input exit 2 with empty stdout.

The installed build-corpus flow rebuilt the synthetic A v1, A v2, and B v1
corpus (snapshot
`a15bf6dd17e918dfe30493278b9fc3d3c30a62fe3d233ef59c29119b77a31fd3`), reloaded
it, located four truncated hits, verified the all-valid and mixed batches, and
exported/replayed a matching report. Collision, invalid UTF-8, BOM/CRLF
preservation, and privacy checks passed.

Citation drift reported a forward moved span from `[0,2)` to `[1,3)` and a
reverse ambiguous lower-bound result with spans `[0,2)` and `[1,3)`. Batch
drift returned one moved item and five source failures for the mixed fixture,
one each of unchanged/moved/ambiguous/absent for the paired fixture, and two
unchanged items for the all-unchanged fixture. Multi-source input is invalid for
the new batch-drift command while `verify-batch` retains mixed-source support.
The 24 authored synthetic expectations remain preserved. Replay establishes
reproducibility for supplied inputs; query identity, source authenticity, and
semantic support remain outside its scope.

The public GitHub Actions workflow targets Python 3.10–3.14; it has not run
against this O–V candidate. Only Windows CPython 3.14.6 was exercised locally.
