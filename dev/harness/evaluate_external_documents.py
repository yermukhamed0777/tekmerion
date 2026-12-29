#!/usr/bin/env python3
"""External-citation evaluation harness for Tekmerion's ``verify-external`` CLI.

Runs the published CLI as a subprocess over real documents, with pre-declared
expected outcomes, twice from frozen inputs, and writes the evaluation
artifacts (source manifest, cases, expectations, actuals, discrepancies,
report, checksums).

Nothing here mutates the documents, the package, or the environment: sources
are copied/read-only, every CLI invocation is read-only, and outputs go to a
fresh directory.

Usage:
    python evaluate_external_documents.py --out .logs/tekmerion-ev3-recovery-<id>
    python evaluate_external_documents.py --out ... --runs 2 --per-doc 12
    python evaluate_external_documents.py --out ... --skip-download
# --skip-download uses only cached sources and fails if any source is missing.
"""

from __future__ import annotations

import argparse
import hashlib
import html as html_mod
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

EXIT_OK = 0
EXIT_VERIFY_FAILED = 1
EXIT_INVALID_INPUT = 2

SCHEMA_VERSION = "1.0"
KIND_DOCUMENT = "tekmerion.document"
KIND_CITATION = "tekmerion.external_citation"

# Real, publicly reusable documents. Each source is fetched once and cached
# under --sources-dir ({id}.txt, or .json for the Wikisource API); `url` is
# the provenance record and `license` is what the source states.
DEFAULT_SOURCES = [
    {
        "id": "war-and-peace-gutenberg-2600",
        "title": "War and Peace (Project Gutenberg #2600)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/2600/pg2600.txt",
        "sha256": "2d5bb2ad5f422765e714617e21fa31bbaf8958aa79682c86fca6660fcc5d1b2b",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "pride-and-prejudice-gutenberg-1342",
        "title": "Pride and Prejudice (Project Gutenberg #1342)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/1342/pg1342.txt",
        "sha256": "db9ada266958b1876bb95abedc2e9531813daafcb2ff9c6cf1218d1bfe856883",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "crime-and-punishment-gutenberg-2554",
        "title": "Crime and Punishment (Project Gutenberg #2554)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/2554/pg2554.txt",
        "sha256": "4a84a709a6e355f5fa555c7276c8a90125eb9d06f63bc8663410c3d1297eb688",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "a-tale-of-two-cities-gutenberg-98",
        "title": "A Tale of Two Cities (Project Gutenberg #98)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/98/pg98.txt",
        "sha256": "d54c2b80d40a40b982cd88852c6180bb944d95acdb028af3d0e01a1750681784",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "frankenstein-gutenberg-84",
        "title": "Frankenstein; or, The Modern Prometheus (Project Gutenberg #84)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/84/pg84.txt",
        "sha256": "2b97b7f8aad508649481d8dd4f6b54f9b965ddb3ba634e9151c815f537b49e42",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "alice-in-wonderland-gutenberg-11",
        "title": "Alice's Adventures in Wonderland (Project Gutenberg #11)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/11/pg11.txt",
        "sha256": "01b38ea4c710a84bc18d0bd41271a5a1a92b94e97b2812f4dece97d4a694725e",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "through-the-looking-glass-gutenberg-12",
        "title": "Through the Looking-Glass (Project Gutenberg #12)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/12/pg12.txt",
        "sha256": "e40a38f5da841f9fb6acc557355c447b7c2ccb56a208caf5fcf2b05081f14d42",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "heart-of-darkness-gutenberg-219",
        "title": "Heart of Darkness (Project Gutenberg #219)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/219/pg219.txt",
        "sha256": "1bcdf0a1ac611dd6b70a20d100a07085754da4e90a949d6031717b86cd6d020a",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "adventures-of-sherlock-holmes-gutenberg-1661",
        "title": "The Adventures of Sherlock Holmes (Project Gutenberg #1661)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/1661/pg1661.txt",
        "sha256": "922e2a12ccb43a4c9544c260b2166c6ad2097aeb5957faeee113f173bb857cd0",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "the-island-of-doctor-moreau-gutenberg-159",
        "title": "The Island of Doctor Moreau (Project Gutenberg #159)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/159/pg159.txt",
        "sha256": "6085aef7b293dc0935974736f71e84c86952d5cb4cbad977fde942ffeba98a31",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "oliver-twist-gutenberg-730",
        "title": "Oliver Twist (Project Gutenberg #730)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/730/pg730.txt",
        "sha256": "6c37f41a8a253e95eba0f990f61cf60ac2e6d625c306c13027672d67885a6b6a",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "jane-eyre-gutenberg-1260",
        "title": "Jane Eyre (Project Gutenberg #1260)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/1260/pg1260.txt",
        "sha256": "13414dee2951c3ee731d76d2ffd822016b2479c892162760c5d0eb2aa5fa7631",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "a-modest-proposal-gutenberg-1080",
        "title": "A Modest Proposal (Project Gutenberg #1080)",
        "language": "en",
        "url": "https://www.gutenberg.org/cache/epub/1080/pg1080.txt",
        "sha256": "331340f2ada84a7f79d756a344f6ce7d78026cd1d2359d33f79ca4a13d9f1519",
        "license": "Public domain (Project Gutenberg; no restrictions)",
    },
    {
        "id": "war-and-peace-ru-wikisource",
        "title": "Война и мир (Толстой), ru.wikisource.org",
        "language": "ru",
        "wiki": {
            "site": "ru.wikisource.org",
            "title": "Война и мир (Толстой)",
            "oldid": 5853286,
            "disable_limit_report": True,
        },
        "url": "https://ru.wikisource.org/wiki/Война_и_мир_(Толстой)",
        "sha256": "b9ebc6ff70acb4025fa4eb2c6c64ec7808492be8490f3765e41c7c70f6f21836",
        "license": "Public domain (author died 1910; more than 70 years ago)",
    },
    {
        "id": "anna-karenina-ru-wikisource",
        "title": "Анна Каренина (Толстой), ru.wikisource.org",
        "language": "ru",
        "wiki": {
            "site": "ru.wikisource.org",
            "title": "Анна Каренина (Толстой)",
            "oldid": 3829834,
            "disable_limit_report": True,
        },
        "url": "https://ru.wikisource.org/wiki/Анна_Каренина_(Толстой)",
        "sha256": "f2e91e83a039dd89d8796031ca7d53b594aa58ea6117ea8b45fbbf9254758754",
        "license": "Public domain (author died 1910; more than 70 years ago)",
    },
    {
        "id": "abai-qunanbayev-kk-wikipedia",
        "title": "Абай Құнанбаев, kk.wikipedia.org",
        "language": "kk",
        "wiki": {
            "site": "kk.wikipedia.org",
            "title": "Абай Құнанбайұлы",
            "oldid": 3715287,
            "disable_limit_report": True,
        },
        "url": "https://kk.wikipedia.org/wiki/Абай_Құнанбайұлы",
        "sha256": "98356bda191c6ee0f1af91c182d30033ea3cc3e3992474a6272be71d7fbe9440",
        "license": "CC BY-SA 4.0 (kk.wikipedia.org; attribution required)",
    },
    {
        "id": "kazakhstan-kk-wikipedia",
        "title": "Қазақстан, kk.wikipedia.org",
        "language": "kk",
        "wiki": {
            "site": "kk.wikipedia.org",
            "title": "Қазақстан",
            "oldid": 3714648,
            "disable_limit_report": True,
        },
        "url": "https://kk.wikipedia.org/wiki/Қазақстан",
        "sha256": "8a6094094a2cac5e90f2acf723706e8f2d70b288a80c55c4f8dcbd11d490ad7e",
        "license": "CC BY-SA 4.0 (kk.wikipedia.org; attribution required)",
    },
]


