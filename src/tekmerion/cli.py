"""Command-line interface over the same verification and evaluation code."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from tekmerion._version import __version__
from tekmerion.batch import verify_citation_batch
from tekmerion.citations.verification import CitationVerifier
from tekmerion.corpus_import import CorpusSource, write_corpus_file
from tekmerion.drift import check_citation_drift, check_citation_drift_batch
from tekmerion.evaluation.runner import run_evaluation
from tekmerion.exceptions import RetrievalValidationError, TekmerionError
from tekmerion.external_citations import (
    load_external_citation_file,
    verify_external_citation,
)
from tekmerion.io.json_io import (
    load_citation_batch_file,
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
from tekmerion.ranking import DEFAULT_LIMIT as RANK_DEFAULT_LIMIT
from tekmerion.ranking import DEFAULT_WINDOW_CODEPOINTS as RANK_DEFAULT_WINDOW_CODEPOINTS
from tekmerion.ranking import MAX_LIMIT as RANK_MAX_LIMIT
from tekmerion.ranking import MAX_WINDOW_CODEPOINTS as RANK_MAX_WINDOW_CODEPOINTS
from tekmerion.ranking import MIN_WINDOW_CODEPOINTS as RANK_MIN_WINDOW_CODEPOINTS
from tekmerion.ranking import rank_corpus
from tekmerion.report import CorpusLocateReport, replay_corpus_report
from tekmerion.span_units import verify_offset_span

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

    verify_span_parser = commands.add_parser(
        "verify-span",
        help="verify a supplied query at an explicit code-point, UTF-8, or UTF-16 span",
    )
    verify_span_parser.add_argument(
        "document",
        metavar="DOCUMENT",
        help="document JSON file",
    )
    verify_span_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )
    verify_span_parser.add_argument(
        "--unit",
        required=True,
        metavar="UNIT",
        help="offset unit: codepoint, utf8-byte, or utf16-unit",
    )
    verify_span_parser.add_argument(
        "--start",
        required=True,
        metavar="N",
        help="zero-based inclusive span start in the explicit unit",
    )
    verify_span_parser.add_argument(
        "--end",
        required=True,
        metavar="N",
        help="zero-based exclusive span end in the explicit unit",
    )

    verify_external_parser = commands.add_parser(
        "verify-external",
        help="verify a strict external citation bound to source identity",
    )
    verify_external_parser.add_argument(
        "document",
        metavar="DOCUMENT",
        help="document JSON file",
    )
    verify_external_parser.add_argument(
        "external",
        metavar="EXTERNAL",
        help="versioned tekmerion.external_citation JSON file",
    )

    verify_batch_parser = commands.add_parser(
        "verify-batch",
        help="verify a supplied citation batch against a corpus",
    )
    verify_batch_parser.add_argument("corpus", metavar="CORPUS", help="corpus JSON file")
    verify_batch_parser.add_argument(
        "batch",
        metavar="BATCH",
        help="citation batch JSON file",
    )

    drift_parser = commands.add_parser(
        "check-drift",
        help="check whether a verified quotation keeps its offsets in another version",
    )
    drift_parser.add_argument(
        "corpus",
        metavar="CORPUS",
        help="corpus JSON file containing both document versions",
    )
    drift_parser.add_argument(
        "citation",
        metavar="CITATION",
        help="versioned citation JSON file",
    )
    drift_parser.add_argument(
        "--source-ordinal",
        required=True,
        metavar="N",
        help="zero-based corpus ordinal of the citation's source document",
    )
    drift_parser.add_argument(
        "--target-ordinal",
        required=True,
        metavar="N",
        help="zero-based corpus ordinal of the comparison document",
    )
    drift_parser.add_argument(
        "--expected-snapshot",
        required=True,
        metavar="SHA256",
        help="exact expected corpus snapshot ID",
    )

    drift_batch_parser = commands.add_parser(
        "check-drift-batch",
        help="check a citation batch against one explicit target revision",
    )
    drift_batch_parser.add_argument(
        "corpus",
        metavar="CORPUS",
        help="corpus JSON file containing both document versions",
    )
    drift_batch_parser.add_argument(
        "batch",
        metavar="BATCH",
        help="versioned citation batch JSON file",
    )
    drift_batch_parser.add_argument(
        "--target-ordinal",
        required=True,
        metavar="N",
        help="zero-based corpus ordinal of the comparison document",
    )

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

    rank_parser = commands.add_parser(
        "rank-corpus",
        help="rank bounded lexical candidates in an ordered document corpus",
    )
    rank_parser.add_argument("corpus", metavar="CORPUS", help="corpus JSON file")
    rank_parser.add_argument(
        "--query-file",
        required=True,
        metavar="FILE",
        help="JSON file containing one query string",
    )
    rank_parser.add_argument(
        "--limit",
        metavar="N",
        default=None,
        help=(
            f"maximum reported hits from 1 through {RANK_MAX_LIMIT} (default {RANK_DEFAULT_LIMIT})"
        ),
    )
    rank_parser.add_argument(
        "--span-selection",
        metavar="MODE",
        default=None,
        help=(
            "representative span per document: best_passage (default) or "
            "earliest_token (previous behaviour)"
        ),
    )
    rank_parser.add_argument(
        "--window-codepoints",
        metavar="N",
        default=None,
        help=(
            f"maximum passage window width in code points from {RANK_MIN_WINDOW_CODEPOINTS} "
            f"through {RANK_MAX_WINDOW_CODEPOINTS} (default {RANK_DEFAULT_WINDOW_CODEPOINTS})"
        ),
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

    build_parser = commands.add_parser(
        "build-corpus",
        help="import explicitly listed local UTF-8 text files into a new corpus file",
        description=(
            "Read the listed regular local files in order and write a new versioned "
            "tekmerion.corpus JSON file. The output contains the entire original text "
            "and identifiers. No globs, URLs, network paths, directories, recursion, "
            "PDF extraction, or metadata inference are used, and paths are never "
            "stored. Text is exact strict UTF-8: newlines, whitespace, and a leading "
            "U+FEFF code point are preserved (a UTF-8 BOM becomes text at offset 0)."
        ),
        epilog=(
            "The output path must be new; existing files, including input files, are "
            "never overwritten."
        ),
    )
    build_parser.add_argument(
        "--document",
        dest="documents",
        action="append",
        nargs=3,
        required=True,
        metavar=("ID", "VERSION", "PATH"),
        help="ordered document_id, version_id, and local UTF-8 text file; repeat per document",
    )
    build_parser.add_argument(
        "--output",
        required=True,
        metavar="FILE",
        help="new corpus JSON file to create exclusively",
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


def _run_verify_span(
    document_path: str,
    query_path: str,
    unit: str,
    start_token: str,
    end_token: str,
) -> int:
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
    start = _parse_ordinal_token(start_token, "start")
    end = _parse_ordinal_token(end_token, "end")
    result = verify_offset_span(
        document,
        query,
        unit=unit,
        start=start,
        end=end,
    )
    payload = _success("verify-span")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.is_exact_match else EXIT_VERIFICATION_FAILED


def _run_verify_external(document_path: str, external_path: str) -> int:
    try:
        document = load_document_file(document_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "document must be a readable Tekmerion document JSON file."
        ) from exc
    try:
        external = load_external_citation_file(external_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "external citation file must be a readable Tekmerion external citation JSON file."
        ) from exc
    result = verify_external_citation(document, external)
    payload = _success("verify-external")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.is_exact_match else EXIT_VERIFICATION_FAILED


def _run_verify_batch(corpus_path: str, batch_path: str) -> int:
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        batch = load_citation_batch_file(batch_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "citation batch file must be a readable Tekmerion citation batch JSON file."
        ) from exc
    result = verify_citation_batch(corpus, batch)
    payload = _success("verify-batch")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.all_exact else EXIT_VERIFICATION_FAILED


def _parse_ordinal_token(token: str, name: str) -> int:
    try:
        return int(token, 10)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{name} must be a zero-based integer.") from exc


def _run_check_drift(
    corpus_path: str,
    citation_path: str,
    source_token: str,
    target_token: str,
    expected_snapshot: str,
) -> int:
    source_ordinal = _parse_ordinal_token(source_token, "source_ordinal")
    target_ordinal = _parse_ordinal_token(target_token, "target_ordinal")
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        citation = load_citation_payload_file(citation_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "citation file must be a readable Tekmerion citation JSON file."
        ) from exc
    result = check_citation_drift(
        corpus,
        citation,
        source_ordinal=source_ordinal,
        target_ordinal=target_ordinal,
        expected_snapshot_id=expected_snapshot,
    )
    payload = _success("check-drift")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.unchanged else EXIT_VERIFICATION_FAILED


def _run_check_drift_batch(
    corpus_path: str,
    batch_path: str,
    target_token: str,
) -> int:
    target_ordinal = _parse_ordinal_token(target_token, "target_ordinal")
    try:
        corpus = load_corpus_file(corpus_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "corpus file must be a readable Tekmerion corpus JSON file."
        ) from exc
    try:
        batch = load_citation_batch_file(batch_path)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "citation batch file must be a readable Tekmerion citation batch JSON file."
        ) from exc
    result = check_citation_drift_batch(
        corpus,
        batch,
        target_ordinal=target_ordinal,
    )
    payload = _success("check-drift-batch")
    payload.update(result.to_dict())
    _emit(payload)
    return EXIT_OK if result.all_unchanged else EXIT_VERIFICATION_FAILED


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


def _parse_window_codepoints(token: str | None) -> int:
    if token is None:
        return RANK_DEFAULT_WINDOW_CODEPOINTS
    if not token.isascii() or not token.isdigit():
        raise RetrievalValidationError(
            "window-codepoints must be an integer from "
            f"{RANK_MIN_WINDOW_CODEPOINTS} through {RANK_MAX_WINDOW_CODEPOINTS}."
        )
    try:
        value = int(token, 10)
    except (ValueError, OverflowError) as exc:
        raise RetrievalValidationError(
            "window-codepoints must be an integer from "
            f"{RANK_MIN_WINDOW_CODEPOINTS} through {RANK_MAX_WINDOW_CODEPOINTS}."
        ) from exc
    if not RANK_MIN_WINDOW_CODEPOINTS <= value <= RANK_MAX_WINDOW_CODEPOINTS:
        raise RetrievalValidationError(
            "window-codepoints must be an integer from "
            f"{RANK_MIN_WINDOW_CODEPOINTS} through {RANK_MAX_WINDOW_CODEPOINTS}."
        )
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


def _run_rank_corpus(
    corpus_path: str,
    query_path: str,
    limit_token: str | None,
    span_selection_token: str | None = None,
    window_codepoints_token: str | None = None,
) -> int:
    limit = RANK_DEFAULT_LIMIT if limit_token is None else _parse_limit(limit_token)
    window_codepoints = _parse_window_codepoints(window_codepoints_token)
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
    if span_selection_token is None:
        result = rank_corpus(corpus, query, limit=limit, window_codepoints=window_codepoints)
    else:
        result = rank_corpus(
            corpus,
            query,
            limit=limit,
            span_selection=span_selection_token,
            window_codepoints=window_codepoints,
        )
    payload = _success("rank-corpus")
    fields = result.to_dict()
    fields["result_kind"] = fields.pop("kind")
    fields["result_schema_version"] = fields.pop("schema_version")
    payload.update(fields)
    _emit(payload)
    return EXIT_OK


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


def _run_build_corpus(
    raw_documents: Sequence[Sequence[str]],
    output_path: str,
) -> int:
    sources = tuple(
        CorpusSource(
            document_id=entry[0],
            version_id=entry[1],
            path=entry[2],
        )
        for entry in raw_documents
    )
    result = write_corpus_file(sources, output_path)
    payload = _success("build-corpus")
    payload.update(result.to_dict())
    payload["output_created"] = True
    _emit(payload)
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    args = _parser().parse_args(argv)
    try:
        if args.command == "verify":
            return _run_verify(args.document, args.citation)
        if args.command == "verify-span":
            return _run_verify_span(
                args.document,
                args.query_file,
                args.unit,
                args.start,
                args.end,
            )
        if args.command == "verify-external":
            return _run_verify_external(args.document, args.external)
        if args.command == "verify-batch":
            return _run_verify_batch(args.corpus, args.batch)
        if args.command == "check-drift":
            return _run_check_drift(
                args.corpus,
                args.citation,
                args.source_ordinal,
                args.target_ordinal,
                args.expected_snapshot,
            )
        if args.command == "check-drift-batch":
            return _run_check_drift_batch(
                args.corpus,
                args.batch,
                args.target_ordinal,
            )
        if args.command == "locate":
            return _run_locate(args.document, args.query_file, args.limit)
        if args.command == "rank-corpus":
            return _run_rank_corpus(
                args.corpus,
                args.query_file,
                args.limit,
                args.span_selection,
                args.window_codepoints,
            )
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
        if args.command == "build-corpus":
            return _run_build_corpus(args.documents, args.output)
    except (TekmerionError, OSError, UnicodeError, ValueError, OverflowError) as exc:
        _emit(_error(getattr(args, "command", None), exc), stream=sys.stderr)
        return EXIT_INVALID_INPUT
    raise AssertionError(f"Unexpected command: {args.command!r}")


if __name__ == "__main__":
    sys.exit(main())
