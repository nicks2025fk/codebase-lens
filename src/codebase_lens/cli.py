"""Command-line interface for offline repository analysis."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional, Sequence

from . import __version__
from .indexer import build_index, load_index
from .query import answer
from .reporting import write_reports
from .safety import prepare_output_directory


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codebase-lens",
        description="Offline dependency maps, cited codebase answers, and migration reports.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    analyze = commands.add_parser("analyze", help="Index a repository and write all reports.")
    analyze.add_argument("repository", type=Path)
    analyze.add_argument("--output", type=Path, help="Output directory (default: REPO/.codebase-lens).")
    analyze.add_argument("--max-file-bytes", type=int, default=1_000_000)
    analyze.add_argument("--json", action="store_true", help="Print the run receipt as JSON.")

    ask = commands.add_parser("ask", help="Ask a bounded, evidence-grounded question.")
    ask.add_argument("--index", type=Path, required=True)
    ask.add_argument("question", nargs="+")

    report = commands.add_parser("report", help="Regenerate reports from an existing index.")
    report.add_argument("--index", type=Path, required=True)
    report.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "analyze":
            repository = args.repository.expanduser().resolve()
            implicit_output = args.output is None
            requested_output = args.output or (repository / ".codebase-lens")
            output = prepare_output_directory(repository, requested_output, implicit=implicit_output)
            index_path = output / "index.json"
            run = build_index(repository, index_path, max_file_bytes=args.max_file_bytes)
            written = write_reports(load_index(index_path), output)
            receipt = asdict(run)
            receipt["index"] = str(index_path)
            receipt["reports"] = [str(path) for path in written]
            if args.json:
                print(json.dumps(receipt, indent=2, sort_keys=True))
            else:
                print(
                    "Indexed %(files)d files: %(parsed)d parsed, %(reused)d reused, "
                    "%(deleted)d deleted, %(edges)d local edges, %(unresolved)d unresolved imports."
                    % receipt
                )
                print("Reports: %s" % output)
            return 0
        if args.command == "ask":
            result = answer(load_index(args.index.expanduser().resolve()), " ".join(args.question))
            print(result.markdown)
            return 0 if result.intent != "unsupported" else 3
        if args.command == "report":
            output = prepare_output_directory(Path.cwd(), args.output, implicit=False)
            written = write_reports(load_index(args.index.expanduser()), output)
            print("\n".join(str(path) for path in written))
            return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print("codebase-lens: %s" % error, file=sys.stderr)
        return 2
    return 2
