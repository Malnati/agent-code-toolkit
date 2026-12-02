"""Deterministic AST structural similarity analyzer for Python and TypeScript."""
from __future__ import annotations

from ast_similarity.normalizer import NormalizedNode
from ast_similarity.parser import CodeEntity, ExtractionStats
from ast_similarity.scorer import SimilarityMatch

__version__ = "0.1.0"

__all__ = [
    "CodeEntity",
    "ExtractionStats",
    "NormalizedNode",
    "SimilarityMatch",
    "__version__",
]
