import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.benchmark_smoke import run_smoke  # noqa: E402


class BenchmarkSmokeTests(unittest.TestCase):
    def test_offline_integrity_benchmark_passes(self):
        result = run_smoke()
        self.assertTrue(result["offline"])
        self.assertTrue(result["passed"])
        self.assertEqual(len(result["scenarios"]), 4)
        self.assertTrue(all(item["passed"] for item in result["scenarios"]))


if __name__ == "__main__":
    unittest.main()
