# Security

## Data handling

Codebase Lens runs locally and makes no network requests. It does not read project environment variables or credential stores. Platform home-directory resolution selects the private incremental-state location. The persisted index excludes source text and absolute repository paths.

The scanner uses an extension allow-list, rejects non-regular files, does not follow symlinks, verifies resolved files remain under the repository root, and binds file identity, type, and scan-time size checks to the descriptor it reads. It ignores common dependency/build directories and applies a 1 MB default per-file limit, a 100,000-file ceiling, a 100 MB aggregate source ceiling, 10,000 extracted facts per file, 200,000 aggregate facts/edges, and a conservative 40 MB build-metadata budget before the final 50 MB index ceiling. Change the per-file limit only for repositories you trust.

The implicit `.codebase-lens` output rejects a symlinked directory. Index and report leaves are written by atomic replacement inside a validated directory, so pre-existing leaf symlinks are not followed. Version 2 indexes are bounded and shape checked. Repository-local output is never its own trust root: incremental reuse comes from private `0700` user state outside the analyzed repository, with `0600` cache files and a matching analyzer fingerprint.

## Threat model and limitations

Source files are treated as data and are never executed or imported. Python uses `ast.parse`; JavaScript/TypeScript uses text patterns. Network URL-like imports retain at most a credential-free origin plus a `REDACTED` marker; payload-bearing, malformed, and otherwise suspicious forms become a constant opaque marker. Loaded indexes require normalized repository-relative file keys and graph endpoints that refer to indexed files. Repository metadata is context-encoded for Markdown, including surrogate-escaped filename bytes, and emitted into Mermaid through opaque node IDs. Review artifacts before publishing them because filenames and symbol names can still be sensitive metadata.

This tool is not a secret scanner, SAST product, sandbox, or compliance certification. It flags a small set of dynamic-code patterns only to inform migration review.

## Reporting a vulnerability

Please use GitHub's private Security Advisory flow for the repository. Do not include proprietary source code, credentials, or complete private repository paths in a report; provide a minimal synthetic reproduction.
