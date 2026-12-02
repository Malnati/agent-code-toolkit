"""Unit tests for ast_similarity (parser, normalizer, scorer, reporter, cli)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))


class ParserAndNormalizerTests(unittest.TestCase):
    def test_extracts_python_functions_async_classes_and_ignores_trivial_and_excluded(self) -> None:
        from ast_similarity.parser import extract_entities

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "app.py").write_text(
                """
def tiny(x):
    return x

def compute_discount(price, rate, floor):
    total = price * (1.0 - rate)
    if total < floor:
        return floor
    for step in range(3):
        total = total + step
    return total

async def fetch_records(client, query, limit):
    items = []
    if not query:
        return items
    result = await client.search(query, limit)
    for row in result:
        items.append(row)
    return items

class OrderProcessor:
    def process(self, order, tax):
        subtotal = order.amount * (1.0 + tax)
        if subtotal <= 0:
            return 0
        for fee in order.fees:
            subtotal = subtotal + fee
        return subtotal
""",
                encoding="utf-8",
            )
            ignored = root / "node_modules" / "pkg"
            ignored.mkdir(parents=True)
            (ignored / "dup.py").write_text(
                (root / "app.py").read_text(encoding="utf-8"),
                encoding="utf-8",
            )

            entities, stats = extract_entities(root, min_nodes=15)
            names = {(e.simbolo, e.tipo) for e in entities}
            self.assertIn(("compute_discount", "function"), names)
            self.assertIn(("fetch_records", "function"), names)
            self.assertIn(("OrderProcessor", "class"), names)
            self.assertIn(("OrderProcessor.process", "method"), names)
            self.assertNotIn(("tiny", "function"), names)
            self.assertEqual(stats.files_scanned, 1)
            self.assertGreaterEqual(stats.trivial_skipped, 1)

    def test_extracts_typescript_and_tsx_entities(self) -> None:
        from ast_similarity.parser import extract_entities

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "service.ts").write_text(
                """
export function calculateScore(values: number[], weight: number): number {
  let total = 0;
  for (const item of values) {
    if (item > 0) {
      total += item * weight;
    }
  }
  return total;
}

export const transformItems = (items: string[], prefix: string): string[] => {
  const out: string[] = [];
  for (const entry of items) {
    if (entry.length > 0) {
      out.push(prefix + entry);
    }
  }
  return out;
};

export class MetricCalculator {
  compute(values: number[], weight: number): number {
    let total = 0;
    for (const item of values) {
      if (item > 0) {
        total += item * weight;
      }
    }
    return total;
  }
}
""",
                encoding="utf-8",
            )
            (root / "widget.tsx").write_text(
                """
export const StatusBadge = (props: { active: boolean; label: string }) => {
  const text = props.active ? props.label : "inactive";
  if (!text) {
    return <span>empty</span>;
  }
  return <div className="badge">{text}</div>;
};
""",
                encoding="utf-8",
            )

            entities, stats = extract_entities(root, min_nodes=15)
            names = {(e.simbolo, e.tipo) for e in entities}
            self.assertEqual(stats.files_scanned, 2)
            self.assertIn(("calculateScore", "function"), names)
            self.assertIn(("transformItems", "function"), names)
            self.assertIn(("MetricCalculator", "class"), names)
            self.assertIn(("MetricCalculator.compute", "method"), names)
            self.assertIn(("StatusBadge", "function"), names)

    def test_normalizer_canonicalizes_identifiers_and_literals_preserving_structure(self) -> None:
        from ast_similarity.normalizer import extract_kgrams, normalize_node
        from ast_similarity.parser import extract_entities

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.py").write_text(
                """
def alpha(price, discount):
    # comment should not change AST similarity
    result = price - discount
    if result < 10:
        return 10
    for idx in range(5):
        result = result + idx
    return result
""",
                encoding="utf-8",
            )
            (root / "b.py").write_text(
                """
def beta(cost, rebate):
    output = cost - rebate
    if output < 99:
        return 42
    for step in range(100):
        output = output + step
    return output
""",
                encoding="utf-8",
            )
            entities, _ = extract_entities(root, min_nodes=15)
            self.assertEqual(len(entities), 2)
            norm_a = normalize_node(entities[0].normalized_tree)
            norm_b = normalize_node(entities[1].normalized_tree)
            self.assertEqual(extract_kgrams(norm_a, 3), extract_kgrams(norm_b, 3))


class ScorerAndReporterTests(unittest.TestCase):
    def test_exact_jaccard_scores_renamed_duplicates_at_100_and_skips_parent_child_nesting(self) -> None:
        from ast_similarity.parser import extract_entities
        from ast_similarity.scorer import find_similar_pairs

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "dup.py").write_text(
                """
def calc_one(items, threshold):
    acc = 0
    for val in items:
        if val > threshold:
            acc = acc + val
        else:
            acc = acc - 1
    return acc

def calc_two(records, minimum):
    total = 0
    for entry in records:
        if entry > minimum:
            total = total + entry
        else:
            total = total - 9
    return total

def totally_different(mapping):
    try:
        keys = list(mapping.keys())
        while keys:
            item = keys.pop()
            if item is None:
                raise ValueError("bad")
    except ValueError:
        return {}
    return {"ok": True}

class SingleMethodHolder:
    def only_method(self, values, bound):
        summed = 0
        for num in values:
            if num > bound:
                summed = summed + num
            else:
                summed = summed - 2
        return summed