LOCAL_FIXTURE_SOURCES = [
    {
        "id": "fixture-en-deterministic",
        "title": "Tekmerion Deterministic English Fixture",
        "language": "en",
        "path": "fixtures/fixture_en.txt",
        "url": "local://dev/harness/fixtures/fixture_en.txt",
        "sha256": "d01eb6d342ac4717c9cf97926c9db358f9210406c5a3c76fb37280a7fcb13bda",
        "license": "CC0 1.0 / Synthetic repository test fixture (no restrictions)",
    },
    {
        "id": "fixture-ru-cyrillic",
        "title": "Tekmerion Deterministic Russian Fixture",
        "language": "ru",
        "path": "fixtures/fixture_ru.txt",
        "url": "local://dev/harness/fixtures/fixture_ru.txt",
        "sha256": "8ffb89f0a94b5e5c32956898e492c6ed4b499cd3dcff475624f20f6203c7cabb",
        "license": "CC0 1.0 / Synthetic repository test fixture (no restrictions)",
    },
    {
        "id": "fixture-kk-cyrillic",
        "title": "Tekmerion Deterministic Kazakh Fixture",
        "language": "kk",
        "path": "fixtures/fixture_kk.txt",
        "url": "local://dev/harness/fixtures/fixture_kk.txt",
        "sha256": "54252d20effb95bdd763de92046dd6493d3e2f3fadf779f82f19747f2ca5e293",
        "license": "CC0 1.0 / Synthetic repository test fixture (no restrictions)",
    },
]

# Offset units the CLI accepts, and the conversions used for expectations.
UNITS = ("codepoint", "utf8-byte", "utf16-unit")


def default_python() -> str:
    here = Path(__file__).resolve().parent
    for candidate in (
        here / ".venv" / "Scripts" / "python.exe",
        here / ".venv" / "bin" / "python",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def cli_version(python: str) -> tuple[str, str]:
    try:
        proc = subprocess.run(
            [
                python,
                "-c",
                (
                    "import tekmerion; print(getattr(tekmerion, '__version__', 'unknown')); "
                    "print(getattr(tekmerion, '__file__', 'unknown'))"
                ),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
        lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
        return (lines[0] if lines else "unknown"), (lines[1] if len(lines) > 1 else "unknown")
    except Exception:  # noqa: BLE001  # probe telemetry: report unknowns, never fail
        return "unknown", "unknown"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _verify_source_bytes(spec: dict, raw: bytes) -> None:
    """Fail loudly when a cached or downloaded source drifts from its pin.

    The sha256 field records the exact bytes this harness was validated against. A
    mismatch means upstream changed (or the cache is corrupt); regenerating the
    pin is a reviewed change, never automatic.
    """
    expected = spec.get("sha256")
    if not expected:
        return
    actual = sha256_bytes(raw)
    if actual != expected:
        raise ValueError(
            f"source {spec['id']} does not match its pinned SHA-256 "
            f"(expected {expected}, got {actual})"
        )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utf8_len(s: str) -> int:
    return len(s.encode("utf-8"))


def utf16_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def cp_to_utf8(text: str, cp: int) -> int:
    """Code-point offset -> UTF-8 byte offset (independent implementation)."""
    return utf8_len(text[:cp])


def cp_to_utf16(text: str, cp: int) -> int:
    """Code-point offset -> UTF-16 code-unit offset (independent implementation)."""
    return utf16_len(text[:cp])


def find_window(text: str, offset: int, min_len: int = 40, max_len: int = 400) -> tuple[int, int]:
    """Return a deterministic (start, end) slice containing text[offset].

    The returned length is always within [min_len, max_len] when the document is
    at least min_len characters long; otherwise the whole document is returned.
    """
    n = len(text)
    if n == 0:
        raise ValueError("empty document")
    if n <= min_len:
        return 0, n
    start = max(0, min(offset, n - min_len))
    end = min(n, start + max_len)
    # Cut back to the last sentence or line boundary inside the window when one
    # exists after the minimum length.
    cut = max(text.rfind(". ", start + min_len, end), text.rfind("\n", start + min_len, end))
    if cut > start + min_len:
        end = cut + 1
    return start, end


def altered(quote: str) -> str:
    """A quote that must not match: change one visible character."""
    if not quote:
        return quote
    for i, ch in enumerate(quote):
        replacement = "X" if ch != "X" else "Y"
        return quote[:i] + replacement + quote[i + 1 :]
    return quote + "X"


def strip_html(fragment: str) -> str:
    fragment = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.IGNORECASE)
    fragment = re.sub(r"</(p|div|li|h[1-6]|tr)>", "\n", fragment, flags=re.IGNORECASE)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    return html_mod.unescape(fragment)


def build_wiki_api_url(
    site: str,
    title: str,
    *,
    oldid: int | None = None,
    disable_limit_report: bool = False,
) -> str:
    params: dict[str, str] = {
        "action": "parse",
        "prop": "text",
        "format": "json",
        "formatversion": "2",
    }
    if oldid is not None:
        params["oldid"] = str(oldid)
    else:
        params["page"] = title
        params["redirects"] = "1"
    if disable_limit_report:
        params["disablelimitreport"] = "1"
    return f"https://{site}/w/api.php?" + urllib.parse.urlencode(params)


def fetch_wiki(
    site: str,
    title: str,
    *,
    oldid: int | None = None,
    disable_limit_report: bool = False,
) -> tuple[str, bytes]:
    url = build_wiki_api_url(site, title, oldid=oldid, disable_limit_report=disable_limit_report)
    req = urllib.request.Request(url, headers={"User-Agent": "tekmerion-evaluation/1.0 (research)"})
    raw = urllib.request.urlopen(req, timeout=60).read()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"unsupported non-JSON wiki response: {exc}") from exc
    if not isinstance(payload, dict):
        raise RuntimeError("unsupported wiki response: expected JSON object")
    if "error" in payload:
        raise RuntimeError(f"wiki api error: {payload['error']}")
    parse_obj = payload.get("parse")
    if not isinstance(parse_obj, dict) or not isinstance(parse_obj.get("text"), str):
        raise RuntimeError("unsupported wiki response: missing parse.text string")
    return strip_html(parse_obj["text"]), raw


def fetch_url(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "tekmerion-evaluation/1.0 (research)"})
    return urllib.request.urlopen(req, timeout=120).read()


