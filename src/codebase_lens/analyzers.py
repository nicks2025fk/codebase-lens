"""Conservative source analyzers that preserve line-level evidence."""

import ast
import re
from pathlib import Path
from typing import List
from urllib.parse import urlsplit

from .models import Evidence, FileAnalysis, ImportRef, Risk, Symbol

_IMPORT_FROM_RE = re.compile(
    r"^\s*import\s+(?:type\s+)?(?:[\w*{},\s]+\s+from\s+)?[\"']([^\"']+)[\"']"
)
_REQUIRE_RE = re.compile(r"\brequire\s*\(\s*[\"']([^\"']+)[\"']\s*\)")
_DYNAMIC_IMPORT_RE = re.compile(r"\bimport\s*\(")
_CLASS_RE = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)")
_FUNCTION_RE = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)"
)
MAX_FACTS_PER_FILE = 10_000
_SAFE_MODULE_TARGET_RE = re.compile(
    r"^(?:@?[A-Za-z0-9_$.-]+)(?:/[A-Za-z0-9_$.-]+)*$"
)
_SAFE_RELATIVE_TARGET_RE = re.compile(
    r"^(?:\./|\.\./)+(?:[A-Za-z0-9_$.-]+/)*[A-Za-z0-9_$.-]+$"
)


def analyze_file(path: Path, relative_path: str, text: str) -> FileAnalysis:
    suffix = path.suffix.lower()
    if suffix == ".py":
        return _analyze_python(relative_path, text)
    if suffix in {".ts", ".tsx", ".mts", ".cts"}:
        return _analyze_javascript(relative_path, text, "typescript")
    if suffix in {".js", ".jsx", ".mjs", ".cjs"}:
        return _analyze_javascript(relative_path, text, "javascript")
    raise ValueError("unsupported source extension: %s" % suffix)


def _analyze_python(relative_path: str, text: str) -> FileAnalysis:
    line_count = len(text.splitlines())
    try:
        tree = ast.parse(text)
    except SyntaxError as error:
        line = error.lineno or 1
        return FileAnalysis(
            relative_path=relative_path,
            language="python",
            confidence="ast",
            line_count=line_count,
            risks=(Risk("parse-error", line, error.msg, "high"),),
            warnings=("Python syntax error at line %d: %s" % (line, error.msg),),
        )

    symbols: List[Symbol] = []
    imports: List[ImportRef] = []
    entrypoints: List[Evidence] = []
    risks: List[Risk] = []

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(Symbol("function", node.name, node.lineno, getattr(node, "end_lineno", node.lineno)))
        elif isinstance(node, ast.ClassDef):
            symbols.append(Symbol("class", node.name, node.lineno, getattr(node, "end_lineno", node.lineno)))
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(Symbol("method", child.name, child.lineno, getattr(child, "end_lineno", child.lineno)))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(ImportRef(alias.name, node.lineno))
        elif isinstance(node, ast.ImportFrom):
            prefix = "." * node.level
            target = prefix + (node.module or "")
            imports.append(ImportRef(target, node.lineno, "from"))
        elif _is_main_guard(node):
            entrypoints.append(Evidence("main-guard", node.lineno, "Python __main__ guard"))
        _enforce_fact_limit(symbols, imports, entrypoints, risks)

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"eval", "exec", "__import__"}:
                risks.append(Risk("dynamic-execution", node.lineno, "%s() call" % node.func.id, "high"))
            if isinstance(node.func, ast.Attribute) and node.func.attr == "import_module":
                risks.append(Risk("dynamic-import", node.lineno, "import_module() call"))
        if isinstance(node, ast.Import) and any(alias.name == "importlib" for alias in node.names):
            risks.append(Risk("dynamic-import", node.lineno, "importlib dependency"))
        _enforce_fact_limit(symbols, imports, entrypoints, risks)

    return FileAnalysis(
        relative_path=relative_path,
        language="python",
        confidence="ast",
        line_count=line_count,
        symbols=tuple(symbols),
        imports=tuple(imports),
        entrypoints=tuple(entrypoints),
        risks=tuple(_deduplicate_risks(risks)),
    )


def _is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    if not isinstance(test.left, ast.Name) or test.left.id != "__name__":
        return False
    return any(isinstance(item, ast.Constant) and item.value == "__main__" for item in test.comparators)


def _analyze_javascript(relative_path: str, text: str, language: str) -> FileAnalysis:
    symbols: List[Symbol] = []
    imports: List[ImportRef] = []
    entrypoints: List[Evidence] = []
    risks: List[Risk] = []
    lines = text.splitlines()
    for number, line in enumerate(lines, 1):
        match = _IMPORT_FROM_RE.search(line) or _REQUIRE_RE.search(line)
        if match:
            imports.append(ImportRef(_redact_import_target(match.group(1)), number))
        class_match = _CLASS_RE.search(line)
        function_match = _FUNCTION_RE.search(line)
        if class_match:
            symbols.append(Symbol("class", class_match.group(1), number, number))
        elif function_match:
            symbols.append(Symbol("function", function_match.group(1), number, number))
        if _DYNAMIC_IMPORT_RE.search(line):
            risks.append(Risk("dynamic-import", number, "dynamic import() expression"))
        if re.search(r"\b(eval|new\s+Function)\s*\(", line):
            risks.append(Risk("dynamic-execution", number, "dynamic JavaScript execution", "high"))
        if re.search(r"\b(require\.main\s*===\s*module|process\.argv)\b", line):
            entrypoints.append(Evidence("runtime-entry", number, "Node.js runtime entrypoint"))
        _enforce_fact_limit(symbols, imports, entrypoints, risks)

    return FileAnalysis(
        relative_path=relative_path,
        language=language,
        confidence="heuristic",
        line_count=len(lines),
        symbols=tuple(symbols),
        imports=tuple(imports),
        entrypoints=tuple(entrypoints),
        risks=tuple(risks),
        warnings=("JavaScript/TypeScript extraction is conservative and heuristic.",),
    )


def _deduplicate_risks(risks: List[Risk]) -> List[Risk]:
    seen = set()
    output = []
    for risk in risks:
        key = (risk.kind, risk.line, risk.detail)
        if key not in seen:
            seen.add(key)
            output.append(risk)
    return output


def _enforce_fact_limit(*collections: List[object]) -> None:
    if sum(len(collection) for collection in collections) > MAX_FACTS_PER_FILE:
        raise ValueError(
            "source file exceeds the extracted-fact limit of %d" % MAX_FACTS_PER_FILE
        )


def _redact_import_target(target: str) -> str:
    if (
        _SAFE_MODULE_TARGET_RE.fullmatch(target)
        or _SAFE_RELATIVE_TARGET_RE.fullmatch(target)
        or re.fullmatch(r"node:[A-Za-z0-9_$./-]+", target)
    ):
        return target
    try:
        parsed = urlsplit(target)
        if not parsed.netloc:
            return "import:REDACTED"
        hostname = parsed.hostname or ""
        if not hostname:
            return "import:REDACTED"
        if ":" in hostname and not hostname.startswith("["):
            hostname = "[%s]" % hostname
        netloc = hostname
        if parsed.port is not None:
            netloc += ":%d" % parsed.port
        prefix = (parsed.scheme + "://") if parsed.scheme else "//"
        return "%s%s/REDACTED" % (prefix, netloc)
    except (UnicodeError, ValueError):
        return "import:REDACTED"
