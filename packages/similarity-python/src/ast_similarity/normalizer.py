"""AST canonicalization and structural k-gram extraction."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

IDENTIFIER_TYPES: frozenset[str] = frozenset(
    {
        "identifier",
        "property_identifier",
        "type_identifier",
        "shorthand_property_identifier",
        "shorthand_property_identifier_pattern",
        "jsx_identifier",
    }
)

LITERAL_TYPES: frozenset[str] = frozenset(
    {
        "string",
        "template_string",
        "integer",
        "float",
        "number",
        "true",
        "false",
        "none",
        "null",
        "undefined",
    }
)

IGNORED_TYPES: frozenset[str] = frozenset({"comment"})

PRESERVED_UNNAMED_TOKENS: frozenset[str] = frozenset(
    {
        # Control-flow & keywords
        "if",
        "elif",
        "else",
        "for",
        "while",
        "try",
        "except",
        "finally",
        "catch",
        "await",
        "async",
        "return",
        "yield",
        "match",
        "case",
        "switch",
        "throw",
        "raise",
        "with",
        "break",
        "continue",
        "pass",
        "import",
        "from",
        "export",
        "default",
        "new",
        "typeof",
        "instanceof",
        "in",
        "of",
        "not",
        "and",
        "or",
        "is",
        "lambda",
        "class",
        "def",
        "function",
        "const",
        "let",
        "var",
        # Operators
        "+",
        "-",
        "*",
        "/",
        "//",
        "%",
        "**",
        "==",
        "!=",
        "===",
        "!==",
        "<",
        "<=",
        ">",
        ">=",
        "&&",
        "||",
        "!",
        "??",
        "&",
        "|",
        "^",
        "~",
        "<<",
        ">>",
        "=",
        "+=",
        "-=",
        "*=",
        "/=",
        "%=",
        "=>",
        "?",
    }
)


@dataclass(frozen=True, slots=True)
class NormalizedNode:
    """Canonical structural node with identifiers/literals normalized."""

    label: str
    children: tuple[NormalizedNode, ...] = ()


def normalize_node(node: Any) -> NormalizedNode:
    """Convert a Tree-sitter node (or NormalizedNode) into a canonical tree.

    - Identifiers -> ``$VAR``
    - Literals -> ``$LIT`` (atomic leaf)
    - Comments -> omitted
    - Keywords, operators, control-flow, and hierarchy -> preserved
    """
    if isinstance(node, NormalizedNode):
        return node

    node_type: str = node.type
    if node_type in IDENTIFIER_TYPES:
        return NormalizedNode(label="$VAR")
    if node_type in LITERAL_TYPES:
        return NormalizedNode(label="$LIT")

    children: list[NormalizedNode] = []
    for child in node.children:
        child_type: str = child.type
        if child_type in IGNORED_TYPES:
            continue
        if child.is_named:
            children.append(normalize_node(child))
        elif child_type in PRESERVED_UNNAMED_TOKENS:
            children.append(NormalizedNode(label=f"tok:{child_type}"))

    return NormalizedNode(label=node_type, children=tuple(children))


def _collect_vertical_kgrams(
    node: NormalizedNode,
    k: int,
    path: list[str],
    out: set[tuple[str, ...]],
) -> None:
    path.append(node.label)
    if len(path) >= k:
        out.add(("V", *path[-k:]))
    for child in node.children:
        _collect_vertical_kgrams(child, k, path, out)
    path.pop()


def _collect_preorder_tokens(node: NormalizedNode, tokens: list[str]) -> None:
    tokens.append(node.label)
    if node.children:
        for child in node.children:
            _collect_preorder_tokens(child, tokens)
        tokens.append(f"/{node.label}")


def extract_kgrams(tree: NormalizedNode, k: int = 3) -> frozenset[tuple[str, ...]]:
    """Extract deterministic structural AST k-grams from a normalized tree.

    Combines vertical ancestor-descendant k-paths (``V``) and serialized
    pre-order structural k-grams (``P``) so similarity reflects both tree
    hierarchy and statement/control-flow ordering.
    """
    if k < 1:
        raise ValueError(f"k deve ser >= 1 (recebido: {k}).")

    grams: set[tuple[str, ...]] = set()
    _collect_vertical_kgrams(tree, k, [], grams)

    preorder: list[str] = []
    _collect_preorder_tokens(tree, preorder)
    if len(preorder) >= k:
        for idx in range(len(preorder) - k + 1):
            grams.add(("P", *preorder[idx : idx + k]))
    elif preorder:
        grams.add(("P", *preorder))

    if not grams:
        grams.add(("V", tree.label))

    return frozenset(grams)
