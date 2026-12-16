# Local validation

The initial source snapshot was tested on Windows with CPython 3.14.6 on 2026-12-16. The local suite passed 533 tests with 94.27% coverage. Ruff lint and format checks and mypy passed.

The synthetic corpus example exported four hits with truncation at limit 4. Replay matched the snapshot and verified the recorded hits. Replay establishes reproducibility for the supplied inputs. Query identity, source authenticity and semantic support remain outside its scope.

See [CI runs](https://github.com/yermukhamed0777/tekmerion/actions) for other environments.
