"""Versioned, source-free JSON index with content-hash incremental reuse."""

import hashlib
import json
import os
import re
import stat
import unicodedata
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

from .analyzers import MAX_FACTS_PER_FILE, analyze_file
from .safety import atomic_write_text, read_bounded_json_file
from .scanner import SUPPORTED_EXTENSIONS, read_scan_file, scan_repository

SCHEMA_VERSION = 2
ANALYZER_FINGERPRINT = "codebase-lens/0.1.0-analysis-v2"
MAX_INDEX_BYTES = 50_000_000
MAX_INDEX_FILES = 100_000
MAX_INDEX_EDGES = 200_000
MAX_METADATA_STRING = 8_192
MAX_SOURCE_BYTES = 100_000_000
MAX_TOTAL_FACTS = 200_000
MAX_BUILD_METADATA_BYTES = 40_000_000


@dataclass(frozen=True)
class IndexRun:
    parsed: int
    reused: int
    deleted: int
    files: int
    edges: int
    unresolved: int


def load_index(path: Path) -> Dict[str, Any]:
    path = Path(os.path.abspath(str(path.expanduser())))
    data = json.loads(read_bounded_json_file(path, MAX_INDEX_BYTES))
    _validate_index(data)
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported index schema version")
    return data


def build_index(
    repository: Path,
    index_path: Path,
    max_file_bytes: int = 1_000_000,
    trusted_state_directory: Optional[Path] = None,
) -> IndexRun:
    repository = repository.expanduser().resolve()
    index_path = Path(os.path.abspath(str(index_path.expanduser())))
    index_path = index_path.parent.resolve() / index_path.name
    if index_path.exists() and index_path.is_file() and index_path.suffix.lower() in SUPPORTED_EXTENSIONS:
        raise ValueError("index path points to a source file")

    trusted_index_path = _trusted_index_path(
        repository, index_path, trusted_state_directory
    )
    scan = scan_repository(
        repository,
        max_file_bytes=max_file_bytes,
        max_files=MAX_INDEX_FILES,
        max_total_bytes=MAX_SOURCE_BYTES,
    )
    old = _load_existing(trusted_index_path)
    old_files = old.get("files", {}) if old else {}
    files: Dict[str, Any] = {}
    parsed = 0
    reused = 0
    total_facts = 0
    estimated_metadata_bytes = 2_048

    for item in scan.files:
        source_path = Path(item.path)
        content = read_scan_file(item, max_file_bytes)
        digest = hashlib.sha256(content).hexdigest()
        previous = old_files.get(item.relative_path)
        if previous and previous.get("sha256") == digest:
            candidate = previous
            reused += 1
        else:
            text = content.decode("utf-8", errors="replace")
            analysis = analyze_file(Path(item.relative_path), item.relative_path, text)
            candidate = {
                "sha256": digest,
                "size": len(content),
                "analysis": analysis.to_dict(),
            }
            parsed += 1
        total_facts += _analysis_fact_count(candidate["analysis"])
        if total_facts > MAX_TOTAL_FACTS:
            raise ValueError("repository exceeds the aggregate extracted-fact limit")
        estimated_metadata_bytes += len(
            json.dumps({item.relative_path: candidate}, ensure_ascii=True).encode("utf-8")
        ) + 32
        if estimated_metadata_bytes > MAX_BUILD_METADATA_BYTES:
            raise ValueError("repository exceeds the generated metadata budget")
        files[item.relative_path] = candidate

    deleted = len(set(old_files) - set(files))
    edges, unresolved = _resolve_imports(
        files, MAX_BUILD_METADATA_BYTES - estimated_metadata_bytes
    )
    data = {
        "schema_version": SCHEMA_VERSION,
        "generator": {
            "name": "codebase-lens",
            "analysis_fingerprint": ANALYZER_FINGERPRINT,
        },
        "repository": {"name": repository.name},
        "files": dict(sorted(files.items())),
        "edges": edges,
        "unresolved_imports": unresolved,
        "scan": {
            "files": len(files),
            "skipped_ignored": scan.skipped_ignored,
            "skipped_symlinks": scan.skipped_symlinks,
            "skipped_oversized": scan.skipped_oversized,
            "skipped_unsupported": scan.skipped_unsupported,
            "skipped_special": scan.skipped_special,
        },
    }
    _atomic_write_json(index_path, data)
    if trusted_index_path != index_path:
        _atomic_write_json(trusted_index_path, data)
    return IndexRun(parsed, reused, deleted, len(files), len(edges), len(unresolved))


