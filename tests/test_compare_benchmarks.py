import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.compare_benchmarks import compare_score_maps  # noqa: E402


class CompareBenchmarksTests(unittest.TestCase):
    def test_paired_metric_deltas_are_descriptive(self):
        baseline = {"q1": {"validated": 0.0, "citation_coverage": 0.5}}
        candidate = {"q1": {"validated": 1.0, "citation_coverage": 0.75}}
        result = compare_score_maps(baseline, candidate)
        self.assertEqual(result["paired_questions"], 1)
        self.assertEqual(result["metrics"]["validated"]["delta_candidate_minus_baseline"], 1.0)
        self.assertIn("not a causal", result["interpretation"])

    def test_unpaired_question_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "question IDs do not match"):
            compare_score_maps({"q1": {"validated": 0}}, {"q2": {"validated": 1}})


if __name__ == "__main__":
    unittest.main()
