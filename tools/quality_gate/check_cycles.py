"""Find circular imports between a project's own Python modules."""

from __future__ import annotations

import ast
from pathlib import Path

from quality_gate.common import Finding


def module_map(sources: list[str], ignore: list[str] | None = None) -> dict[str, Path]:
    """Return {dotted module name: file} for every .py file under the source folders."""
    modules = {}
    skip = [f'/{p}' for p in (ignore or [])]
    for src in sources:
        root = Path(src)
        if not root.is_dir():
            continue
        for path in root.rglob('*.py'):
            rel = '/' + path.as_posix().removeprefix('./')
            if any(s in rel for s in skip) or any(part.startswith('.') for part in path.parts[:-1]):
                continue
            parts = list(path.relative_to(root).with_suffix('').parts)
            if parts[-1] == '__init__':
                parts = parts[:-1]
            if parts:
                modules['.'.join(parts)] = path
    return modules


def imports_of(path: Path, module: str, modules: dict[str, Path]) -> set[str]:
    """Return the internal modules imported by one file."""
    try:
        tree = ast.parse(path.read_text())
    except (SyntaxError, UnicodeDecodeError):
        return set()
    package = module if path.name == '__init__.py' else module.rpartition('.')[0]
    found = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ''
            if node.level:
                parent = package.split('.')
                parent = parent[: len(parent) - (node.level - 1)] if node.level > 1 else parent
                base = '.'.join(p for p in [*parent, base] if p)
            names = [base] + [f'{base}.{alias.name}' for alias in node.names]
        for name in names:
            while name and name not in modules:
                name = name.rpartition('.')[0]
            if name and name != module:
                found.add(name)
    return found


def strongly_connected(graph: dict[str, set[str]]) -> list[list[str]]:
    """Tarjan's algorithm: return groups of modules that import each other in a cycle."""
    index, low, stack, on_stack, result = {}, {}, [], set(), []
    counter = [0]

    def visit(node: str) -> None:
        index[node] = low[node] = counter[0]
        counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in graph.get(node, ()):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            group = []
            while True:
                item = stack.pop()
                on_stack.discard(item)
                group.append(item)
                if item == node:
                    break
            if len(group) > 1:
                result.append(sorted(group))

    for node in sorted(graph):
        if node not in index:
            visit(node)
    return result


def find_cycles(config: dict, changed: list[str]) -> list[Finding]:
    """Report import cycles that include at least one changed file."""
    modules = module_map(config['paths']['python_source'], config['paths']['ignore'])
    graph = {name: imports_of(path, name, modules) for name, path in modules.items()}
    changed_set = {str(Path(p)) for p in changed}
    findings = []
    for group in strongly_connected(graph):
        files = [str(modules[m]) for m in group]
        touched = [f for f in files if f in changed_set]
        if not touched:
            continue
        findings.append(
            Finding(
                rule='circular-dependencies',
                tool='check_cycles',
                code='cycle',
                file=touched[0],
                line=1,
                scope='file',
                message='Import cycle between: ' + ' -> '.join(f'`{m}`' for m in group),
            )
        )
    return findings
