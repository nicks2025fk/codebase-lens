"""Deterministic repository questions whose answers always expose evidence."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .render import md_code, md_link, md_text


@dataclass(frozen=True)
class Citation:
    path: str
    line: int
    detail: str
    confidence: str

    @property
    def link(self) -> str:
        return md_link(self.path, self.line)


@dataclass(frozen=True)
class Answer:
    intent: str
    markdown: str
    citations: Tuple[Citation, ...] = ()


def answer(index: Mapping[str, Any], question: str) -> Answer:
    normalized = " ".join(question.strip().lower().split())
    if re.search(r"\bentry\s*points?\b", normalized):
        return _entrypoints(index)

    patterns = (
        ("dependents", r"^(?:what|which).+depends? on\s+(.+?)[?]?$"),
        ("dependencies", r"^(?:dependencies of|what does)\s+(.+?)(?:\s+depend on)?[?]?$"),
        ("explain", r"^(?:explain|describe)\s+(.+?)[?]?$"),
        ("migration-risk", r"^(?:migration risk|risk of migrating)\s+(.+?)[?]?$"),
    )
    for intent, pattern in patterns:
        match = re.match(pattern, normalized)
        if not match:
            continue
        target = _match_file(index, match.group(1).strip(" ?'\""))
        if not target:
            return Answer(intent, "No indexed file or symbol matched %s." % md_code(match.group(1).strip()))
        if intent == "dependents":
            return _dependents(index, target)
        if intent == "dependencies":
            return _dependencies(index, target)
        if intent == "explain":
            return _explain(index, target)
        return _migration_risk(index, target)

    return Answer(
        "unsupported",
        "Supported questions: `show entrypoints`, `explain <component>`, "
        "`what depends on <component>`, `dependencies of <component>`, and "
        "`migration risk <component>`. Code generation and open-ended chat are out of scope.",
    )


def _match_file(index: Mapping[str, Any], target: str) -> Optional[str]:
    target = target.lower().replace("\\", "/")
    scores = []
    for path, record in index.get("files", {}).items():
        path_lower = path.lower()
        stem = PurePosixPath(path_lower).stem
        score = 0
        if target == path_lower:
            score = 100
        elif target == stem:
            score = 90
        elif path_lower.endswith("/" + target) or path_lower.endswith("/" + target + PurePosixPath(path).suffix.lower()):
            score = 80
        elif target in path_lower:
            score = 50
        for symbol in record["analysis"].get("symbols", []):
            name = symbol["name"].lower()
            if target == name:
                score = max(score, 95)
            elif target in name:
                score = max(score, 60)
        if score:
            scores.append((score, -len(path), path))
    return max(scores)[2] if scores else None


def _dependents(index: Mapping[str, Any], target: str) -> Answer:
    edges = [edge for edge in index.get("edges", []) if edge["target"] == target]
    citations = tuple(_edge_citation(edge) for edge in edges)
    if not edges:
        return Answer("dependents", "%s has no indexed direct dependents." % md_code(target))
    lines = ["## Direct dependents of %s" % md_code(target), ""]
    lines.extend("- %s imports it at %s." % (md_code(edge["source"]), citation.link) for edge, citation in zip(edges, citations))
    return Answer("dependents", "\n".join(lines), citations)


def _dependencies(index: Mapping[str, Any], source: str) -> Answer:
    edges = [edge for edge in index.get("edges", []) if edge["source"] == source]
    citations = tuple(_edge_citation(edge) for edge in edges)
    if not edges:
        return Answer("dependencies", "%s has no indexed local dependencies." % md_code(source))
    lines = ["## Direct dependencies of %s" % md_code(source), ""]
    lines.extend("- %s at %s." % (md_code(edge["target"]), citation.link) for edge, citation in zip(edges, citations))
    return Answer("dependencies", "\n".join(lines), citations)


def _explain(index: Mapping[str, Any], path: str) -> Answer:
    analysis = index["files"][path]["analysis"]
    citations: List[Citation] = []
    lines = ["## %s" % md_code(path), "", "Language: **%s**; parser confidence: **%s**." % (md_text(analysis["language"]), md_text(analysis["confidence"]))]
    symbols = analysis.get("symbols", [])
    if symbols:
        lines.extend(["", "### Symbols", ""])
        for symbol in symbols:
            citation = Citation(path, int(symbol["line"]), "%s %s" % (symbol["kind"], symbol["name"]), analysis["confidence"])
            citations.append(citation)
            lines.append("- %s %s — %s" % (md_text(symbol["kind"]), md_code(symbol["name"]), citation.link))
    dependencies = [edge for edge in index.get("edges", []) if edge["source"] == path]
    if dependencies:
        lines.extend(["", "### Local dependencies", ""])
        for edge in dependencies:
            citation = _edge_citation(edge)
            citations.append(citation)
            lines.append("- %s — %s" % (md_code(edge["target"]), citation.link))
    for risk in analysis.get("risks", []):
        citation = Citation(path, int(risk["line"]), risk["detail"], analysis["confidence"])
        citations.append(citation)
        lines.append("- Risk %s (%s) — %s" % (md_code(risk["kind"]), md_text(risk["severity"]), citation.link))
    return Answer("explain", "\n".join(lines), tuple(citations))


def _entrypoints(index: Mapping[str, Any]) -> Answer:
    citations: List[Citation] = []
    lines = ["## Indexed entrypoints", ""]
    for path, record in sorted(index.get("files", {}).items()):
        analysis = record["analysis"]
        for entry in analysis.get("entrypoints", []):
            citation = Citation(path, int(entry["line"]), entry["detail"], analysis["confidence"])
            citations.append(citation)
            lines.append("- %s — %s" % (md_code(entry["detail"]), citation.link))
    if not citations:
        lines.append("No explicit entrypoint pattern was found.")
    return Answer("entrypoints", "\n".join(lines), tuple(citations))


def _migration_risk(index: Mapping[str, Any], path: str) -> Answer:
    inbound = [edge for edge in index.get("edges", []) if edge["target"] == path]
    outbound = [edge for edge in index.get("edges", []) if edge["source"] == path]
    local_risks = index["files"][path]["analysis"].get("risks", [])
    score = min(10, len(inbound) * 2 + len(outbound) + len(local_risks) * 2)
    level = "high" if score >= 7 else "medium" if score >= 3 else "low"
    citations = tuple([_edge_citation(edge) for edge in inbound + outbound])
    lines = [
        "## Migration risk for %s" % md_code(path),
        "",
        "Risk: **%s** (%d/10). It has **%d direct dependent%s** and **%d direct dependenc%s**."
        % (
            level,
            score,
            len(inbound),
            "" if len(inbound) == 1 else "s",
            len(outbound),
            "y" if len(outbound) == 1 else "ies",
        ),
    ]
    if citations:
        lines.extend(["", "Evidence:"])
        lines.extend("- %s" % citation.link for citation in citations)
    if local_risks:
        lines.extend(["", "Local static-analysis warnings:"])
        for risk in local_risks:
            citation = Citation(path, int(risk["line"]), risk["detail"], index["files"][path]["analysis"]["confidence"])
            lines.append("- %s (%s) — %s" % (md_code(risk["kind"]), md_text(risk["severity"]), citation.link))
    return Answer("migration-risk", "\n".join(lines), citations)


def _edge_citation(edge: Mapping[str, Any]) -> Citation:
    return Citation(
        path=edge["source"],
        line=int(edge["line"]),
        detail="imports %s" % edge["target"],
        confidence=edge["confidence"],
    )