def source_cache_path(spec: dict, sources_dir: Path) -> Path:
    """Local path for a spec: `path` if present, else the cache file."""
    if spec.get("path"):
        path = Path(spec["path"])
        return path if path.is_absolute() else Path(__file__).resolve().parent / path
    suffix = ".json" if "wiki" in spec else ".txt"
    return sources_dir / f"{spec['id']}{suffix}"


def load_source(spec: dict, sources_dir: Path, allow_download: bool = True) -> dict:
    """Load a source from its local `path`, cache, or URL.

    `path` is read-only source of truth and is never copied. Otherwise the
    source is read from the cache when present, or downloaded and cached when
    `allow_download` is true; with `--skip-download` a missing cache raises
    FileNotFoundError instead of fetching.
    """
    cache = source_cache_path(spec, sources_dir)
    if spec.get("path") and not cache.exists():
        raise FileNotFoundError(str(cache))
    if cache.exists():
        raw = cache.read_bytes()
        _verify_source_bytes(spec, raw)
        if "wiki" in spec:
            text = strip_html(json.loads(raw)["parse"]["text"])
        else:
            text = raw.decode("utf-8")
        return {
            "id": spec["id"],
            "title": spec["title"],
            "language": spec["language"],
            "url": spec["url"],
            "license": spec["license"],
            "retrieved_at": datetime.fromtimestamp(cache.stat().st_mtime, tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "raw_bytes": raw,
            "text": text,
        }

    if not allow_download:
        raise FileNotFoundError(str(cache))

    if "wiki" in spec:
        text, raw = fetch_wiki(
            spec["wiki"]["site"],
            spec["wiki"]["title"],
            oldid=spec["wiki"].get("oldid"),
            disable_limit_report=bool(spec["wiki"].get("disable_limit_report", False)),
        )
    else:
        raw = fetch_url(spec["url"])
        text = raw.decode("utf-8")
    _verify_source_bytes(spec, raw)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(raw)
    return {
        "id": spec["id"],
        "title": spec["title"],
        "language": spec["language"],
        "url": spec["url"],
        "license": spec["license"],
        "retrieved_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "raw_bytes": raw,
        "text": text,
    }


def build_document(source: dict, doc_path: Path) -> dict:
    inner = {
        "document_id": source["id"],
        "text": source["text"],
        "title": source["title"],
        "language": source["language"],
        "version_id": "1",
        "content_hash": sha256_text(source["text"]),
    }
    doc = {
        "schema_version": "1.0",
        "kind": "tekmerion.document",
        "document": inner,
    }
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    return inner


def make_cases(source: dict, doc: dict, per_doc: int) -> list[dict]:
    """Build cases with pre-declared expected outcomes.

    Every case declares not only the expected status and exit code but also the
    expected reason code (for exit 0/1 outcomes), the expected CLI error class
    and message fragment (for exit 2 outcomes), and whether the CLI must report
    bounds equal to the declared offsets or must omit bounds.
    """
    text = source["text"]
    doc_id = source["id"]
    cases: list[dict] = []

    def add(
        cid,
        desc,
        quote,
        unit,
        start,
        end,
        expected_status,
        expected_exit,
        *,
        expected_reason_code=None,
        expected_error_type=None,
        expected_error_contains=None,
        bounds_mode=None,
        note="",
        overrides=None,
    ):
        if bounds_mode is None:
            bounds_mode = (
                "declared" if expected_status in ("EXACT_MATCH", "QUOTE_MISMATCH") else "absent"
            )
        case = {
            "case_id": cid,
            "source_id": doc_id,
            "description": desc,
            "quote": quote,
            "unit": unit,
            "start": start,
            "end": end,
            "expected_status": expected_status,
            "expected_exit": expected_exit,
            "expected_reason_code": expected_reason_code,
            "expected_error_type": expected_error_type,
            "expected_error_contains": expected_error_contains,
            "bounds_mode": bounds_mode,
            "note": note,
        }
        if overrides:
            case["overrides"] = overrides
        cases.append(case)

    offsets = sorted(
        {
            int(len(text) * f)
            for f in (0.03, 0.17, 0.31, 0.47, 0.63, 0.79, 0.91)
            if 0 < int(len(text) * f) < len(text)
        }
    )
    windows = [find_window(text, off) for off in offsets]
    # Trim to the requested per-document window budget while keeping coverage.
    windows = windows[: max(1, per_doc // 3)]

    exact_spans: list[tuple[int, int, str]] = []
    seen_spans: set[tuple[int, int]] = set()
    for start, end in windows:
        if (start, end) in seen_spans:
            continue
        quote = text[start:end]
        if not (40 <= len(quote) <= 400):
            continue
        seen_spans.add((start, end))
        exact_spans.append((start, end, quote))
    if not exact_spans:
        return cases

    for idx, (start, end, quote) in enumerate(exact_spans[: max(1, per_doc // 3)]):
        prefix = f"exact-{idx + 1}"
        add(
            f"{doc_id}/{prefix}-codepoint",
            f"Exact quote, code-point offsets ({len(quote)} chars).",
            quote,
            "codepoint",
            start,
            end,
            "EXACT_MATCH",
            EXIT_OK,
            expected_reason_code="exact_source_match",
        )
        add(
            f"{doc_id}/{prefix}-utf8-byte",
            "Exact quote, UTF-8 byte offsets.",
            quote,
            "utf8-byte",
            cp_to_utf8(text, start),
            cp_to_utf8(text, end),
            "EXACT_MATCH",
            EXIT_OK,
            expected_reason_code="exact_source_match",
        )
        add(
            f"{doc_id}/{prefix}-utf16-unit",
            "Exact quote, UTF-16 code-unit offsets.",
            quote,
            "utf16-unit",
            cp_to_utf16(text, start),
            cp_to_utf16(text, end),
            "EXACT_MATCH",
            EXIT_OK,
            expected_reason_code="exact_source_match",
        )

    # First exact span also carries the negative/identity cases.
    base_start, base_end, base_quote = exact_spans[0]
    add(
        f"{doc_id}/altered-quote-codepoint",
        "Quote with one character changed, correct identity and offsets.",
        altered(base_quote),
        "codepoint",
        base_start,
        base_end,
        "QUOTE_MISMATCH",
        EXIT_VERIFY_FAILED,
        expected_reason_code="quoted_text_differs_from_source",
    )
    add(
        f"{doc_id}/wrong-content-hash",
        "Correct span/quote but a different SHA-256.",
        base_quote,
        "codepoint",
        base_start,
        base_end,
        "VERSION_MISMATCH",
        EXIT_VERIFY_FAILED,
        expected_reason_code="document_hash_mismatch",
        note="reason: document hash mismatch",
        overrides={"document_hash": "0" * 64},
    )
    add(
        f"{doc_id}/wrong-document-version",
        "Correct span/quote/hash but a different version id.",
        base_quote,
        "codepoint",
        base_start,
        base_end,
        "VERSION_MISMATCH",
        EXIT_VERIFY_FAILED,
        expected_reason_code="document_version_mismatch",
        note="reason: version mismatch",
        overrides={"document_version": "999"},
    )
    add(
        f"{doc_id}/wrong-document-id",
        "Correct span/quote/hash/version but a different document id.",
        base_quote,
        "codepoint",
        base_start,
        base_end,
        "DOCUMENT_NOT_FOUND",
        EXIT_VERIFY_FAILED,
        expected_reason_code="document_id_mismatch",
        note="reason: document not found",
        overrides={"document_id": doc_id + "-wrong"},
    )

    # Invalid span cases: valid identity, malformed offsets -> exit 2.
    add(
        f"{doc_id}/invalid-negative-start",
        "Negative start offset.",
        base_quote,
        "codepoint",
        -1,
        base_end,
        "INVALID_SPAN",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="non-negative",
    )
    add(
        f"{doc_id}/invalid-end-before-start",
        "End offset before start offset.",
        base_quote,
        "codepoint",
        base_end + 1,
        base_end,
        "INVALID_SPAN",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="must not be smaller",
    )
    add(
        f"{doc_id}/invalid-empty-span",
        "Zero-length span (start == end).",
        base_quote,
        "codepoint",
        base_start,
        base_start,
        "INVALID_SPAN",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="non-empty span",
    )
    add(
        f"{doc_id}/invalid-out-of-range",
        "End offset beyond the document length.",
        base_quote,
        "codepoint",
        base_start,
        len(text) + 1000,
        "INVALID_SPAN",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="extends beyond the document",
    )

    # UTF-8 offset landing inside a multi-byte character.
    for i, ch in enumerate(text):
        if len(ch.encode("utf-8")) > 1:
            inside_utf8 = cp_to_utf8(text, i) + 1
            if inside_utf8 < len(text.encode("utf-8")):
                add(
                    f"{doc_id}/invalid-utf8-inside-character",
                    "UTF-8 byte offset inside a multi-byte character.",
                    base_quote,
                    "utf8-byte",
                    inside_utf8,
                    min(len(text.encode("utf-8")), inside_utf8 + 10),
                    "INVALID_SPAN",
                    EXIT_INVALID_INPUT,
                    expected_error_type="RetrievalValidationError",
                    expected_error_contains="falls inside a character",
                )
                break

    # UTF-16 offset inside a surrogate pair (only when the text has astral chars).
    for i, ch in enumerate(text):
        if ord(ch) > 0xFFFF:
            inside_utf16 = cp_to_utf16(text, i) + 1
            if inside_utf16 < utf16_len(text):
                add(
                    f"{doc_id}/invalid-utf16-inside-surrogate",
                    "UTF-16 offset inside a surrogate pair.",
                    base_quote,
                    "utf16-unit",
                    inside_utf16,
                    min(utf16_len(text), inside_utf16 + 10),
                    "INVALID_SPAN",
                    EXIT_INVALID_INPUT,
                    expected_error_type="RetrievalValidationError",
                    expected_error_contains="falls inside a character",
                )
                break

    # Offsets are valid but the quote does not match that span. Shift the span
    # by one code point when that stays inside the document; very short
    # documents whose base window covers the whole text skip this case.
    shifted_start = base_start + 1
    shifted_end = base_end + 1
    if shifted_end > len(text):
        shifted_start = base_start - 1
        shifted_end = base_end - 1
    if (
        shifted_start >= 0
        and shifted_end <= len(text)
        and text[shifted_start:shifted_end] != base_quote
    ):
        add(
            f"{doc_id}/shifted-bounds",
            "Quote is exact, but the span is shifted by one code point.",
            base_quote,
            "codepoint",
            shifted_start,
            shifted_end,
            "QUOTE_MISMATCH",
            EXIT_VERIFY_FAILED,
            expected_reason_code="quoted_text_differs_from_source",
        )
    add(
        f"{doc_id}/truncated-quote",
        "Quote is a prefix of the span, offsets span more text.",
        base_quote[: max(1, len(base_quote) // 2)],
        "codepoint",
        base_start,
        base_end,
        "QUOTE_MISMATCH",
        EXIT_VERIFY_FAILED,
        expected_reason_code="quoted_text_differs_from_source",
    )

    # Line-ending sensitivity (only when the text contains CRLF).
    if "\r\n" in base_quote:
        add(
            f"{doc_id}/line-ending-lf",
            "Quote with CRLF replaced by LF (must not match).",
            base_quote.replace("\r\n", "\n"),
            "codepoint",
            base_start,
            base_end,
            "QUOTE_MISMATCH",
            EXIT_VERIFY_FAILED,
            expected_reason_code="quoted_text_differs_from_source",
        )

    # Malformed citations: empty quote / unknown unit -> exit 2.
    add(
        f"{doc_id}/malformed-empty-quote",
        "Empty quote.",
        "",
        "codepoint",
        base_start,
        base_end,
        "MALFORMED_CITATION",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="readable Tekmerion external citation JSON file",
    )
    add(
        f"{doc_id}/malformed-unknown-unit",
        "Unknown offset unit.",
        base_quote,
        "utf32-code-unit",
        base_start,
        base_end,
        "MALFORMED_CITATION",
        EXIT_INVALID_INPUT,
        expected_error_type="RetrievalValidationError",
        expected_error_contains="readable Tekmerion external citation JSON file",
    )

    # Keep the budget stable and deterministic.
    return cases[: per_doc * 3] if len(cases) > per_doc * 3 else cases


def run_cli(python: str, doc_path: Path, cit_path: Path) -> dict:
    proc = subprocess.run(
        [
            python,
            "-m",
            "tekmerion.cli",
            "verify-external",
            str(doc_path),
            str(cit_path),
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    payload = None
    for stream in (proc.stdout, proc.stderr):
        text = (stream or "").strip()
        if not text:
            continue
        try:
            payload = json.loads(text)
            break
        except json.JSONDecodeError:
            continue
    return {
        "exit_code": proc.returncode,
        "stdout": (proc.stdout or "")[:4000],
        "stderr": (proc.stderr or "")[:2000],
        "payload": payload,
    }


def extract(result: dict, unit: str | None = None) -> dict:
    """Normalise a CLI payload to kind/status/reason/exit/bounds/error fields."""
    payload = result.get("payload")
    out = {
        "exit_code": result["exit_code"],
        "kind": None,
        "status": None,
        "reason_code": None,
        "error_type": None,
        "error_message": None,
        "bounds": None,
    }
    if not isinstance(payload, dict):
        out["parse_error"] = (result.get("stderr") or result.get("stdout") or "")[:500]
        return out
    out["kind"] = payload.get("kind")
    out["status"] = payload.get("status")
    out["reason_code"] = payload.get("reason_code")
    out["error_type"] = payload.get("error_type")
    out["error_message"] = payload.get("message")
    bounds = payload.get("bounds")
    if unit and isinstance(bounds, dict) and isinstance(bounds.get(unit), dict):
        bounds = bounds[unit]
    if not isinstance(bounds, dict) and isinstance(payload.get("result"), dict):
        bounds = payload["result"].get("bounds")
    if isinstance(bounds, dict):
        out["bounds"] = {
            "start": bounds.get("start"),
            "end": bounds.get("end"),
            "unit": bounds.get("unit", unit),
        }
    elif isinstance(bounds, list) and len(bounds) >= 2:
        out["bounds"] = {"start": bounds[0], "end": bounds[1], "unit": None}
    return out


def evaluate_cases(cases: list[dict], docs: dict, workdir: Path, python: str) -> list[dict]:
    results = []
    for idx, case in enumerate(cases, 1):
        doc_path = docs[case["source_id"]]["doc_path"]
        cit_path = workdir / f"cit_{idx:05d}.json"
        envelope = {
            "schema_version": SCHEMA_VERSION,
            "kind": KIND_CITATION,
            "citation": {
                "document_id": case["source_id"],
                "document_version": "1",
                "document_hash": docs[case["source_id"]]["content_hash"],
                "quote": case["quote"],
                "unit": case["unit"],
                "start": case["start"],
                "end": case["end"],
                **case.get("overrides", {}),
            },
        }
        cit_path.write_text(
            json.dumps(envelope, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        started = time.time()
        raw = run_cli(python, doc_path, cit_path)
        elapsed = round(time.time() - started, 3)
        extracted = extract(raw, case["unit"])
        record = {
            "case_id": case["case_id"],
            "source_id": case["source_id"],
            "description": case["description"],
            "unit": case["unit"],
            "start": case["start"],
            "end": case["end"],
            "quote_length": len(case["quote"]),
            "expected_status": case["expected_status"],
            "expected_exit": case["expected_exit"],
            "expected_reason_code": case.get("expected_reason_code"),
            "expected_error_type": case.get("expected_error_type"),
            "bounds_mode": case.get("bounds_mode"),
            "note": case.get("note", ""),
            "exit_code": extracted["exit_code"],
            "kind": extracted["kind"],
            "status": extracted["status"],
            "reason_code": extracted["reason_code"],
            "error_type": extracted["error_type"],
            "error_message": extracted["error_message"],
            "bounds": extracted["bounds"],
            "stdout_tail": (raw.get("stdout") or "")[-800:],
            "stderr_tail": (raw.get("stderr") or "")[-800:],
            "elapsed_s": elapsed,
        }
        if "parse_error" in extracted:
            record["parse_error"] = extracted["parse_error"]
        results.append(record)
    return results


def classify(case: dict, actual: dict) -> str:
    """Compare one actual CLI result with its pre-declared expectation."""
    expected_status = case["expected_status"]
    expected_exit = case["expected_exit"]
    code = actual.get("exit_code")
    if code != expected_exit:
        if expected_exit == EXIT_INVALID_INPUT and code == EXIT_OK:
            return "unexpected_acceptance"
        return "execution_failure"
    if actual.get("parse_error"):
        return "execution_failure"
    if expected_exit == EXIT_INVALID_INPUT:
        # Exit 2 must be the declared safe CLI error class with the expected
        # field-specific message, not merely any failure.
        if actual.get("kind") != "tekmerion.cli_error":
            return "mismatch"
        if actual.get("error_type") != case.get("expected_error_type"):
            return "mismatch"
        fragment = case.get("expected_error_contains")
        if fragment and fragment not in (actual.get("error_message") or ""):
            return "mismatch"
        return "match"
    status = actual.get("status")
    if status is None:
        return "execution_failure"
    if status != expected_status:
        if expected_status == "EXACT_MATCH":
            return "unexpected_rejection"
        if status == "EXACT_MATCH":
            return "unexpected_acceptance"
        return "mismatch"
    expected_reason = case.get("expected_reason_code")
    if expected_reason is not None and actual.get("reason_code") != expected_reason:
        return "mismatch"
    return "match"


FAILURE_KEYS = (
    "unexpected_acceptance",
    "unexpected_rejection",
    "execution_failure",
    "mismatch",
    "nondeterministic",
    "bounds_mismatch",
    "documents_without_cases",
)


def exit_status(summary: dict) -> int:
    """Return 0 only when no failure bucket has entries."""
    return 0 if not any(summary.get(key) for key in FAILURE_KEYS) else 1


def load_source_specs(mode: str = "default", sources_file: Path | None = None) -> list[dict]:
    """Resolve source specs from a custom JSON file, local fixtures, or DEFAULT_SOURCES."""
    if sources_file is not None:
        raw = json.loads(sources_file.read_text(encoding="utf-8"))
        if not isinstance(raw, list) or not all(isinstance(item, dict) for item in raw):
            raise ValueError("sources-file must contain a JSON array of source objects")
        return raw
    if mode == "fixtures":
        return list(LOCAL_FIXTURE_SOURCES)
    if mode == "default":
        return list(DEFAULT_SOURCES)
    raise ValueError(f"unsupported sources-mode: {mode}")


def check_live_drift(specs: list[dict]) -> dict:
    """Probe live sources without mutating pins or accepting drifted bytes."""
    entries = []
    matched = drifted = errors = 0
    for spec in specs:
        expected = spec.get("sha256")
        try:
            if spec.get("path"):
                fp = source_cache_path(spec, Path("."))
                raw = fp.read_bytes()
            elif "wiki" in spec:
                _, raw = fetch_wiki(
                    spec["wiki"]["site"],
                    spec["wiki"]["title"],
                    oldid=spec["wiki"].get("oldid"),
                    disable_limit_report=bool(spec["wiki"].get("disable_limit_report", False)),
                )
            else:
                raw = fetch_url(spec["url"])
            actual = sha256_bytes(raw)
            status = "match" if (expected and actual == expected) else "drifted"
            if status == "match":
                matched += 1
            else:
                drifted += 1
            entries.append(
                {
                    "id": spec["id"],
                    "status": status,
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                    "bytes": len(raw),
                    "has_newpp_limit_report": b"NewPP limit report" in raw,
                }
            )
        except Exception as exc:  # noqa: BLE001  # drift probe records errors per source
            errors += 1
            entries.append(
                {
                    "id": spec["id"],
                    "status": "error",
                    "expected_sha256": expected,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "total": len(specs),
        "matched": matched,
        "drifted": drifted,
        "errors": errors,
        "sources": entries,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", required=True, help="output directory (must not exist)")
    ap.add_argument("--sources-dir", default="sources", help="directory for downloaded sources")
    ap.add_argument("--runs", type=int, default=2, help="number of identical runs (default 2)")
    ap.add_argument("--per-doc", type=int, default=12, help="max cases per document")
    ap.add_argument("--python", default=None, help="interpreter running the tekmerion CLI")
    ap.add_argument(
        "--skip-download",
        action="store_true",
        help="use cached sources only; fail if any source is not cached",
    )
    ap.add_argument(
        "--allow-missing-sources",
        action="store_true",
        help="run with the sources that loaded instead of failing on any unavailable source",
    )
    ap.add_argument(
        "--sources-mode",
        choices=("default", "fixtures"),
        default="default",
        help="source set: default (17 pinned external sources) or fixtures (local verified corpus)",
    )
    ap.add_argument(
        "--sources-file",
        default=None,
        help="optional path to a custom JSON array of source specs",
    )
    ap.add_argument(
        "--check-live-drift",
        action="store_true",
        help="probe selected sources for upstream SHA-256 drift without accepting drifted bytes",
    )
    args = ap.parse_args()
    specs = load_source_specs(
        mode=args.sources_mode,
        sources_file=Path(args.sources_file) if args.sources_file else None,
    )

    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        print(f"refusing to write into non-empty directory: {out}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    if args.check_live_drift:
        report = check_live_drift(specs)
        (out / "live_drift_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"live drift check: {report['matched']}/{report['total']} matched, "
            f"{report['drifted']} drifted, {report['errors']} errors"
        )
        return 0 if (report["drifted"] == 0 and report["errors"] == 0) else 1
    sources_dir = Path(args.sources_dir)
    if not sources_dir.is_absolute():
        sources_dir = Path.cwd() / sources_dir
    sources_dir.mkdir(parents=True, exist_ok=True)

    if args.skip_download:
        missing = [
            spec["id"] for spec in specs if not source_cache_path(spec, sources_dir).exists()
        ]
        if missing:
            print("--skip-download: not cached:", file=sys.stderr)
            for doc_id in missing:
                print(f"  - {doc_id}", file=sys.stderr)
            print(f"expected in: {sources_dir}", file=sys.stderr)
            return 2

    python = args.python or default_python()
    version, module = cli_version(python)

    (out / "documents").mkdir(parents=True, exist_ok=True)
    docs: dict[str, dict] = {}
    manifest_entries = []
    failures: list[str] = []
    for spec in specs:
        try:
            source = load_source(spec, sources_dir, allow_download=not args.skip_download)
        except Exception as exc:  # noqa: BLE001  # per-source failure recorded below
            failures.append(f"{spec['id']}: {type(exc).__name__}: {exc}")
            continue
        doc = build_document(source, out / "documents" / f"{spec['id']}.json")
        docs[spec["id"]] = {
            "doc_path": out / "documents" / f"{spec['id']}.json",
            "content_hash": doc["content_hash"],
            "text": source["text"],
            "source": source,
        }
        manifest_entries.append(
            {
                "document_id": spec["id"],
                "title": spec["title"],
                "language": spec["language"],
                "url": spec["url"],
                "license": spec["license"],
                "retrieved_at": source["retrieved_at"],
                "original_bytes_sha256": sha256_bytes(source["raw_bytes"]),
                "original_bytes_length": len(source["raw_bytes"]),
                "text_sha256": sha256_text(source["text"]),
                "text_length_chars": len(source["text"]),
                "text_length_utf8_bytes": utf8_len(source["text"]),
                "bom": source["raw_bytes"][:3] == b"\xef\xbb\xbf",
                "crlf": "\r\n" in source["text"],
                "non_ascii": any(ord(ch) > 127 for ch in source["text"]),
                "astral_plane": any(ord(ch) > 0xFFFF for ch in source["text"]),
            }
        )

    if failures:
        print("sources unavailable:", file=sys.stderr)
        for f in failures:
            print("  -", f, file=sys.stderr)
        if not args.allow_missing_sources:
            print(
                "refusing to run a partial evaluation; "
                "pass --allow-missing-sources to proceed anyway",
                file=sys.stderr,
            )
            return 1
    cases: list[dict] = []
    for info in docs.values():
        cases.extend(
            make_cases(info["source"], {"content_hash": info["content_hash"]}, args.per_doc)
        )

    (out / "evaluation_cases.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) + "\n" for c in cases),
        encoding="utf-8",
    )

    all_runs = []
    for run_no in range(1, args.runs + 1):
        run_dir = out / "runs" / f"run{run_no}"
        run_dir.mkdir(parents=True, exist_ok=True)
        results = evaluate_cases(cases, docs, run_dir, python)
        for r in results:
            r["run"] = run_no
        all_runs.extend(results)
        (out / "actual_results.jsonl").write_text(
            "".join(
                json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in all_runs
            ),
            encoding="utf-8",
        )
        print(f"run {run_no}: {len(results)} cases in {sum(r['elapsed_s'] for r in results):.1f}s")

    # Expected results (frozen, pre-declared) and per-run classification.
    expected = [
        {
            "case_id": c["case_id"],
            "source_id": c["source_id"],
            "expected_status": c["expected_status"],
            "expected_exit": c["expected_exit"],
            "unit": c["unit"],
            "start": c["start"],
            "end": c["end"],
        }
        for c in cases
    ]
    (out / "expected_results.jsonl").write_text(
        "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in expected),
        encoding="utf-8",
    )

    by_case: dict[str, list[dict]] = {}
    for r in all_runs:
        by_case.setdefault(r["case_id"], []).append(r)

    docs_without_cases = sorted(set(docs) - {case["source_id"] for case in cases})
    summary = {
        "distinct_documents": len(docs),
        "documents_with_cases": len(docs) - len(docs_without_cases),
        "cases": len(cases),
        "runs": args.runs,
        "by_category": {},
        "unexpected_acceptance": [],
        "unexpected_rejection": [],
        "execution_failure": [],
        "mismatch": [],
        "nondeterministic": [],
        "bounds_mismatch": [],
        "documents_without_cases": docs_without_cases,
    }
    for case in cases:
        runs = by_case.get(case["case_id"], [])
        first = runs[0] if runs else {}
        outcome = classify(case, first)
        summary["by_category"][outcome] = summary["by_category"].get(outcome, 0) + 1
        entry = {
            "case_id": case["case_id"],
            "source_id": case["source_id"],
            "expected": case["expected_status"],
            "expected_reason_code": case.get("expected_reason_code"),
            "expected_error_type": case.get("expected_error_type"),
            "actual": first.get("status"),
            "exit_code": first.get("exit_code"),
            "reason_code": first.get("reason_code"),
            "error_type": first.get("error_type"),
        }
        if outcome in (
            "unexpected_acceptance",
            "unexpected_rejection",
            "execution_failure",
            "mismatch",
        ):
            summary[outcome].append(entry)

        if len(runs) > 1:
            signatures = {
                (
                    r.get("status"),
                    r.get("exit_code"),
                    r.get("reason_code"),
                    r.get("error_type"),
                    json.dumps(r.get("bounds"), sort_keys=True),
                )
                for r in runs
            }
            if len(signatures) > 1:
                summary["nondeterministic"].append(
                    {
                        "case_id": case["case_id"],
                        "runs": [
                            {
                                "status": r.get("status"),
                                "exit_code": r.get("exit_code"),
                                "reason_code": r.get("reason_code"),
                                "bounds": r.get("bounds"),
                            }
                            for r in runs
                        ],
                    }
                )

    # Bounds agreement: exact matches and quote mismatches must echo the
    # declared offsets in the declared unit; identity failures and exit-2
    # errors must omit bounds.
    bounds_mismatch = []
    for case in cases:
        mode = case.get("bounds_mode")
        if mode is None:
            continue
        runs = by_case.get(case["case_id"], [])
        if not runs:
            continue
        actual = runs[0]
        b = actual.get("bounds")
        problem = None
        if mode == "declared":
            if b is None:
                problem = "missing"
            elif (
                b.get("start") != case["start"]
                or b.get("end") != case["end"]
                or b.get("unit") != case["unit"]
            ):
                problem = "value"
        elif mode == "absent" and b is not None:
            problem = "unexpected"
        if problem:
            bounds_mismatch.append(
                {
                    "case_id": case["case_id"],
                    "problem": problem,
                    "expected": "declared offsets" if mode == "declared" else "no bounds",
                    "declared": [case["start"], case["end"]],
                    "actual": None if b is None else [b.get("start"), b.get("end")],
                    "unit": case["unit"],
                    "exit_code": actual.get("exit_code"),
                }
            )
    summary["bounds_mismatch"] = bounds_mismatch

    (out / "discrepancies.json").write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "summary": {
                    "distinct_documents": summary["distinct_documents"],
                    "documents_with_cases": summary["documents_with_cases"],
                    "cases": summary["cases"],
                    "runs": summary["runs"],
                    "by_category": summary["by_category"],
                },
                **{key: summary[key] for key in FAILURE_KEYS},
                "source_failures": failures,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (out / "source_manifest.json").write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "hash_algorithm": "sha256",
                "hash_convention": (
                    "SHA-256 over UTF-8 bytes of the original text; "
                    "no normalization, newline conversion, or BOM removal."
                ),
                "documents": manifest_entries,
                "unavailable": failures,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    # Per-language / per-unit / per-document tables for the report.
    first_by_case = {r["case_id"]: r for r in all_runs[: len(cases)]}

    def outcome_key(result: dict) -> str:
        if result.get("status"):
            return str(result["status"])
        if result.get("exit_code") == EXIT_INVALID_INPUT:
            return "exit-2-error"
        return "other"

    def breakdown(group_of_case) -> dict[str, dict[str, int]]:
        table: dict[str, dict[str, int]] = {}
        for case in cases:
            row = table.setdefault(group_of_case(case), {"cases": 0})
            row["cases"] += 1
            key = outcome_key(first_by_case.get(case["case_id"], {}))
            row[key] = row.get(key, 0) + 1
        return table

    lang = {doc_id: info["source"]["language"] for doc_id, info in docs.items()}
    lang_counts = breakdown(lambda case: lang.get(case["source_id"], "?"))
    unit_counts = breakdown(lambda case: case["unit"])
    doc_case_counts: dict[str, int] = {}
    for case in cases:
        doc_case_counts[case["source_id"]] = doc_case_counts.get(case["source_id"], 0) + 1

    report = build_report(
        out=out,
        summary=summary,
        docs=docs,
        manifest=manifest_entries,
        failures=failures,
        lang_counts=lang_counts,
        unit_counts=unit_counts,
        doc_case_counts=doc_case_counts,
        python=python,
        version=version,
        module=module,
        runs=args.runs,
        per_doc=args.per_doc,
    )
    (out / "FINAL_REPORT.md").write_text(report, encoding="utf-8")

    # Keep a copy of the exact harness revision that produced these artifacts.
    (out / "evaluate_external_documents.py").write_bytes(Path(__file__).resolve().read_bytes())

    # Checksums over every artifact except CHECKSUMS.txt itself.
    targets = [
        "evaluate_external_documents.py",
        "source_manifest.json",
        "evaluation_cases.jsonl",
        "expected_results.jsonl",
        "actual_results.jsonl",
        "discrepancies.json",
        "FINAL_REPORT.md",
    ]
    lines = []
    for name in targets:
        p = out / name
        if p.exists():
            lines.append(f"{sha256_bytes(p.read_bytes())}  {name}")
    lines.append(f"# generated {datetime.now(timezone.utc).isoformat()}")
    (out / "CHECKSUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(json.dumps(summary["by_category"], ensure_ascii=False, indent=2))
    print(
        f"documents={len(docs)} with_cases={summary['documents_with_cases']} "
        f"cases={len(cases)} nondeterministic={len(summary['nondeterministic'])} "
        f"without_cases={len(docs_without_cases)}"
    )
    print(f"output: {out}")
    return exit_status(summary)


def _breakdown_table(table: dict[str, dict[str, int]], first_col: str) -> list[str]:
    preferred = (
        "EXACT_MATCH",
        "QUOTE_MISMATCH",
        "VERSION_MISMATCH",
        "DOCUMENT_NOT_FOUND",
        "exit-2-error",
    )
    keys: list[str] = []
    for key in preferred:
        if any(key in row for row in table.values()):
            keys.append(key)
    for row in table.values():
        for key in row:
            if key != "cases" and key not in keys:
                keys.append(key)
    lines = [f"| {first_col} | Cases | " + " | ".join(keys) + " |"]
    lines.append("| --- | ---: | " + " | ".join("---:" for _ in keys) + " |")
    for group in sorted(table):
        row = table[group]
        cells = [str(row.get(key, 0)) for key in keys]
        lines.append(f"| {group} | {row['cases']} | " + " | ".join(cells) + " |")
    return lines


def build_report(
    *,
    out,
    summary,
    docs,
    manifest,
    failures,
    lang_counts,
    unit_counts,
    doc_case_counts,
    python,
    version,
    module,
    runs,
    per_doc,
) -> str:
    total_cases = summary["cases"]
    cat = summary["by_category"]
    lines = []
    lines.append("# External-citation evaluation — final report")
    lines.append("")
    lines.append(f"Generated: {datetime.now(timezone.utc).isoformat()}")
    lines.append("")
    lines.append("## Scope and method")
    lines.append("")
    lines.append(
        "Every case was executed as a real subprocess call to the published Tekmerion CLI "
        "(`python -m tekmerion.cli verify-external <document.json> <citation.json>`), "
        "against document JSON built from real text. Expected outcomes were declared before "
        "execution; actual outcomes were recorded from the CLI's own JSON/exit code."
    )
    lines.append("")
    lines.append(f"- Interpreter: `{python}`")
    lines.append(f"- tekmerion version: `{version}` (module: `{module}`)")
    lines.append(f"- Runs: {runs} identical runs from frozen inputs")
    lines.append(
        f"- Per-document window budget: {per_doc} (up to {per_doc * 3} cases per document)"
    )
    lines.append(
        "- Each case declares its expected status and exit code, and also the expected "
        "reason code (exit 0/1), CLI error class and message fragment (exit 2), and "
        "whether bounds must equal the declared offsets or must be omitted."
    )
    lines.append("")
    lines.append("## Counts")
    lines.append("")
    lines.append(f"- Distinct real documents: **{summary['distinct_documents']}**")
    lines.append(f"- Documents with at least one case: **{summary['documents_with_cases']}**")
    lines.append(f"- Executed cases: **{total_cases}**")
    lines.append(f"- Runs: {runs}")
    lines.append("")
    lines.append("| Outcome | Cases |")
    lines.append("| --- | ---: |")
    for key in (
        "match",
        "unexpected_acceptance",
        "unexpected_rejection",
        "execution_failure",
        "mismatch",
    ):
        lines.append(f"| {key} | {cat.get(key, 0)} |")
    lines.append("")
    lines.append("## By language")
    lines.append("")
    lines.extend(_breakdown_table(lang_counts, "Language"))
    lines.append("")
    lines.append("## By offset unit")
    lines.append("")
    lines.extend(_breakdown_table(unit_counts, "Unit"))
    lines.append("")
    lines.append("## Documents")
    lines.append("")
    lines.append("| Document | Language | Bytes | Chars | Cases | SHA-256 (text) |")
    lines.append("| --- | --- | ---: | ---: | ---: | --- |")
    for m in manifest:
        lines.append(
            f"| {m['document_id']} | {m['language']} | {m['original_bytes_length']} | "
            f"{m['text_length_chars']} | {doc_case_counts.get(m['document_id'], 0)} | "
            f"`{m['text_sha256'][:16]}…` |"
        )
    lines.append("")
    lines.append("## Unexpected outcomes")
    lines.append("")
    if not any(summary.get(key) for key in FAILURE_KEYS):
        lines.append(
            "None: every case produced its pre-declared status, exit code and "
            "reason/error class, bounds matched the declared offsets or were omitted "
            "as required, every document produced at least one case, and all runs agreed."
        )
    else:
        for key in FAILURE_KEYS:
            items = summary.get(key) or []
            if not items:
                continue
            lines.append(f"### {key} ({len(items)})")
            lines.append("")
            for it in items[:50]:
                if isinstance(it, dict):
                    lines.append(
                        f"- `{it.get('case_id')}`: expected `{it.get('expected')}` "
                        f"(reason `{it.get('expected_reason_code')}`, error "
                        f"`{it.get('expected_error_type')}`), actual `{it.get('actual')}` "
                        f"(exit {it.get('exit_code')}, reason `{it.get('reason_code')}`, "
                        f"error `{it.get('error_type')}`)"
                    )
                else:
                    lines.append(f"- `{it}`: document loaded but produced no cases")
            if len(items) > 50:
                lines.append(f"- … {len(items) - 50} more (see discrepancies.json)")
            lines.append("")
    lines.append("## Determinism")
    lines.append("")
    lines.append(
        "No case produced different results across runs."
        if not summary["nondeterministic"]
        else f"{len(summary['nondeterministic'])} case(s) differed between runs."
    )
    lines.append("")
    lines.append("## Shortfalls and limitations")
    lines.append("")
    lines.append(
        "- Sources are public-domain Project Gutenberg and Russian Wikisource texts and "
        "CC BY-SA 4.0 Kazakh Wikipedia articles; per-document title, URL, license and "
        "retrieval time are recorded in source_manifest.json. No permission beyond those "
        "licenses was requested or granted."
    )
    if failures:
        lines.append("- Sources that could not be loaded:")
        for f in failures:
            lines.append(f"  - {f}")
    lines.append(
        "- This is automated evaluation only. It is not human validation, "
        "and no claim of human review is made."
    )
    lines.append(
        "- The harness exercises the CLI, not the internal API; "
        "results describe this CLI version and these inputs."
    )
    lines.append("")
    lines.append("## Artifacts")
    lines.append("")
    for name in (
        "evaluate_external_documents.py",
        "source_manifest.json",
        "evaluation_cases.jsonl",
        "expected_results.jsonl",
        "actual_results.jsonl",
        "discrepancies.json",
        "FINAL_REPORT.md",
        "CHECKSUMS.txt",
    ):
        lines.append(f"- `{name}`")
    lines.append("")
    lines.append("## Reproduction")
    lines.append("")
    lines.append("```")
    lines.append(
        f"python evaluate_external_documents.py --out {out} --runs {runs} --per-doc {per_doc}"
    )
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
