"""Tree-sitter entity extraction for Python and TypeScript/TSX source files."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Parser

from ast_similarity.normalizer import NormalizedNode, normalize_node

DEFAULT_IGNORED_DIRS: frozenset[str] = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        "dist",
        "build",
        ".report",
        ".next",
        ".pytest_cache",
    }
)

PYTHON_EXTENSIONS: frozenset[str] = frozenset({".py"})
TYPESCRIPT_EXTENSIONS: frozenset[str] = frozenset({".ts"})
TSX_EXTENSIONS: frozenset[str] = frozenset({".tsx"})
SUPPORTED_EXTENSIONS: frozenset[str] = (
    PYTHON_EXTENSIONS | TYPESCRIPT_EXTENSIONS | TSX_EXTENSIONS
)


@dataclass(frozen=True, slots=True)
class CodeEntity:
    """Extracted function, method, or class with normalized AST."""

    arquivo: str
    simbolo: str
    linha: int
    linha_fim: int
    tipo: str  # "function" | "method" | "class"
    language: str  # "python" | "typescript" | "tsx"
    nos: int
    start_byte: int
    end_byte: int
    normalized_tree: NormalizedNode


@dataclass(frozen=True, slots=True)
class ExtractionStats:
    """Counters describing the parsing pass."""

    files_scanned: int
    entities_extracted: int
    trivial_skipped: int
    files_skipped_error: int


def _build_parsers() -> dict[str, Parser]:
    return {
        "python": Parser(Language(tree_sitter_python.language())),
        "typescript": Parser(Language(tree_sitter_typescript.language_typescript())),
        "tsx": Parser(Language(tree_sitter_typescript.language_tsx())),
    }


def count_ast_nodes(node: Any) -> int:
    """Count total AST nodes in a subtree iteratively."""
    count = 0
    stack = [node]
    while stack:
        current = stack.pop()
        count += 1
        children = current.children
        if children:
            stack.extend(children)
    return count


def _node_text(node: Any | None, source: bytes) -> str:
    if node is None:
        return "<anonymous>"
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace").strip() or "<anonymous>"


def _language_for_path(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in PYTHON_EXTENSIONS:
        return "python"
    if suffix in TYPESCRIPT_EXTENSIONS:
        return "typescript"
    if suffix in TSX_EXTENSIONS:
        return "tsx"
    return None


def _iter_source_files(root: Path, ignored_dirs: frozenset[str]) -> list[Path]:
    """Deterministically collect supported source files while pruning ignored dirs."""
    collected: list[Path] = []
    stack: list[Path] = [root]
    while stack:
        current = stack.pop()
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        dirs_to_push: list[Path] = []
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name in ignored_dirs:
                    continue
                dirs_to_push.append(entry)
            elif entry.is_file() and _language_for_path(entry) is not None:
                collected.append(entry)
        stack.extend(reversed(dirs_to_push))
    collected.sort(key=lambda p: p.relative_to(root).as_posix())
    return collected


def _qualify(scope: list[str], name: str) -> str:
    return ".".join([*scope, name]) if scope else name


def _extract_python_node(
    node: Any,
    source: bytes,
    rel_path: str,
    min_nodes: int,
    class_scope: list[str],
    entities: list[CodeEntity],
    trivial_counter: list[int],
) -> None:
    node_type: str = node.type

    if node_type == "class_definition":
        name = _node_text(node.child_by_field_name("name"), source)
        qualified = _qualify(class_scope, name)
        node_count = count_ast_nodes(node)
        if node_count >= min_nodes:
            entities.append(
                CodeEntity(
                    arquivo=rel_path,
                    simbolo=qualified,
                    linha=int(node.start_point[0]) + 1,
                    linha_fim=int(node.end_point[0]) + 1,
                    tipo="class",
                    language="python",
                    nos=node_count,
                    start_byte=int(node.start_byte),
                    end_byte=int(node.end_byte),
                    normalized_tree=normalize_node(node),
                )
            )
        else:
            trivial_counter[0] += 1

        class_scope.append(name)
        for child in node.children:
            _extract_python_node(
                child, source, rel_path, min_nodes, class_scope, entities, trivial_counter
            )
        class_scope.pop()
        return

    if node_type in ("function_definition", "async_function_definition"):
        name = _node_text(node.child_by_field_name("name"), source)
        qualified = _qualify(class_scope, name)
        kind = "method" if class_scope else "function"
        node_count = count_ast_nodes(node)
        if node_count >= min_nodes:
            entities.append(
                CodeEntity(
                    arquivo=rel_path,
                    simbolo=qualified,
                    linha=int(node.start_point[0]) + 1,
                    linha_fim=int(node.end_point[0]) + 1,
                    tipo=kind,
                    language="python",
                    nos=node_count,
                    start_byte=int(node.start_byte),
                    end_byte=int(node.end_byte),
                    normalized_tree=normalize_node(node),
                )
            )
        else:
            trivial_counter[0] += 1

        for child in node.children:
            _extract_python_node(
                child, source, rel_path, min_nodes, class_scope, entities, trivial_counter
            )
        return

    for child in node.children:
        _extract_python_node(
            child, source, rel_path, min_nodes, class_scope, entities, trivial_counter
        )


def _extract_typescript_node(
    node: Any,
    source: bytes,
    rel_path: str,
    language: str,
    min_nodes: int,
    class_scope: list[str],
    entities: list[CodeEntity],
    trivial_counter: list[int],
) -> None:
    node_type: str = node.type

    if node_type == "class_declaration":
        name = _node_text(node.child_by_field_name("name"), source)
        qualified = _qualify(class_scope, name)
        node_count = count_ast_nodes(node)
        if node_count >= min_nodes:
            entities.append(
                CodeEntity(
                    arquivo=rel_path,
                    simbolo=qualified,
                    linha=int(node.start_point[0]) + 1,
                    linha_fim=int(node.end_point[0]) + 1,
                    tipo="class",
                    language=language,
                    nos=node_count,
                    start_byte=int(node.start_byte),
                    end_byte=int(node.end_byte),
                    normalized_tree=normalize_node(node),
                )
            )
        else:
            trivial_counter[0] += 1

        class_scope.append(name)
        for child in node.children:
            _extract_typescript_node(
                child, source, rel_path, language, min_nodes, class_scope, entities, trivial_counter
            )
        class_scope.pop()
        return

    if node_type == "function_declaration":
        name = _node_text(node.child_by_field_name("name"), source)
        qualified = _qualify(class_scope, name)
        node_count = count_ast_nodes(node)
        if node_count >= min_nodes:
            entities.append(
                CodeEntity(
                    arquivo=rel_path,
                    simbolo=qualified,
                    linha=int(node.start_point[0]) + 1,
                    linha_fim=int(node.end_point[0]) + 1,
                    tipo="function",
                    language=language,
                    nos=node_count,
                    start_byte=int(node.start_byte),
                    end_byte=int(node.end_byte),
                    normalized_tree=normalize_node(node),
                )
            )
        else:
            trivial_counter[0] += 1

        for child in node.children:
            _extract_typescript_node(
                child, source, rel_path, language, min_nodes, class_scope, entities, trivial_counter
            )
        return

    if node_type == "method_definition":
        name = _node_text(node.child_by_field_name("name"), source)
        qualified = _qualify(class_scope, name)
        node_count = count_ast_nodes(node)
        if node_count >= min_nodes:
            entities.append(
                CodeEntity(
                    arquivo=rel_path,
                    simbolo=qualified,
                    linha=int(node.start_point[0]) + 1,
                    linha_fim=int(node.end_point[0]) + 1,
                    tipo="method",
                    language=language,
                    nos=node_count,
                    start_byte=int(node.start_byte),
                    end_byte=int(node.end_byte),
                    normalized_tree=normalize_node(node),
                )
            )
        else:
            trivial_counter[0] += 1

        for child in node.children:
            _extract_typescript_node(
                child, source, rel_path, language, min_nodes, class_scope, entities, trivial_counter
            )
        return

    if node_type in ("variable_declarator", "public_field_definition"):
        value_node = node.child_by_field_name("value")
        if value_node is not None and value_node.type == "arrow_function":
            name = _node_text(node.child_by_field_name("name"), source)
            qualified = _qualify(class_scope, name)
            kind = "method" if node_type == "public_field_definition" else "function"
            node_count = count_ast_nodes(value_node)
            if node_count >= min_nodes:
                entities.append(
                    CodeEntity(
                        arquivo=rel_path,
                        simbolo=qualified,
                        linha=int(node.start_point[0]) + 1,
                        linha_fim=int(value_node.end_point[0]) + 1,
                        tipo=kind,
                        language=language,
                        nos=node_count,
                        start_byte=int(value_node.start_byte),
                        end_byte=int(value_node.end_byte),
                        normalized_tree=normalize_node(value_node),
                    )
                )
            else:
                trivial_counter[0] += 1

            for child in value_node.children:
                _extract_typescript_node(
                    child,
                    source,
                    rel_path,
                    language,
                    min_nodes,
                    class_scope,
                    entities,
                    trivial_counter,
                )
            return

    for child in node.children:
        _extract_typescript_node(
            child, source, rel_path, language, min_nodes, class_scope, entities, trivial_counter
        )


def extract_entities(
    target: Path,
    *,
    min_nodes: int = 15,
    extra_excludes: frozenset[str] = frozenset(),
) -> tuple[list[CodeEntity], ExtractionStats]:
    """Scan ``target`` and extract all non-trivial Python and TypeScript entities."""
    root = target.resolve()
    ignored_dirs = DEFAULT_IGNORED_DIRS | extra_excludes
    parsers = _build_parsers()
    files = _iter_source_files(root, ignored_dirs)

    entities: list[CodeEntity] = []
    trivial_counter = [0]
    files_skipped_error = 0

    for file_path in files:
        language = _language_for_path(file_path)
        if language is None:
            continue
        try:
            source = file_path.read_bytes()
        except OSError:
            files_skipped_error += 1
            continue

        tree = parsers[language].parse(source)
        rel_path = file_path.relative_to(root).as_posix()

        if language == "python":
            _extract_python_node(
                tree.root_node,
                source,
                rel_path,
                min_nodes,
                [],
                entities,
                trivial_counter,
            )
        else:
            _extract_typescript_node(
                tree.root_node,
                source,
                rel_path,
                language,
                min_nodes,
                [],
                entities,
                trivial_counter,
            )

    stats = ExtractionStats(
        files_scanned=len(files) - files_skipped_error,
        entities_extracted=len(entities),
        trivial_skipped=trivial_counter[0],
        files_skipped_error=files_skipped_error,
    )
    return entities, stats
