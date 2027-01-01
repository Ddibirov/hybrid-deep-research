import contextlib
import io
import unittest
from unittest.mock import patch

from scripts import demo


class DemoTests(unittest.TestCase):
    def test_demo_reports_passed_scenarios(self):
        output = io.StringIO()
        with patch.object(
            demo,
            "run_smoke",
            return_value={
                "passed": True,
                "scenarios": [
                    {
                        "name": "valid-run",
                        "observed_status": "validated",
                        "expected_status": "validated",
                        "passed": True,
                    }
                ],
            },
        ), contextlib.redirect_stdout(output):
            rc = demo.main([])
        self.assertEqual(rc, 0)
        self.assertIn("offline evidence demo", output.getvalue())
        self.assertIn("PASS — integrity gates are working", output.getvalue())


if __name__ == "__main__":
    unittest.main()
