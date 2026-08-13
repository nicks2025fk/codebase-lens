"""Synthetic indexing receipt; this is not a production SLA benchmark."""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "src"))

from codebase_lens.indexer import build_index
from codebase_lens.indexer import load_index
from codebase_lens.reporting import write_reports


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--files", type=int, default=1000)
    parser.add_argument("--workspace", type=Path, default=PROJECT / ".verification")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    root = args.workspace.resolve() / "benchmark"
    if root.exists():
        shutil.rmtree(root)
    repository = root / "synthetic-repository"
    package = repository / "src" / "synthetic"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    for number in range(args.files):
        previous = "from synthetic.module_%04d import value\n\n" % (number - 1) if number else ""
        (package / ("module_%04d.py" % number)).write_text(
            previous + "def value():\n    return %d\n" % number,
            encoding="utf-8",
        )
    index_path = root / "state" / "index.json"

    started = time.perf_counter()
    first = build_index(repository, index_path)
    first_seconds = time.perf_counter() - started
    started = time.perf_counter()
    second = build_index(repository, index_path)
    second_seconds = time.perf_counter() - started
    started = time.perf_counter()
    reports = write_reports(load_index(index_path), root / "reports")
    report_seconds = time.perf_counter() - started

    receipt = {
        "disclaimer": "Synthetic single-machine measurement; not a production SLA.",
        "requested_source_files": args.files,
        "indexed_files": first.files,
        "local_edges": first.edges,
        "first_scan_parsed": first.parsed,
        "first_scan_seconds": round(first_seconds, 4),
        "second_scan_parsed": second.parsed,
        "second_scan_reused": second.reused,
        "second_scan_seconds": round(second_seconds, 4),
        "report_files": len(reports),
        "report_seconds": round(report_seconds, 4),
    }
    rendered = json.dumps(receipt, indent=2, sort_keys=True) + "\n"
    print(rendered, end="")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    if second.parsed != 0 or first.edges != max(0, args.files - 1) or len(reports) != 5:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