""",
                encoding="utf-8",
            )
            entities, _ = extract_entities(root, min_nodes=15)
            matches = find_similar_pairs(entities, threshold=60.0, k=3)

            # calc_one vs calc_two must be 100.0%
            pair_map = {(m.simbolo_a, m.simbolo_b): m for m in matches}
            self.assertIn(("calc_one", "calc_two"), pair_map)
            self.assertEqual(pair_map[("calc_one", "calc_two")].similarity_pct, 100.0)

            # Class must NOT be paired with its own nested method by default
            nested_pairs = [
                m
                for m in matches
                if {m.simbolo_a, m.simbolo_b} == {"SingleMethodHolder", "SingleMethodHolder.only_method"}
            ]
            self.assertEqual(nested_pairs, [])

            # Descending order by similarity_pct
            scores = [m.similarity_pct for m in matches]
            self.assertEqual(scores, sorted(scores, reverse=True))

    def test_reporter_generates_partitioned_report_files_and_json_schema(self) -> None:
        from ast_similarity.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            out_dir = root / ".report" / "similarity"
            (root / "sample.py").write_text(
                """
def first_fn(items, limit):
    result = []
    for item in items:
        if item > limit:
            result.append(item * 2)
        else:
            result.append(item)
    return result

def second_fn(values, bound):
    output = []
    for value in values:
        if value > bound:
            output.append(value * 5)
        else:
            output.append(value)
    return output

def partial_fn(values, bound, fallback):
    output = []
    for value in values:
        if value > bound:
            output.append(value * 5)
        elif value == 0:
            output.append(fallback)
        else:
            output.append(value + 1)
    if not output:
        return [fallback]
    return output
""",
                encoding="utf-8",
            )

            rc = main(["--target", str(root), "--output-dir", str(out_dir), "--threshold", "60.0"])
            self.assertEqual(rc, 0)

            for name in ("summary.md", "high_similarity.md", "medium_similarity.md", "full_report.json"):
                self.assertTrue((out_dir / name).is_file(), f"missing {name}")

            summary = (out_dir / "summary.md").read_text(encoding="utf-8")
            high = (out_dir / "high_similarity.md").read_text(encoding="utf-8")
            payload = json.loads((out_dir / "full_report.json").read_text(encoding="utf-8"))

            self.assertIn("100.0%", summary)
            self.assertIn("first_fn", high)
            self.assertIn("second_fn", high)
            self.assertIn("nós", high)
            self.assertGreaterEqual(len(payload["matches"]), 1)
            first_match = payload["matches"][0]
            for required_key in (
                "arquivo_a",
                "simbolo_a",
                "linha_a",
                "nos_a",
                "arquivo_b",
                "simbolo_b",
                "linha_b",
                "nos_b",
                "similarity_pct",
                "tipo",
            ):
                self.assertIn(required_key, first_match)

    def test_cli_returns_actionable_error_on_missing_target(self) -> None:
        import io
        from contextlib import redirect_stderr

        from ast_similarity.cli import main

        err = io.StringIO()
        with redirect_stderr(err):
            rc = main(["--target", "/path/that/does/not/exist/ast-similarity-test"])
        self.assertNotEqual(rc, 0)
        self.assertIn("Próximo passo:", err.getvalue())

    def test_cli_validates_threshold_min_nodes_k_and_handles_empty_dir(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout

        from ast_similarity.cli import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for bad_args in (
                ["--target", str(root), "--threshold", "150"],
                ["--target", str(root), "--threshold", "-1"],
                ["--target", str(root), "--min-nodes", "0"],
                ["--target", str(root), "--k", "0"],
            ):
                err = io.StringIO()
                with redirect_stderr(err):
                    rc = main(bad_args)
                self.assertEqual(rc, 2)
                self.assertIn("Próximo passo:", err.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["--target", str(root), "--json-summary"])
            self.assertEqual(rc, 0)
            summary_json = json.loads(out.getvalue())
            self.assertEqual(summary_json["files_scanned"], 0)
            self.assertEqual(summary_json["total_matches"], 0)
            self.assertIsNone(summary_json["top_match"])
            self.assertIn(
                "Nenhum par encontrado nesta faixa.",
                (root / ".report" / "similarity" / "high_similarity.md").read_text(encoding="utf-8"),
            )

    def test_prefix_filter_matches_brute_force_jaccard_exactly(self) -> None:
        from ast_similarity.normalizer import extract_kgrams
        from ast_similarity.parser import extract_entities
        from ast_similarity.scorer import find_similar_pairs, jaccard_similarity_pct

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "variants.py").write_text(
                """
def f1(a, b, c):
    total = 0
    for x in a:
        if x > b:
            total = total + x * c
    return total

def f2(items, bound, factor):
    acc = 0
    for item in items:
        if item > bound:
            acc = acc + item * factor
        else:
            acc = acc + 1
    return acc

def f3(items, bound, factor):
    acc = 0
    for item in items:
        if item > bound:
            acc = acc + item * factor
    return acc

def f4(data):
    out = {}
    while data:
        k, v = data.popitem()
        if v is not None:
            out[k] = v
    return out
""",
                encoding="utf-8",
            )
            entities, _ = extract_entities(root, min_nodes=15)
            fast = find_similar_pairs(entities, threshold=60.0, k=3)

            expected: set[tuple[str, str, float]] = set()
            grams = [extract_kgrams(e.normalized_tree, 3) for e in entities]
            for i in range(len(entities)):
                for j in range(i + 1, len(entities)):
                    pct = jaccard_similarity_pct(grams[i], grams[j])
                    if pct >= 60.0:
                        pair = sorted([entities[i].simbolo, entities[j].simbolo])
                        expected.add((pair[0], pair[1], pct))

            actual = {
                (min(m.simbolo_a, m.simbolo_b), max(m.simbolo_a, m.simbolo_b), m.similarity_pct)
                for m in fast
            }
            self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
