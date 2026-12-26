# Local validation

The W–Z source candidate was replayed from the public O–V base and tested
locally on Windows with CPython 3.14.6. The full suite passed 772 tests with
90.46% statement coverage; one POSIX FIFO test was skipped on Windows. Ruff
lint and format checks (109 files) and mypy (36 source files) passed. A local
sdist/wheel build and fresh isolated-wheel installation were verified; module
help, prior commands, `verify-span`, and `verify-external` paths passed,
including invalid-input exit 2 with empty stdout.

`verify-span` verifies the `Қазақ` fixture exactly at code-point `[6,11)`,
UTF-8 byte `[10,20)`, and UTF-16 unit `[7,12)` and reports identical canonical
bounds. A changed query at valid bounds exits 1; split-character boundaries
exit 2. Missing document/query paths, unknown fields, and duplicate keys are
reduced to safe diagnostics without sentinel or path leakage. `verify-external`
accepts the strict `tekmerion.external_citation` fixture with the same three
bounds; separate ID, hash, version, and quote mutations give their distinct
statuses. Identity is checked before conversion, so a wrong hash plus split
offset reports identity failure while matching identity plus split offset is a
safe invalid-input exit 2. Malformed, duplicate-key, invalid-UTF-8, and
oversized external files are rejected safely. The 24 authored synthetic
expectations remain preserved; they are a regression fixture, not independent
or real-world accuracy. Exact agreement is not authenticity or semantic support.

The W–Z candidate above is published at
<https://github.com/yermukhamed0777/tekmerion> (MIT code, CC0-1.0 synthetic
dataset; see [SECURITY.md](../SECURITY.md) for the vulnerability reporting
URL). These docs were checked against commit `0994288` before this change. The
public GitHub Actions workflow targets Ubuntu Python 3.10–3.14 plus a wheel
build/install; its run outcomes are not recorded in this tree. The recorded
local run above used Windows CPython 3.14.6 only.

This project is not published to PyPI. PyPI `tekmerion` `0.2.0` is a different
package whose wheel `METADATA` states
`License: All rights reserved. (c) 2026 Axiovex Systems, LLC` and has no
`Author:` line (PyPI JSON `info.author` is `null`). Do not install this project
with `pip install tekmerion`; install from the GitHub source checkout instead.
