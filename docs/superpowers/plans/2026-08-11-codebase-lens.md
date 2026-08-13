# Codebase Lens MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an offline CLI that indexes a local repository and produces a dependency graph, cited answers, and migration/onboarding reports.

**Architecture:** A safe scanner and language analyzers write a versioned JSON index. Deterministic query and report engines consume that index, keeping every conclusion tied to relative-path line evidence.

**Tech Stack:** Python 3.11+ standard library, `unittest`, `argparse`, JSON, AST, Markdown, Mermaid.

## Global Constraints

- Operate only inside the product directory; the source snapshot is read-only evidence.
- Do not copy upstream `.git`, caches, PDF, assets, weights, example credentials, or publishing configuration.
- Runtime is offline and dependency-free.
- Persist no source text and no absolute source paths.
- Python evidence is AST-derived; JavaScript/TypeScript evidence is explicitly heuristic.

---

### Task 1: Safe scanning and language extraction

**Files:**
- Create: `src/codebase_lens/scanner.py`
- Create: `src/codebase_lens/analyzers.py`
- Test: `tests/test_analysis.py`

**Interfaces:**
- Produces: `scan_repository(root, max_file_bytes) -> ScanResult`; `analyze_file(path, relative_path, text) -> FileAnalysis`.

- [ ] Write tests proving Python symbols/imports/entrypoints and TypeScript imports carry exact line evidence.
- [ ] Run `python3 -m unittest tests.test_analysis -v`; expect import failure because production modules do not exist.
- [ ] Implement the immutable result models, safe scanner, AST analyzer, and conservative JS/TS analyzer.
- [ ] Re-run the test; expect all analysis tests to pass.

### Task 2: Incremental versioned index

**Files:**
- Create: `src/codebase_lens/indexer.py`
- Test: `tests/test_indexer.py`

**Interfaces:**
- Consumes: `scan_repository`, `analyze_file`.
- Produces: `build_index(repo, index_path) -> IndexRun`; `load_index(path) -> dict`.

- [ ] Write tests for first scan, unchanged reuse, one-file modification, deletion, and repository-relative persistence.
- [ ] Run the focused test; expect failure because `indexer` is missing.
- [ ] Implement schema version 1, SHA-256 comparison, safe atomic replacement, deletion, and global import resolution.
- [ ] Re-run focused and prior tests; expect pass.

### Task 3: Evidence query engine

**Files:**
- Create: `src/codebase_lens/query.py`
- Test: `tests/test_query.py`

**Interfaces:**
- Produces: `answer(index, question) -> Answer` with Markdown and structured citations.

- [ ] Write tests for dependents, dependencies, explanation, entrypoints, migration risk, and unsupported/unknown questions.
- [ ] Run the focused test; expect failure because `query` is missing.
- [ ] Implement bounded intent parsing, fuzzy target matching, graph traversal, and citation formatting.
- [ ] Re-run focused and prior tests; expect pass.

### Task 4: Reports and synthetic repository

**Files:**
- Create: `src/codebase_lens/reporting.py`
- Create: `examples/acme-checkout/**`
- Test: `tests/test_reporting.py`

**Interfaces:**
- Produces: `write_reports(index, output_dir) -> list[Path]`.

- [ ] Write tests for five report artifacts, cycle detection, hotspot risk, reading order, and absence of absolute paths.
- [ ] Run the focused test; expect failure because `reporting` is missing.
- [ ] Implement report derivation and deterministic Markdown/Mermaid/JSON output.
- [ ] Re-run focused and prior tests; expect pass.

### Task 5: CLI, docs, packaging, and release gate

**Files:**
- Create: `src/codebase_lens/cli.py`
- Create: `src/codebase_lens/__main__.py`
- Create: `README.md`, `ARCHITECTURE.md`, `SECURITY.md`, `COMMERCIAL.md`, `NOTICE`, `LICENSE`, `pyproject.toml`
- Test: `tests/test_cli.py`

**Interfaces:**
- Produces: `codebase-lens analyze`, `ask`, and `report` commands.

- [ ] Write an end-to-end subprocess test against a temporary synthetic repository.
- [ ] Run it; expect failure because the CLI is missing.
- [ ] Implement CLI and package metadata, then document product boundaries and examples.
- [ ] Run `python3 -m unittest discover -s tests -v`, compile all modules, build sdist/wheel, and execute the committed example twice.
- [ ] Scan tracked files, symlinks, sensitive filenames/content, build contents, remotes, and staged diff before any push.