def _trusted_index_path(
    repository: Path,
    index_path: Path,
    trusted_state_directory: Optional[Path],
) -> Path:
    try:
        index_path.relative_to(repository)
    except ValueError:
        return index_path

    base = trusted_state_directory or (
        Path.home() / ".local" / "state" / "codebase-lens" / "cache"
    )
    base = Path(os.path.abspath(str(base.expanduser())))
    try:
        base.resolve().relative_to(repository)
    except ValueError:
        pass
    else:
        raise ValueError("trusted state directory must be outside the analyzed repository")
    if base.is_symlink():
        raise ValueError("trusted state directory must not be a symlink")
    base.mkdir(parents=True, exist_ok=True)
    os.chmod(base, 0o700)
    repository_key = hashlib.sha256(os.fsencode(str(repository))).hexdigest()
    directory = base / repository_key
    if directory.is_symlink():
        raise ValueError("trusted repository state must not be a symlink")
    directory.mkdir(exist_ok=True)
    os.chmod(directory, 0o700)
    return directory / "index.json"


def _load_existing(index_path: Path) -> Dict[str, Any]:
    if not _is_trusted_cache(index_path):
        return {}
    try:
        data = load_index(index_path)
    except (OSError, ValueError, json.JSONDecodeError):
        return {}
    generator = data.get("generator", {})
    if generator.get("analysis_fingerprint") != ANALYZER_FINGERPRINT:
        return {}
    return data


def _is_trusted_cache(path: Path) -> bool:
    try:
        info = path.lstat()
    except OSError:
        return False
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
        return False
    if hasattr(os, "getuid") and info.st_uid != os.getuid():
        return False
    return True


def _analysis_fact_count(analysis: Mapping[str, Any]) -> int:
    return sum(
        len(analysis.get(field, ()))
        for field in ("symbols", "imports", "entrypoints", "risks", "warnings")
    )


def _resolve_imports(
    files: Mapping[str, Any], metadata_budget: int = MAX_BUILD_METADATA_BYTES
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    module_map = _python_module_map(files)
    path_set = set(files)
    edges: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, Any]] = []
    estimated_bytes = 0
    for source in sorted(files):
        analysis = files[source]["analysis"]
        for ref in analysis.get("imports", []):
            raw_target = ref["target"]
            target = _resolve_target(source, raw_target, analysis["language"], module_map, path_set)
            record = {
                "source": source,
                "target": target or raw_target,
                "line": int(ref["line"]),
                "kind": "imports",
                "confidence": analysis["confidence"],
            }
            if target:
                edges.append(record)
            else:
                unresolved.append(record)
            estimated_bytes += len(
                json.dumps(record, ensure_ascii=True).encode("utf-8")
            ) + 32
            if estimated_bytes > metadata_budget:
                raise ValueError("repository exceeds the generated metadata budget")
            if len(edges) + len(unresolved) > MAX_INDEX_EDGES:
                raise ValueError("repository exceeds the dependency-edge limit")
    edges.sort(key=lambda item: (item["source"], item["target"], item["line"]))
    unresolved.sort(key=lambda item: (item["source"], item["target"], item["line"]))
    return edges, unresolved


