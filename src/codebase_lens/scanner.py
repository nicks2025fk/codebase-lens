"""Repository walking with fail-closed path and file-size rules."""

import os
import stat
from pathlib import Path
from typing import FrozenSet

from .models import ScanFile, ScanResult
from .safety import read_regular_file

SUPPORTED_EXTENSIONS: FrozenSet[str] = frozenset(
    {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts"}
)
IGNORED_NAMES: FrozenSet[str] = frozenset(
    {
        ".git",
        ".codebase-lens",
        ".venv",
        "venv",
        "node_modules",
        "dist",
        "build",
        "coverage",
        "__pycache__",
    }
)


def scan_repository(
    root: Path,
    max_file_bytes: int = 1_000_000,
    max_files: int = 100_000,
    max_total_bytes: int = 100_000_000,
) -> ScanResult:
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("repository path is not a directory: %s" % root)

    files = []
    skipped_ignored = 0
    skipped_symlinks = 0
    skipped_oversized = 0
    skipped_unsupported = 0
    skipped_special = 0
    total_bytes = 0

    for current, dirnames, filenames in os.walk(str(root), followlinks=False):
        current_path = Path(current)
        kept_dirs = []
        for dirname in sorted(dirnames):
            candidate = current_path / dirname
            if candidate.is_symlink():
                skipped_symlinks += 1
            elif dirname in IGNORED_NAMES:
                skipped_ignored += 1
            else:
                kept_dirs.append(dirname)
        dirnames[:] = kept_dirs

        for filename in sorted(filenames):
            candidate = current_path / filename
            if candidate.is_symlink():
                skipped_symlinks += 1
                continue
            if candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                skipped_unsupported += 1
                continue
            try:
                initial = candidate.lstat()
                if not stat.S_ISREG(initial.st_mode):
                    skipped_special += 1
                    continue
                resolved = candidate.resolve(strict=True)
                resolved.relative_to(root)
                info = resolved.stat()
            except (OSError, ValueError):
                skipped_symlinks += 1
                continue
            if not stat.S_ISREG(info.st_mode):
                skipped_special += 1
                continue
            if info.st_size > max_file_bytes:
                skipped_oversized += 1
                continue
            if len(files) >= max_files:
                raise ValueError("repository exceeds the file-count limit of %d" % max_files)
            if total_bytes + info.st_size > max_total_bytes:
                raise ValueError(
                    "repository exceeds the aggregate source-size limit of %d bytes"
                    % max_total_bytes
                )
            relative = resolved.relative_to(root).as_posix()
            files.append(ScanFile(str(resolved), relative, info.st_size, info.st_dev, info.st_ino))
            total_bytes += info.st_size

    files.sort(key=lambda item: item.relative_path)
    return ScanResult(
        files=tuple(files),
        skipped_ignored=skipped_ignored,
        skipped_symlinks=skipped_symlinks,
        skipped_oversized=skipped_oversized,
        skipped_unsupported=skipped_unsupported,
        skipped_special=skipped_special,
    )


def read_scan_file(item: ScanFile, max_file_bytes: int) -> bytes:
    return read_regular_file(
        Path(item.path),
        max_file_bytes,
        expected_device=item.device,
        expected_inode=item.inode,
        expected_size=item.size,
    )
