# Codebase Lens

Turn a local repository into an evidence-backed dependency map, migration risk report, and onboarding guide — without uploading source code or running a graph database.

Codebase Lens is for engineers inheriting a legacy service, architects planning a migration, and teams onboarding into an unfamiliar codebase. It produces files people can review and hand off; it is not an open-ended retrieval demo.

## What you get

- `architecture.md`: languages, entrypoints, coupling hotspots, cycles, and caveats.
- `dependency-graph.mmd`: a Mermaid dependency graph.
- `migration-risk.md`: ranked components and a migration order.
- `onboarding.md`: entrypoints, reading order, and supported questions.
- `summary.json`: machine-readable counts for CI or comparison.
- `index.json`: a source-free, versioned index with SHA-256 incremental reuse backed by trusted user-local state.

Every answer cites repository-relative source lines. Python extraction uses the standard AST. JavaScript and TypeScript extraction is intentionally conservative and labeled `heuristic`.

## Quick start

Requires Python 3.9 or newer. Runtime dependencies: none.

```bash
python3 -m pip install .
codebase-lens analyze examples/acme-checkout --output .codebase-lens-demo
codebase-lens ask --index .codebase-lens-demo/index.json "what depends on service"
codebase-lens ask --index .codebase-lens-demo/index.json "migration risk service"
```

Or run directly from a checkout:

```bash
PYTHONPATH=src python3 -m codebase_lens analyze examples/acme-checkout --output .codebase-lens-demo
PYTHONPATH=src python3 -m codebase_lens ask --index .codebase-lens-demo/index.json "show entrypoints"
```

Run the same `analyze` command again. With no source changes, the receipt should report `0 parsed`. When output lives inside the analyzed repository, reusable state is kept outside it under `~/.local/state/codebase-lens/cache/` (keyed by a hash of the repository path), so a repository-supplied `.codebase-lens/index.json` is never trusted as provenance. Dependency resolution is refreshed on every run.

## Supported questions

```text
show entrypoints
explain <component>
what depends on <component>
dependencies of <component>
migration risk <component>
```

Questions outside those intents fail closed. Codebase Lens does not pretend that a language model generated a grounded answer when it did not.

## Scope and accuracy

| Area | MVP behavior |
|---|---|
| Python | AST-derived top-level functions, classes, methods, imports, entrypoints, and selected dynamic-code risks |
| JavaScript / TypeScript | Conservative import, function, class, entrypoint, and dynamic-code patterns |
| Dependency graph | Repository-local static import edges |
| Incremental indexing | Re-parse changed files; remove deleted files; globally re-resolve imports |
| Privacy | Offline; index stores no source text and no absolute source paths |

Static analysis cannot prove runtime behavior. Reflection, generated code, monkey-patching, framework wiring, build aliases, and cross-language calls may be missing. Use reports to prioritize human review, not as a security certification.

## Development

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q src tests
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [SECURITY.md](SECURITY.md), [COMMERCIAL.md](COMMERCIAL.md), and the [product audit](docs/product-audit.md).

## Origin and license

Codebase Lens is an independent clean implementation informed by the product and architecture audit of MIT-licensed Code-Graph-RAG by Vitali Avagyan. It does not copy upstream Git history, caches, model weights, bundled documents, credentials, or release configuration. See [NOTICE](NOTICE) and [the upstream license](docs/upstream-license.txt).

Codebase Lens is MIT licensed.
