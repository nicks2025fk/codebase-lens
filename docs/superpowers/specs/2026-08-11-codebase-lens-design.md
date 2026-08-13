# Codebase Lens MVP Design

## Outcome

Turn a local repository into three reviewable deliverables: a dependency map, evidence-grounded answers, and a migration/onboarding report. The tool must work offline with the Python standard library and never require a graph database or an LLM.

## Architecture

The CLI scans an allow-list of source extensions, skips unsafe or irrelevant paths, hashes content, and stores per-file analysis in a versioned JSON index. Python uses the standard `ast` module. JavaScript and TypeScript use conservative line-oriented patterns whose lower confidence is exposed in every relevant result. A global resolver converts raw imports into repository-relative file edges after each scan.

The query engine supports bounded, deterministic intents: entrypoints, component explanation, dependents, dependencies, and migration risk. Answers cite repository-relative paths and exact source lines. The report engine derives cycles, centrality hotspots, parser warnings, reading order, and risk actions, then writes Markdown, Mermaid, and JSON artifacts.

## Data flow

`source files -> safe scanner -> language analyzer -> versioned JSON index -> dependency resolver -> query/report engine -> cited artifacts`

## Safety and errors

- Resolved source paths must remain under the repository root.
- Symlinked files and directories are skipped.
- Binary, unreadable, oversized, unsupported, and syntactically invalid files are counted and surfaced without aborting the run.
- Source text and absolute local paths are not persisted; only hashes, relative paths, symbols, edges, warnings, and line evidence are stored.
- The CLI never reads environment secrets and makes no network requests.

## Testing

Unit tests cover Python and TypeScript extraction, incremental reuse, deletion, dependency resolution, citation rendering, cycle/risk reporting, path safety, and unsupported questions. A subprocess smoke test exercises the installed CLI against the committed synthetic repository. A benchmark fixture validates that a no-change second scan parses zero files.

## Acceptance

Against `examples/acme-checkout`, one command must create a versioned index plus `architecture.md`, `migration-risk.md`, `onboarding.md`, `dependency-graph.mmd`, and `summary.json`. A second unchanged run must report zero parsed files. Questions about the checkout service must contain valid file-and-line citations.
