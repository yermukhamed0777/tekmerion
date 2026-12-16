# Security Policy

## Scope

Tekmerion is a local Python library and CLI for untrusted document and citation
data. Its security concerns include source-integrity guarantees, malformed
input, data leakage, resource exhaustion, and future optional adapters. It is
not a web service, authentication system, or sandbox.

## Reporting a vulnerability

[Report a vulnerability privately](https://github.com/yermukhamed0777/tekmerion/security/advisories/new) through GitHub. Do not post exploit details or sensitive information in a public issue.

Include the affected version, a minimal reproduction, observed impact, and any
mitigation. Remove credentials, personal data, and confidential document text.

## Current controls

- JSON is parsed with the standard-library parser; no `eval`, `exec`, pickle, or
  arbitrary object deserialization is used.
- Duplicate JSON keys, non-finite tokens, unknown fields, and unsupported schema
  versions are rejected.
- The core never fetches source URLs.
- Document text is treated as data, never as agent instructions.
- Verification results omit document text and quoted passages.
- The CLI reads at most `max_bytes + 1` bytes and defaults to 16 MiB.
- The runtime has no third-party dependencies or provider SDK.
- Exact citation validation is deterministic and offline.

## Known risks and limits

- Content hashes are not signatures. An attacker who controls both a document
  and its expected hash can make them consistent. Source authenticity is not
  established.
- The in-memory Python API does not impose universal document-size, case-count,
  time, or memory limits. Services must add request limits and isolation.
- Unicode homoglyphs, bidi controls, zero-width characters, and visual spoofing
  are not detected. Tekmerion does not normalize text.
- A caller that sends document text to a future LLM adapter may expose
  confidential content or be exposed to prompt injection. That adapter needs a
  separate review and explicit data-handling policy.
- Evaluation labels are authored and the benchmark is synthetic. It is not
  independent evidence of real-world accuracy.
- Python, installed development tools, and the build environment remain part of
  the supply chain.
- An application can display `SUPPORTS` or `RESPOND` as a truth claim; Tekmerion
  cannot control downstream presentation. Integrators must show the
  distinction.

See [docs/threat_model.md](docs/threat_model.md) for the full threat model.

## Disclosure

Please allow the maintainer time to investigate and prepare a fix before public
disclosure. No response-time guarantee is made for this Phase 0 foundation.
