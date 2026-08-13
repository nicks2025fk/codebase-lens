# Pre-publication security receipt

Date: 2026-08-13

## Scope

- Release tree: all 45 product files before this receipt was added.
- Upstream reference: the read-only Code-Graph-RAG source snapshot.
- Review boundary: only the declared upstream snapshot and product directory were read; unrelated project and private-data directories were out of scope.

## Security review history

- Initial standard scan `65a56616-b3ec-4781-97b5-e69e8b052bc6`: 8 findings, all remediated.
- Remediation scan `26eeb039-afa8-420b-905f-4a7e278d1dea`: 6 findings, all remediated.
- Release-candidate scan `fca0e6ff-a6b8-422b-ac02-4c9f57b5f3de`: 5 findings, all remediated.
- Final targeted scan `77f54b46-927e-4816-beb9-e8504c1c9f6e`: 3 findings, all remediated.
- Two independent post-fix closure reviews found zero remaining concrete bypasses in the reviewed filesystem, cache, index, URL-redaction, rendering, graph, resource-bound, and CI surfaces.

## Release-content gate

- Product sensitive filenames: 0.
- Product high-confidence secret signatures: 0.
- Product absolute local paths: 0.
- Product cross-project/private-data markers: 0.
- Product symlinks: 0.
- Exact file hashes shared with the upstream snapshot: 0.
- The upstream snapshot produced one sensitive-filename flag and three high-confidence signature flags. Their contents were not printed, copied, or published; the product tree had zero corresponding hits.

## Functional verification

- Unit and security regressions: 34 passed.
- Python compilation: passed.
- Synthetic benchmark: 1,001 files indexed, 999 local edges, and all 1,001 analyses reused on the unchanged second run.
- Installed-wheel smoke test: version command passed and the synthetic example generated its index plus five reports.
- Verified wheel SHA-256: `69a970574acc16724b01ddb6098e9f98440d4996bfff9f57f758ab8377a0717e`.

These results establish a local release candidate. GitHub publication is a separate external receipt and must not be inferred from this file.
