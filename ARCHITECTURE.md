# Architecture

```text
repository
  -> safe scanner (allow-listed extensions, no symlink traversal, file-size cap)
  -> language analyzers (Python AST; conservative JS/TS patterns)
  -> versioned source-free JSON index
  -> global local-import resolver
  -> bounded query engine + report engine
  -> cited Markdown, Mermaid, and JSON artifacts
```

## Boundaries

`scanner.py` owns filesystem safety, discovery, and aggregate input limits. `analyzers.py` turns one in-memory source file into immutable facts with line evidence. `indexer.py` owns content hashing, trusted-state incremental reuse, deletion, schema versioning, generated-index limits, and local dependency resolution. `query.py` accepts only supported intents. `reporting.py` derives cycles, hotspots, risk ranking, and reading order.

The index contains hashes, sizes, validated repository-relative paths, bounded symbols, redacted static imports, warnings, and evidence lines. It deliberately excludes source text, absolute paths, URL path/query payloads, credentials, embeddings, and model output.

## Why no graph database or LLM?

For an MVP, infrastructure and probabilistic generation obscure the value test. A local JSON index is inspectable, portable, diffable, and sufficient for file-level dependency analysis. Deterministic answers make missing evidence visible. Future storage or model adapters must preserve the same evidence contract and remain optional.

## Incremental correctness

Only changed source files are parsed again. Deleted files are removed. All stored imports are then re-resolved against the current path/module map, so target deletion and addition do not leave stale local edges. When report output is inside the repository, version 2 reuse comes only from a private user-state directory outside that repository; a first-seen repository-supplied index is rebuilt. External explicit output can act as its own trusted state. Extraction changes require a fingerprint and schema update.

## Scale boundary

The scanner streams file discovery, but the version 1 JSON index is loaded in memory. That is appropriate for early single-repository use and transparent benchmarking. Repositories whose index no longer fits comfortably in memory should use a future SQLite backend; this release does not claim a large-monorepo SLA.