def _python_module_map(files: Mapping[str, Any]) -> Dict[str, str]:
    output = {}
    for path, record in files.items():
        if record["analysis"]["language"] != "python":
            continue
        pure = PurePosixPath(path)
        if pure.name == "__init__.py":
            module = ".".join(pure.parent.parts)
        else:
            module = ".".join(pure.with_suffix("").parts)
        if module:
            output[module] = path
            # Python's conventional src-layout adds `src/` to the filesystem,
            # not to import names (src/acme/api.py is imported as acme.api).
            if module.startswith("src."):
                output.setdefault(module[len("src.") :], path)
    return output


def _resolve_target(
    source: str,
    target: str,
    language: str,
    module_map: Mapping[str, str],
    paths: Iterable[str],
) -> Optional[str]:
    if language == "python":
        candidate = target
        if target.startswith("."):
            dots = len(target) - len(target.lstrip("."))
            source_parts = list(PurePosixPath(source).with_suffix("").parts[:-1])
            keep = max(0, len(source_parts) - dots + 1)
            suffix = target[dots:]
            candidate = ".".join(source_parts[:keep] + ([suffix] if suffix else []))
        if candidate in module_map:
            return module_map[candidate]
        parts = candidate.split(".")
        while len(parts) > 1:
            parts.pop()
            shortened = ".".join(parts)
            if shortened in module_map:
                return module_map[shortened]
        return None

    if not target.startswith("."):
        return None
    base = PurePosixPath(source).parent
    raw = str(base.joinpath(target))
    normalized = str(PurePosixPath(os.path.normpath(raw)))
    path_set = set(paths)
    candidates = [normalized]
    candidates.extend(normalized + extension for extension in sorted(SUPPORTED_EXTENSIONS))
    candidates.extend(
        str(PurePosixPath(normalized) / ("index" + extension))
        for extension in sorted(SUPPORTED_EXTENSIONS)
    )
    return next((candidate for candidate in candidates if candidate in path_set), None)


