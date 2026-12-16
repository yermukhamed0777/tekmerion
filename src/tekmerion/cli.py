"""Command-line interface over the same verification and evaluation code."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from tekmerion._version import __version__
from tekmerion.citations.verification import CitationVerifier
from tekmerion.evaluation.runner import run_evaluation
from tekmerion.exceptions import RetrievalValidationError, TekmerionError
from tekmerion.io.json_io import (
    load_citation_payload_file,
    load_corpus_file,
    load_corpus_report_file,
    load_document_file,
    load_evaluation_dataset_file,
    load_query_string_file,
)
from tekmerion.locate import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    locate_corpus,
    locate_literal_citations,
)
from tekmerion.report import CorpusLocateReport, replay_corpus_report

CLI_SCHEMA_VERSION = "1.0"
EXIT_OK = 0
EXIT_VERIFICATION_FAILED = 1
EXIT_INVALID_INPUT = 2


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tekmerion",
        description=(
            "Deterministic citation verification, exact literal location, "
            "ordered corpus search, and synthetic evaluation. This tool does "
            "not assess semantic support or factual truth."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    verify_parser = commands.add_parser(
        "verify",
        help="verify one citation against one document",
    )
    verify_parser.add_argument("document", metavar="DOCUMENT", help="document JSON file")
    verify_parser.add_argument("citation", metavar="CITATION", help="citation JSON file")

    locate_parser = commands.add_parser(
        "locate",
        help="locate exact literal spans in one document",
    )
    locate_parser.add_argument(
        "document",
        metavar="DOCUMENT",
        help="document JSON file",
    )
    locate_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )
    locate_parser.add_argument(
        "--limit",
        metavar="N",
        default=None,
        help=(f"maximum reported hits from 1 through {MAX_LIMIT} (default {DEFAULT_LIMIT})"),
    )

    corpus_parser = commands.add_parser(
        "locate-corpus",
        help="locate exact literal spans in an ordered document corpus",
    )
    corpus_parser.add_argument(
        "corpus",
        metavar="CORPUS",
        help="corpus JSON file",
    )
    corpus_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )
    corpus_parser.add_argument(
        "--limit",
        metavar="N",
        default=None,
        help=(f"maximum reported hits from 1 through {MAX_LIMIT} (default {DEFAULT_LIMIT})"),
    )

    export_parser = commands.add_parser(
        "export-report",
        help="export a versioned bounded corpus-search report",
    )
    export_parser.add_argument("corpus", metavar="CORPUS", help="corpus JSON file")
    export_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )
    export_parser.add_argument(
        "--limit",
        metavar="N",
        default=None,
        help=(f"maximum reported hits from 1 through {MAX_LIMIT} (default {DEFAULT_LIMIT})"),
    )
    export_parser.add_argument(
        "--output",
        required=True,
        metavar="FILE",
        help="new report JSON file (must not already exist)",
    )

    replay_parser = commands.add_parser(
        "replay-report",
        help="replay a bounded corpus report using local inputs",
    )
    replay_parser.add_argument(
        "report",
        metavar="REPORT",
        help="corpus report JSON file",
    )
    replay_parser.add_argument("corpus", metavar="CORPUS", help="corpus JSON file")
    replay_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )

    evaluate_parser = commands.add_parser(
        "evaluate",
        help="run a deterministic evaluation dataset",
    )
    evaluate_parser.add_argument("dataset", metavar="DATASET", help="dataset JSON file")
    return parser


def _emit(payload: dict[str, object], *, stream: TextIO | None = None) -> None:
    target = sys.stdout if stream is None else stream
    print(
        json.dumps(payload, ensure_ascii=True, indent=2, allow_nan=False),
        file=target,
    )


def _success(command: str) -> dict[str, object]:
    return {
        "schema_version": CLI_SCHEMA_VERSION,
        "kind": "tekmerion.cli_result",
        "command": command,
    }


def _error(command: str | None, exc: Exception) -> dict[str, object]:
    return {
        "schema_version": CLI_SCHEMA_VERSION,
        "kind": "tekmerion.cli_error",
        "command": command,
        "error_type": type(exc).__name__,
        "message": str(exc),
    }


def _run_verify(document_path: str, citation_path: str) -> int:
    document = load_document_file(document_path)
    citation_payload = load_citation_payload_file(citation_path)
    result = CitationVerifier().verify(
        document=document,
        citation=citation_payload,
    )
    payload = _success("verify")
    payload["result"] = result.to_dict()
    _emit(payload)
    return EXIT_OK if result.is_exact_match else EXIT_VERIFICATION_FAILED


def _run_evaluate(dataset_path: str) -> int:
    dataset = load_evaluation_dataset_file(dataset_path)
    report = run_evaluation(dataset)
    payload = _success("evaluate")
    payload["report"] = report.to_dict()
    _emit(payload)
    return EXIT_OK if report.all_cases_as_expected else EXIT_VERIFICATION_FAILED


def _parse_limit(token: str | None) -> int:
    if token is None:
        return DEFAULT_LIMIT
    if not token.isascii() or not token.isdigit():
        raise RetrievalValidationError(f"limit must be an integer from 1 through {MAX_LIMIT}.")
    try:
        value = int(token, 10)
    except (ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            f"limit must be an integer from 1 through {MAX_LIMIT}."
        ) from exc
    if not 1 <= value <= MAX_LIMIT:
        raise RetrievalValidationError(f"limit must be an integer from 1 through {MAX_LIMIT}.")
    return value


def _run_locate(document_path: str, query_path: str, limit_token: str | None) -> int:
    limit = _parse_limit(limit_token)
    try:
        document = load_document_file(document_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "document must be a readable Tekmerion document JSON file."
        ) from exc
    try:
        query = load_query_string_file(query_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError("query file must be a readable JSON string.") from exc

    result = locate_literal_citations(document, query, limit=limit)
    payload = _success("locate")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.all_exact else EXIT_VERIFICATION_FAILED


def _run_locate_corpus(
    corpus_path: str,
    query_path: str,
    limit_token: str | None,
) -> int:
    limit = _parse_limit(limit_token)
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        query = load_query_string_file(query_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError("query file must be a readable JSON string.") from exc

    result = locate_corpus(corpus, query, limit=limit)
    payload = _success("locate-corpus")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.all_exact else EXIT_VERIFICATION_FAILED


def _run_export_report(
    corpus_path: str,
    query_path: str,
    limit_token: str | None,
    output_path: str,
) -> int:
    limit = _parse_limit(limit_token)
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        query = load_query_string_file(query_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError("query file must be a readable JSON string.") from exc

    result = locate_corpus(corpus, query, limit=limit)
    report = CorpusLocateReport.from_result(result, requested_limit=limit)
    report_bytes = report.to_bytes()
    try:
        with Path(output_path).open("xb") as handle:
            handle.write(report_bytes)
    except FileExistsError as exc:
        raise RetrievalValidationError(
            "report output path already exists; refusing to overwrite it."
        ) from exc
    except OSError as exc:
        raise RetrievalValidationError("report output must be a new writable file.") from exc

    payload = _success("export-report")
    payload.update(
        {
            "report_kind": report.kind,
            "report_schema_version": report.schema_version,
            "algorithm": report.algorithm,
            "algorithm_version": report.algorithm_version,
            "snapshot_id": report.snapshot_id,
            "requested_limit": report.requested_limit,
            "returned_count": report.returned_count,
            "truncated": report.truncated,
            "all_exact": result.all_exact,
        }
    )
    _emit(payload)
    return EXIT_OK


def _run_replay_report(
    report_path: str,
    corpus_path: str,
    query_path: str,
) -> int:
    try:
        report = load_corpus_report_file(report_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "report file must be a readable Tekmerion corpus report JSON file."
        ) from exc
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        query = load_query_string_file(query_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError("query file must be a readable JSON string.") from exc

    replay = replay_corpus_report(report, corpus, query)
    payload = _success("replay-report")
    payload.update(replay.to_dict())
    _emit(payload)
    return EXIT_OK if replay.matched else EXIT_VERIFICATION_FAILED


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            return _run_verify(args.document, args.citation)
        if args.command == "locate":
            return _run_locate(args.document, args.query_file, args.limit)
        if args.command == "locate-corpus":
            return _run_locate_corpus(args.corpus, args.query_file, args.limit)
        if args.command == "export-report":
            return _run_export_report(
                args.corpus,
                args.query_file,
                args.limit,
                args.output,
            )
        if args.command == "replay-report":
            return _run_replay_report(args.report, args.corpus, args.query_file)
        if args.command == "evaluate":
            return _run_evaluate(args.dataset)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        _emit(_error(getattr(args, "command", None), exc), stream=sys.stderr)
        return EXIT_INVALID_INPUT
    raise AssertionError(f"Unexpected command: {args.command!r}")


if __name__ == "__main__":
    sys.exit(main())
