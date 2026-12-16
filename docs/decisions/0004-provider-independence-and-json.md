# ADR 0004 — Provider Independence, Package Layout, and JSON

- **Status:** Accepted for Phase 0
- **Date:** 2026-12-15

## Context

Tekmerion must be a reusable dependency for applications that may use different
AI providers, run offline, or avoid AI providers entirely. Untrusted citation
data must be parsed without code execution, and the repository must be
understandable without reconstructing the development conversation.

## Alternatives considered

1. Build on a large AI orchestration framework and require a provider key.
2. Use pickle or an unsafe object format for ease of round-tripping.
3. Implement a web service first with the library as an internal component.
4. Use a `src` package, zero runtime dependencies, and strict versioned JSON.

## Decision

- Use a `src/tekmerion` Python package with a `pyproject.toml`, Python 3.10+
  declaration, and a CLI entry point.
- Keep runtime dependencies empty. Deterministic functionality works offline.
- Use JSON with explicit schema versions and kinds for documents, citations,
  datasets, and reports.
- Reject duplicate keys, non-finite tokens, unknown fields, and unsupported
  schema versions.
- Enforce a default 16 MiB limit in CLI file readers.
- Keep provider SDKs, vector databases, web frameworks, and orchestration
  libraries out of the core.
- Place optional future integrations behind adapters and extras.

## Reasoning

- A zero-dependency deterministic core minimizes installation, security, and
  maintenance cost and remains embeddable in larger systems.
- JSON is inspectable, portable, and safe to parse in the standard library.
- Strict rejection catches schema mistakes rather than silently reinterpreting
  data.
- A library-first design makes the same behavior available to the CLI and to
  other software.
- Offline operation keeps verification reproducible and avoids inadvertent data
  transmission.

## Consequences

- New semantic features must be optional and explicitly boundary-labeled.
- Schema changes require versioning and migration notes.
- The library does not provide authentication, retrieval, or storage.
- The package name is provisional and has not been checked for registry or
  trademark availability.

## Limitations

Genuine source authenticity, retrieval isolation, and LLM-based semantic
assessment are outside this decision. They require separate architecture and
threat review.