def _atomic_write_json(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rendered = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if len(rendered.encode("utf-8")) > MAX_INDEX_BYTES:
        raise ValueError("generated index exceeds the index-size limit")
    normalized = json.loads(rendered)
    _validate_index(normalized)
    if normalized.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported index schema version")
    atomic_write_text(path, rendered, mode=0o600)


def _validate_index(data: Any) -> None:
    if not isinstance(data, dict):
        raise ValueError("index root must be an object")
    repository = data.get("repository")
    files = data.get("files")
    edges = data.get("edges")
    unresolved = data.get("unresolved_imports")
    if not isinstance(repository, dict) or not _valid_string(repository.get("name")):
        raise ValueError("index repository metadata is invalid")
    if not isinstance(files, dict) or len(files) > MAX_INDEX_FILES:
        raise ValueError("index file collection is invalid or too large")
    if not isinstance(edges, list) or len(edges) > MAX_INDEX_EDGES:
        raise ValueError("index edge collection is invalid or too large")
    if not isinstance(unresolved, list) or len(unresolved) > MAX_INDEX_EDGES:
        raise ValueError("index unresolved-import collection is invalid or too large")
    if len(edges) + len(unresolved) > MAX_INDEX_EDGES:
        raise ValueError("index dependency collection is too large")
    generator = data.get("generator")
    if not isinstance(generator, dict) or generator.get("name") != "codebase-lens":
        raise ValueError("index generator metadata is invalid")
    if not _valid_string(generator.get("analysis_fingerprint")):
        raise ValueError("index analyzer fingerprint is invalid")
    total_facts = 0
    for path, record in files.items():
        if not _valid_repository_path(path):
            raise ValueError("index file path must be repository-relative")
        if not isinstance(record, dict):
            raise ValueError("index file record is invalid")
        digest = record.get("sha256")
        if not isinstance(digest, str) or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("index file digest is invalid")
        if not isinstance(record.get("size"), int) or record["size"] < 0:
            raise ValueError("index file size is invalid")
        _validate_analysis(record.get("analysis"), path)
        fact_count = _analysis_fact_count(record["analysis"])
        if fact_count > MAX_FACTS_PER_FILE:
            raise ValueError("index analysis exceeds the per-file fact limit")
        total_facts += fact_count
        if total_facts > MAX_TOTAL_FACTS:
            raise ValueError("index exceeds the aggregate fact limit")
    file_paths = set(files)
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError("index edge is invalid")
        if not _valid_string(edge.get("source")) or not _valid_string(edge.get("target")):
            raise ValueError("index edge endpoint is invalid")
        if edge["source"] not in file_paths:
            raise ValueError("index edge endpoint is not an indexed file")
        if edge["target"] not in file_paths:
            raise ValueError("index edge endpoint is not an indexed file")
        if not isinstance(edge.get("line"), int) or edge["line"] < 1:
            raise ValueError("index edge line is invalid")
        if not _valid_string(edge.get("confidence")):
            raise ValueError("index edge confidence is invalid")
    for edge in unresolved:
        if not isinstance(edge, dict):
            raise ValueError("index unresolved import is invalid")
        if not _valid_string(edge.get("source")) or not _valid_string(edge.get("target")):
            raise ValueError("index unresolved import endpoint is invalid")
        if edge["source"] not in file_paths:
            raise ValueError("index unresolved import source is not an indexed file")
        if not isinstance(edge.get("line"), int) or edge["line"] < 1:
            raise ValueError("index unresolved import line is invalid")
        if not _valid_string(edge.get("confidence")):
            raise ValueError("index unresolved import confidence is invalid")


def _validate_analysis(analysis: Any, expected_path: str) -> None:
    if not isinstance(analysis, dict) or analysis.get("relative_path") != expected_path:
        raise ValueError("index file analysis is invalid")
    if analysis.get("language") not in {"python", "javascript", "typescript"}:
        raise ValueError("index analysis language is invalid")
    if analysis.get("confidence") not in {"ast", "heuristic"}:
        raise ValueError("index analysis confidence is invalid")
    if not isinstance(analysis.get("line_count"), int) or analysis["line_count"] < 0:
        raise ValueError("index line count is invalid")
    for field in ("symbols", "imports", "entrypoints", "risks", "warnings"):
        if not isinstance(analysis.get(field), list):
            raise ValueError("index analysis %s is invalid" % field)
    for symbol in analysis["symbols"]:
        _validate_record(symbol, ("kind", "name"), ("line", "end_line"))
    for import_ref in analysis["imports"]:
        _validate_record(import_ref, ("target", "kind"), ("line",))
    for entry in analysis["entrypoints"]:
        _validate_record(entry, ("kind", "detail"), ("line",))
    for risk in analysis["risks"]:
        _validate_record(risk, ("kind", "detail", "severity"), ("line",))
    if any(not _valid_string(warning) for warning in analysis["warnings"]):
        raise ValueError("index warning is invalid")


def _validate_record(record: Any, string_fields: Tuple[str, ...], int_fields: Tuple[str, ...]) -> None:
    if not isinstance(record, dict):
        raise ValueError("index analysis record is invalid")
    if any(not _valid_string(record.get(field)) for field in string_fields):
        raise ValueError("index analysis text field is invalid")
    if any(not isinstance(record.get(field), int) or record[field] < 1 for field in int_fields):
        raise ValueError("index analysis line field is invalid")


def _valid_string(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value) <= MAX_METADATA_STRING


def _valid_repository_path(value: Any) -> bool:
    if (
        not _valid_string(value)
        or value.startswith("/")
        or re.match(r"^[A-Za-z]:", value) is not None
        or "\\" in value
        or any(
            unicodedata.category(char).startswith("C")
            or unicodedata.category(char) in {"Zl", "Zp"}
            for char in value
        )
    ):
        return False
    parts = value.split("/")
    return all(part not in {"", ".", ".."} for part in parts)
