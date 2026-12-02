"""Exact AST k-gram Jaccard similarity scoring with prefix-filter pruning."""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass

from ast_similarity.normalizer import extract_kgrams
from ast_similarity.parser import CodeEntity


@dataclass(frozen=True, slots=True)
class SimilarityMatch:
    """A pair of entities meeting or exceeding the similarity threshold."""

    arquivo_a: str
    simbolo_a: str
    linha_a: int
    nos_a: int
    arquivo_b: str
    simbolo_b: str
    linha_b: int
    nos_b: int
    similarity_pct: float
    tipo: str

    def to_dict(self) -> dict[str, object]:
        return {
            "arquivo_a": self.arquivo_a,
            "simbolo_a": self.simbolo_a,
            "linha_a": self.linha_a,
            "nos_a": self.nos_a,
            "arquivo_b": self.arquivo_b,
            "simbolo_b": self.simbolo_b,
            "linha_b": self.linha_b,
            "nos_b": self.nos_b,
            "similarity_pct": self.similarity_pct,
            "tipo": self.tipo,
        }


def _is_nested_same_file(a: CodeEntity, b: CodeEntity) -> bool:
    if a.arquivo != b.arquivo:
        return False
    a_contains_b = a.start_byte <= b.start_byte and a.end_byte >= b.end_byte
    b_contains_a = b.start_byte <= a.start_byte and b.end_byte >= a.end_byte
    return a_contains_b or b_contains_a


def _match_kind(a: CodeEntity, b: CodeEntity) -> str:
    return a.tipo if a.tipo == b.tipo else f"{a.tipo}/{b.tipo}"


def jaccard_similarity_pct(
    grams_a: frozenset[tuple[str, ...]],
    grams_b: frozenset[tuple[str, ...]],
) -> float:
    """Compute exact Jaccard similarity percentage in [0.0, 100.0]."""
    if not grams_a and not grams_b:
        return 100.0
    if not grams_a or not grams_b:
        return 0.0
    if len(grams_a) > len(grams_b):
        grams_a, grams_b = grams_b, grams_a
    inter = sum(1 for item in grams_a if item in grams_b)
    union = len(grams_a) + len(grams_b) - inter
    if union == 0:
        return 0.0
    return round((inter / union) * 100.0, 2)


def find_similar_pairs(
    entities: list[CodeEntity],
    *,
    threshold: float = 60.0,
    k: int = 3,
    include_nested: bool = False,
) -> list[SimilarityMatch]:
    """Find all entity pairs with exact Jaccard similarity >= ``threshold``.

    Uses exact prefix-filtering (rarest k-grams first) plus cardinality upper-bound
    pruning so large repositories run fast with zero approximation error.
    """
    n = len(entities)
    if n < 2:
        return []

    gram_sets: list[frozenset[tuple[str, ...]]] = [
        extract_kgrams(entity.normalized_tree, k=k) for entity in entities
    ]

    # Fast exact path when threshold == 0.0 (every pair qualifies).
    t = threshold / 100.0
    candidate_pairs: set[tuple[int, int]] = set()

    if t <= 0.0:
        for i in range(n):
            for j in range(i + 1, n):
                candidate_pairs.add((i, j))
    else:
        doc_freq: Counter[tuple[str, ...]] = Counter()
        for grams in gram_sets:
            doc_freq.update(grams)

        prefix_index: dict[tuple[str, ...], list[int]] = defaultdict(list)
        for idx, grams in enumerate(gram_sets):
            size = len(grams)
            if size == 0:
                continue
            ordered = sorted(grams, key=lambda g: (doc_freq[g], g))
            # Any set B with Jaccard(A, B) >= t must overlap the prefix of length
            # p = |A| - ceil(t * |A|) + 1.
            prefix_len = max(1, size - math.ceil(t * size) + 1)
            for gram in ordered[:prefix_len]:
                bucket = prefix_index[gram]
                for other_idx in bucket:
                    pair = (other_idx, idx) if other_idx < idx else (idx, other_idx)
                    candidate_pairs.add(pair)
                bucket.append(idx)

    matches: list[SimilarityMatch] = []
    for i, j in candidate_pairs:
        entity_a = entities[i]
        entity_b = entities[j]

        if not include_nested and _is_nested_same_file(entity_a, entity_b):
            continue

        grams_a = gram_sets[i]
        grams_b = gram_sets[j]
        len_a = len(grams_a)
        len_b = len(grams_b)
        max_len = max(len_a, len_b)
        min_len = min(len_a, len_b)
        if max_len > 0 and (min_len / max_len) * 100.0 + 1e-9 < threshold:
            continue

        pct = jaccard_similarity_pct(grams_a, grams_b)
        if pct < threshold:
            continue

        # Canonical pair ordering for deterministic output
        key_a = (entity_a.arquivo, entity_a.linha, entity_a.simbolo)
        key_b = (entity_b.arquivo, entity_b.linha, entity_b.simbolo)
        if key_b < key_a:
            entity_a, entity_b = entity_b, entity_a

        matches.append(
            SimilarityMatch(
                arquivo_a=entity_a.arquivo,
                simbolo_a=entity_a.simbolo,
                linha_a=entity_a.linha,
                nos_a=entity_a.nos,
                arquivo_b=entity_b.arquivo,
                simbolo_b=entity_b.simbolo,
                linha_b=entity_b.linha,
                nos_b=entity_b.nos,
                similarity_pct=pct,
                tipo=_match_kind(entity_a, entity_b),
            )
        )

    matches.sort(
        key=lambda m: (
            -m.similarity_pct,
            m.arquivo_a,
            m.linha_a,
            m.simbolo_a,
            m.arquivo_b,
            m.linha_b,
            m.simbolo_b,
        )
    )
    return matches
