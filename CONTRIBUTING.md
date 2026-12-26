# Contributing to Tekmerion

Thank you for considering a contribution. Tekmerion is infrastructure for
evidence-grounded systems, so explicit semantics, honest limitations, and
reproducible tests matter more than the number of features.

## Ground rules

- Follow the [Code of Conduct](CODE_OF_CONDUCT.md).
- Do not invent sources, measurements, benchmark labels, or results.
- Do not collapse citation integrity, semantic support, and factual truth into
  one score.
- Do not make a semantic similarity score equivalent to proof.
- Do not let only one LLM provider become mandatory for the deterministic core.
- Report security issues privately as described in [SECURITY.md](SECURITY.md).

## Development setup

Python 3.10 or newer is required. The runtime dependency list is empty.
Python 3.14.6 was the locally verified interpreter for this phase; the GitHub
Actions workflow targets Ubuntu Python 3.10–3.14 plus a wheel build/install.

The source is public at <https://github.com/yermukhamed0777/tekmerion> under
the MIT license; see [SECURITY.md](SECURITY.md) for the vulnerability reporting
URL. These docs were checked against commit `0994288` before this change. This
project is not published to PyPI: PyPI `tekmerion` `0.2.0` is a different
package whose wheel `METADATA` states
`License: All rights reserved. (c) 2026 Axiovex Systems, LLC` and has no
`Author:` line. Do not install this project with `pip install tekmerion`;
install from a GitHub source checkout instead.

Clone and enter the checkout:

```bash
git clone https://github.com/yermukhamed0777/tekmerion.git
cd tekmerion
```

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -e ".[dev]"
```

Linux/macOS (POSIX shell):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
```

With that environment active, the verify and evaluate examples use
forward-slash paths on Linux/macOS (and also work on Windows):

```bash
python -m tekmerion verify examples/fixtures/water_document.json examples/fixtures/water_citation.json
python -m tekmerion evaluate datasets/synthetic/citation_benchmark.json
```

## Before changing code

1. State the expected behavior and acceptance criteria.
2. Decide whether the change belongs to deterministic verification, semantic
   labeling, evaluation, or an optional adapter. Keep the boundaries separate.
3. For a status or policy change, update
   [docs/verification_semantics.md](docs/verification_semantics.md).
4. For offsets, Unicode, hashing, or serialization changes, update the relevant
   ADR and add regression tests.
5. Do not silently normalize, repair, or reinterpret untrusted input.

## Required checks

Windows (PowerShell):

```powershell
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m build
```

Linux/macOS (POSIX shell, with `.venv` active):

```bash
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy src
python -m build
```

Coverage is measured; do not lower the threshold to make a change pass. Add
meaningful tests or explain uncovered code.

## Citation, Unicode, and status rules

- Offsets are zero-based Unicode code points with an exclusive end.
- Source text is never normalized after offsets exist.
- A content hash establishes content integrity, not source authenticity.
- An exact match is not semantic support or factual truth.
- Empty quotations are malformed; zero-length spans are invalid.
- New statuses or reason codes require documentation and compatibility thought.
- Keep result messages free of full document text and quoted passages.

## Semantic adapters

- The deterministic core must not require a provider API key.
- Semantic adapters are optional and must be clearly separated from
  deterministic statuses.
- Any adapter must record a relationship source and must not let document text
  override system or verification rules.
- Do not add a paid provider, vector database, or web backend merely for
  architectural appearance.
- Document data handling, prompt-injection controls, evaluation, and failure
  modes before shipping an adapter.

## JSON and datasets

- JSON schema changes require an explicit version decision and migration notes.
- Unknown fields, duplicate keys, and non-finite tokens are intentionally
  rejected. Do not silently ignore them.
- The synthetic benchmark is authored data. Labels must be explicit; do not
  generate expected labels by running the verifier under test.
- Regenerate fixtures with `python .\dev\generate_synthetic_data.py` after
  intentional dataset changes and inspect the diff.
- Do not add external datasets without reviewing licenses, privacy, provenance,
  and whether they can be redistributed. Do not call a synthetic fixture an
  independent real-world benchmark.

## Pull requests and AI assistance

Keep changes focused. Explain what was executed, what passed, and what remains
unverified. Disclose material AI assistance and confirm human review. Do not
include credentials, confidential documents, or personal data.

The source repository is public on GitHub (these docs were checked against
commit `0994288` before this change); maintainers decide when a change is ready
to push. There is no PyPI publication and none should be attempted while PyPI
`tekmerion` holds the unrelated `0.2.0` package. Resolve the distribution name
and obtain explicit owner authorization before any PyPI release.
