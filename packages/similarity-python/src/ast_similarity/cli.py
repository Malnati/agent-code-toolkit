"""Command-line interface for ast-similarity."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ast_similarity.parser import extract_entities
from ast_similarity.reporter import write_reports
from ast_similarity.scorer import find_similar_pairs


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ast-similarity",
        description="Analisador estático determinístico de similaridade estrutural (Python e TypeScript).",
    )
    parser.add_argument(
        "--target",
        required=True,
        help="Caminho do repositório ou diretório a analisar.",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Diretório de saída dos relatórios (padrão: <target>/.report/similarity).",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=60.0,
        help="Limiar mínimo de similaridade percentual de 0.0 a 100.0 (padrão: 60.0).",
    )
    parser.add_argument(
        "--min-nodes",
        type=int,
        default=15,
        help="Número mínimo de nós AST por função/classe (padrão: 15).",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=3,
        help="Tamanho dos AST k-grams estruturais (padrão: 3).",
    )
    parser.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Nome de diretório adicional a ignorar (pode ser repetido).",
    )
    parser.add_argument(
        "--include-nested",
        action="store_true",
        help="Inclui comparações entre entidade pai e entidade aninhada no mesmo arquivo.",
    )
    parser.add_argument(
        "--json-summary",
        action="store_true",
        help="Imprime resumo numérico em JSON no stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    target = Path(args.target).expanduser().resolve()
    if not target.exists() or not target.is_dir():
        print(
            f"ERRO: diretório alvo inexistente ou inválido: {target}",
            file=sys.stderr,
        )
        print(
            "Próximo passo: informe um diretório existente em --target <caminho_repo> e reexecute ast-similarity.",
            file=sys.stderr,
        )
        return 2

    if not (0.0 <= args.threshold <= 100.0):
        print(
            f"ERRO: --threshold fora da faixa permitida [0.0, 100.0]: {args.threshold}",
            file=sys.stderr,
        )
        print(
            "Próximo passo: informe um valor entre 0 e 100 em --threshold (ex.: --threshold 60.0).",
            file=sys.stderr,
        )
        return 2

    if args.min_nodes < 1:
        print(
            f"ERRO: --min-nodes deve ser >= 1 (recebido: {args.min_nodes}).",
            file=sys.stderr,
        )
        print(
            "Próximo passo: ajuste --min-nodes para um inteiro positivo (padrão: 15).",
            file=sys.stderr,
        )
        return 2

    if args.k < 1:
        print(
            f"ERRO: --k deve ser >= 1 (recebido: {args.k}).",
            file=sys.stderr,
        )
        print(
            "Próximo passo: ajuste --k para um inteiro positivo (padrão: 3).",
            file=sys.stderr,
        )
        return 2

    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else (target / ".report" / "similarity")
    )

    entities, stats = extract_entities(
        target,
        min_nodes=args.min_nodes,
        extra_excludes=frozenset(args.exclude),
    )
    matches = find_similar_pairs(
        entities,
        threshold=args.threshold,
        k=args.k,
        include_nested=args.include_nested,
    )
    result = write_reports(
        target=target,
        output_dir=output_dir,
        stats=stats,
        matches=matches,
        threshold=args.threshold,
        min_nodes=args.min_nodes,
        k=args.k,
    )

    if args.json_summary:
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        print("[LOG] Análise gravada. Próximo passo: consulte summary.md no diretório de saída.", file=sys.stderr)
    else:
        top_str = (
            f"{result.top_match.similarity_pct:.1f}% "
            f"({result.top_match.arquivo_a}:{result.top_match.linha_a} <-> "
            f"{result.top_match.arquivo_b}:{result.top_match.linha_b})"
            if result.top_match
            else "nenhum"
        )
        print(
            f"[LOG] ast-similarity: PASS ({result.files_scanned} arquivos, "
            f"{result.entities_extracted} símbolos, {result.total_matches} pares >= {args.threshold:.1f}% "
            f"[alta={result.high_count}, média={result.medium_count}], topo={top_str}). "
            f"Próximo passo: consulte summary.md em {result.output_dir}."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
