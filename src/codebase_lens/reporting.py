"""Generate reviewable architecture, migration, onboarding, and graph artifacts."""

import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Sequence, Set, Tuple

from .render import md_code, md_link, md_text, mermaid_label, mermaid_node_id
from .safety import atomic_write_text


REPORT_NAMES = (
    "architecture.md",
    "migration-risk.md",
    "onboarding.md",
    "dependency-graph.mmd",
    "summary.json",
)


def write_reports(index: Mapping[str, Any], output_dir: Path) -> Tuple[Path, ...]:
    output_dir.mkdir(parents=True, exist_ok=True)
    graph = _adjacency(index)
    cycles = _cycles(graph)
    degrees = _degrees(index)
    entrypoints = _entrypoints(index)
    warnings = _warnings(index)

    contents = {
        "architecture.md": _architecture(index, cycles, degrees, entrypoints, warnings),
        "migration-risk.md": _migration(index, cycles, degrees),
        "onboarding.md": _onboarding(index, degrees, entrypoints),
        "dependency-graph.mmd": _mermaid(index),
        "summary.json": json.dumps(
            {
                "schema_version": 1,
                "repository": index.get("repository", {}).get("name", "repository"),
                "files": len(index.get("files", {})),
                "edges": len(index.get("edges", [])),
                "cycles": len(cycles),
                "entrypoints": len(entrypoints),
                "warnings": len(warnings),
                "languages": _language_counts(index),
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
    }
    written = []
    for name in REPORT_NAMES:
        path = output_dir / name
        atomic_write_text(path, contents[name], mode=0o600)
        written.append(path)
    return tuple(written)


def _architecture(
    index: Mapping[str, Any],
    cycles: Sequence[Sequence[str]],
    degrees: Mapping[str, Tuple[int, int]],
    entrypoints: Sequence[Tuple[str, int, str]],
    warnings: Sequence[Tuple[str, str]],
) -> str:
    lines = [
        "# Architecture snapshot",
        "",
        "Repository: %s" % md_code(index.get("repository", {}).get("name", "repository")),
        "",
        "- Files: **%d**" % len(index.get("files", {})),
        "- Local dependency edges: **%d**" % len(index.get("edges", [])),
        "- Unresolved imports: **%d**" % len(index.get("unresolved_imports", [])),
        "- Explicit entrypoints: **%d**" % len(entrypoints),
        "",
        "## Languages",
        "",
    ]
    for language, count in sorted(_language_counts(index).items()):
        lines.append("- %s: %d file(s)" % (md_text(language), count))

    lines.extend(["", "## Coupling hotspots", ""])
    for path, (incoming, outgoing) in sorted(degrees.items(), key=lambda item: (-(sum(item[1])), item[0]))[:10]:
        lines.append("- %s: %d inbound / %d outbound" % (md_code(path), incoming, outgoing))

    lines.extend(["", "## Dependency cycles", ""])
    if cycles:
        for cycle in cycles:
            lines.append("- " + " ↔ ".join(md_code(path) for path in cycle))
    else:
        lines.append("No local dependency cycle was found.")

    lines.extend(["", "## Entrypoints", ""])
    if entrypoints:
        for path, line, detail in entrypoints:
            lines.append("- %s — %s" % (md_code(detail), md_link(path, line)))
    else:
        lines.append("No explicit entrypoint pattern was found.")

    lines.extend(["", "## Analysis caveats", ""])
    lines.append("- Python facts are AST-derived. JavaScript/TypeScript facts are conservative heuristics.")
    lines.append("- Static imports do not prove runtime execution; reflection and generated code may be absent.")
    if warnings:
        lines.append("- %d parser warning(s) require manual review." % len(warnings))
    return "\n".join(lines) + "\n"


def _migration(
    index: Mapping[str, Any],
    cycles: Sequence[Sequence[str]],
    degrees: Mapping[str, Tuple[int, int]],
) -> str:
    cycle_members = {path for cycle in cycles for path in cycle}
    ranked = []
    for path, record in index.get("files", {}).items():
        incoming, outgoing = degrees.get(path, (0, 0))
        local_risks = record["analysis"].get("risks", [])
        score = min(10, incoming * 2 + outgoing + len(local_risks) * 2 + (3 if path in cycle_members else 0))
        ranked.append((score, path, incoming, outgoing, local_risks))
    ranked.sort(key=lambda item: (-item[0], item[1]))

    lines = [
        "# Migration risk report",
        "",
        "Scores prioritize inbound coupling, outbound dependencies, cycles, and static-analysis warnings. They are triage signals, not a security certification.",
        "",
        "| Risk | Component | In | Out | Key reason |",
        "|---:|---|---:|---:|---|",
    ]
    for score, path, incoming, outgoing, local_risks in ranked:
        reasons = []
        if path in cycle_members:
            reasons.append("dependency cycle")
        if incoming:
            reasons.append("%d dependent(s)" % incoming)
        if local_risks:
            reasons.append("%d static warning(s)" % len(local_risks))
        if not reasons:
            reasons.append("limited static coupling")
        lines.append("| %d/10 | %s | %d | %d | %s |" % (score, md_code(path), incoming, outgoing, ", ".join(reasons)))

    lines.extend(["", "## Recommended migration order", ""])
    lines.append("1. Resolve or isolate dependency cycles before moving their members.")
    lines.append("2. Add contract tests around high-inbound components before changing interfaces.")
    lines.append("3. Move low-coupling leaves first, then re-run the index and compare reports.")
    lines.append("4. Manually review all heuristic and dynamic-execution warnings.")
    return "\n".join(lines) + "\n"


def _onboarding(
    index: Mapping[str, Any],
    degrees: Mapping[str, Tuple[int, int]],
    entrypoints: Sequence[Tuple[str, int, str]],
) -> str:
    lines = ["# Onboarding guide", "", "## Start here", ""]
    if entrypoints:
        for path, line, detail in entrypoints:
            lines.append("- %s — %s" % (md_link(path, line), md_text(detail)))
    else:
        lines.append("- No explicit runtime entrypoint was found; begin with the most connected modules below.")

    lines.extend(["", "## Suggested reading order", ""])
    entry_paths = {path for path, _line, _detail in entrypoints}
    ordered = sorted(
        index.get("files", {}),
        key=lambda path: (0 if path in entry_paths else 1, -sum(degrees.get(path, (0, 0))), path),
    )
    for number, path in enumerate(ordered[:15], 1):
        record = index["files"][path]["analysis"]
        symbols = ", ".join(md_code(symbol["name"]) for symbol in record.get("symbols", [])[:3]) or "no top-level symbol extracted"
        lines.append("%d. %s — %s" % (number, md_code(path), symbols))

    lines.extend(["", "## Questions this index can answer", ""])
    lines.append("- `show entrypoints`")
    lines.append("- `explain <component>`")
    lines.append("- `what depends on <component>`")
    lines.append("- `dependencies of <component>`")
    lines.append("- `migration risk <component>`")
    return "\n".join(lines) + "\n"


def _mermaid(index: Mapping[str, Any]) -> str:
    lines = ["flowchart LR"]
    if not index.get("edges"):
        lines.append('  empty["No local dependency edges"]')
    for path in sorted(index.get("files", {})):
        lines.append("  %s[%s]" % (mermaid_node_id(path), mermaid_label(path)))
    for edge in index.get("edges", []):
        lines.append(
            "  %s --> %s"
            % (mermaid_node_id(edge["source"]), mermaid_node_id(edge["target"]))
        )
    return "\n".join(lines) + "\n"


def _language_counts(index: Mapping[str, Any]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for record in index.get("files", {}).values():
        language = record["analysis"]["language"]
        counts[language] = counts.get(language, 0) + 1
    return counts


def _adjacency(index: Mapping[str, Any]) -> Dict[str, Set[str]]:
    graph = {path: set() for path in index.get("files", {})}
    for edge in index.get("edges", []):
        graph.setdefault(edge["source"], set()).add(edge["target"])
        graph.setdefault(edge["target"], set())
    return graph


def _degrees(index: Mapping[str, Any]) -> Dict[str, Tuple[int, int]]:
    incoming = {path: 0 for path in index.get("files", {})}
    outgoing = {path: 0 for path in index.get("files", {})}
    for edge in index.get("edges", []):
        outgoing[edge["source"]] = outgoing.get(edge["source"], 0) + 1
        incoming[edge["target"]] = incoming.get(edge["target"], 0) + 1
    return {path: (incoming.get(path, 0), outgoing.get(path, 0)) for path in sorted(set(incoming) | set(outgoing))}


def _entrypoints(index: Mapping[str, Any]) -> List[Tuple[str, int, str]]:
    output = []
    for path, record in sorted(index.get("files", {}).items()):
        for entry in record["analysis"].get("entrypoints", []):
            output.append((path, int(entry["line"]), entry["detail"]))
    return output


def _warnings(index: Mapping[str, Any]) -> List[Tuple[str, str]]:
    output = []
    for path, record in sorted(index.get("files", {}).items()):
        output.extend((path, warning) for warning in record["analysis"].get("warnings", []))
    return output


def _cycles(graph: Mapping[str, Set[str]]) -> List[List[str]]:
    nodes = set(graph)
    for neighbors in graph.values():
        nodes.update(neighbors)
    visited: Set[str] = set()
    finish_order: List[str] = []
    for start in sorted(nodes):
        if start in visited:
            continue
        visited.add(start)
        stack = [(start, False)]
        while stack:
            node, expanded = stack.pop()
            if expanded:
                finish_order.append(node)
                continue
            stack.append((node, True))
            for neighbor in sorted(graph.get(node, set()), reverse=True):
                if neighbor not in visited:
                    visited.add(neighbor)
                    stack.append((neighbor, False))

    reverse: Dict[str, Set[str]] = {node: set() for node in nodes}
    for source, targets in graph.items():
        for target in targets:
            reverse[target].add(source)

    assigned: Set[str] = set()
    components: List[List[str]] = []
    for start in reversed(finish_order):
        if start in assigned:
            continue
        component = []
        pending = [start]
        assigned.add(start)
        while pending:
            node = pending.pop()
            component.append(node)
            for neighbor in sorted(reverse.get(node, set()), reverse=True):
                if neighbor not in assigned:
                    assigned.add(neighbor)
                    pending.append(neighbor)
        if len(component) > 1 or start in graph.get(start, set()):
            components.append(sorted(component))
    return sorted(components)
