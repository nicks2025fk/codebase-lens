"""Small immutable records shared by scanners, analyzers, and reports."""

from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class Symbol:
    kind: str
    name: str
    line: int
    end_line: int


@dataclass(frozen=True)
class ImportRef:
    target: str
    line: int
    kind: str = "import"


@dataclass(frozen=True)
class Evidence:
    kind: str
    line: int
    detail: str


@dataclass(frozen=True)
class Risk:
    kind: str
    line: int
    detail: str
    severity: str = "medium"


@dataclass(frozen=True)
class FileAnalysis:
    relative_path: str
    language: str
    confidence: str
    line_count: int
    symbols: Tuple[Symbol, ...] = ()
    imports: Tuple[ImportRef, ...] = ()
    entrypoints: Tuple[Evidence, ...] = ()
    risks: Tuple[Risk, ...] = ()
    warnings: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScanFile:
    path: str
    relative_path: str
    size: int
    device: int
    inode: int


@dataclass(frozen=True)
class ScanResult:
    files: Tuple[ScanFile, ...]
    skipped_ignored: int = 0
    skipped_symlinks: int = 0
    skipped_oversized: int = 0
    skipped_unsupported: int = 0
    skipped_special: int = 0
