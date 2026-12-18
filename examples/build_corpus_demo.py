"""Synthetic local-text corpus import demonstration.

Creates three synthetic UTF-8 text files in an explicitly supplied fresh
scratch directory (with no trailing newlines), imports them in order as A v1,
A v2, and B v1 into one new versioned corpus JSON file, reloads the written
file through the strict corpus loader, and reports only safe counts, snapshot
ID, and bounded locate metadata. Source text, identifiers, and paths are not
printed.

Run from the repository with an explicit, not-yet-existing local directory
(for example a new empty scratch directory outside the repository):

    python examples/build_corpus_demo.py <new-scratch-directory>

The example writes only inside the supplied directory and refuses to reuse an
existing one.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Sequence
from pathlib import Path

from tekmerion import locate_corpus
from tekmerion.corpus_import import CorpusSource, write_corpus_file
from tekmerion.io import load_corpus_file

DOCUMENTS = (
    ("A", "v1", "aaaa"),
    ("A", "v2", "baa"),
    ("B", "v1", "aaaa"),
)
QUERY = "aa"
LIMIT = 4


def main(argv: Sequence[str] | None = None) -> int:
    """Write the synthetic demo corpus only inside a new explicit directory."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print("usage: build_corpus_demo.py <new-scratch-directory>", file=sys.stderr)
        return 2
    target = Path(args[0])
    try:
        target.mkdir(parents=False, exist_ok=False)
    except FileExistsError:
        print("target directory already exists; refusing to reuse it", file=sys.stderr)
        return 2
    except OSError:
        print("target directory cannot be created", file=sys.stderr)
        return 2

    sources: list[CorpusSource] = []
    try:
        for index, (document_id, version_id, text) in enumerate(DOCUMENTS):
            path = target / f"document_{index}.txt"
            with path.open("xb") as handle:
                handle.write(text.encode("utf-8"))
            sources.append(CorpusSource(document_id, version_id, path))
        corpus_path = target / "corpus.json"
        result = write_corpus_file(sources, corpus_path)
    except OSError:
        print("scratch files could not be written", file=sys.stderr)
        return 2

    reloaded = load_corpus_file(corpus_path)
    if reloaded.snapshot_id != result.corpus.snapshot_id or (
        reloaded.documents != result.corpus.documents
    ):
        print("reloaded corpus does not match the built corpus", file=sys.stderr)
        return 1

    located = locate_corpus(reloaded, QUERY, limit=LIMIT)
    summary = {
        "snapshot_id": result.corpus.snapshot_id,
        "document_count": result.corpus.document_count,
        "total_text_bytes": result.corpus.total_text_bytes,
        "serialized_bytes": result.serialized_bytes,
        "reload_matched": True,
        "locate_returned_count": located.returned_count,
        "locate_truncated": located.truncated,
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
