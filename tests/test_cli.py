import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts import cli  # noqa: E402


class CliTests(unittest.TestCase):
    def test_help_lists_provider_neutral_commands(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            rc = cli.main(["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("hdr <command>", output.getvalue())
        self.assertIn("prepare-fact-check", output.getvalue())
        self.assertIn("finalize", output.getvalue())
        self.assertIn("demo", output.getvalue())
        self.assertIn("brief", output.getvalue())
        self.assertIn("recon", output.getvalue())
        self.assertIn("reddit-search", output.getvalue())

    def test_dispatches_verify_to_existing_script(self):
        with patch.object(cli.runpy, "run_path") as run_path:
            rc = cli.main(["verify", "report.md", "--registry", "registry.json"])
        self.assertEqual(rc, 0)
        script = run_path.call_args.args[0]
        self.assertEqual(Path(script).name, "verify_report.py")
        self.assertEqual(run_path.call_args.kwargs["run_name"], "__main__")
        self.assertEqual(sys.argv[1:], ["report.md", "--registry", "registry.json"])

    def test_dispatches_fact_check_subcommand(self):
        with patch.object(cli.runpy, "run_path") as run_path:
            rc = cli.main(["prepare-fact-check", "--claims", "claims.jsonl"])
        self.assertEqual(rc, 0)
        script = run_path.call_args.args[0]
        self.assertEqual(Path(script).name, "fact_check_claims.py")
        self.assertEqual(sys.argv[1:], ["prepare", "--claims", "claims.jsonl"])

    def test_unknown_command_returns_usage_error(self):
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            rc = cli.main(["does-not-exist"])
        self.assertEqual(rc, 2)
        self.assertIn("unknown command", error.getvalue())

    def test_dispatches_demo_to_demo_script(self):
        with patch.object(cli.runpy, "run_path") as run_path:
            rc = cli.main(["demo"])
        self.assertEqual(rc, 0)
        script = run_path.call_args.args[0]
        self.assertEqual(Path(script).name, "demo.py")

    def test_dispatches_brief_to_brief_script(self):
        with patch.object(cli.runpy, "run_path") as run_path:
            rc = cli.main(["brief", "findings.json"])
        self.assertEqual(rc, 0)
        self.assertEqual(Path(run_path.call_args.args[0]).name, "brief.py")


if __name__ == "__main__":
    unittest.main()
