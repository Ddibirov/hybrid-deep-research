import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.recon import normalize_recon
from scripts.reddit_search import normalize_results, search


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples" / "reddit-search-response.json"


def fixture_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


class RedditSearchTests(unittest.TestCase):
    def test_normalizes_rdt_listing_and_deduplicates_sources(self):
        payload = fixture_payload()
        payload["data"]["data"]["children"].append(payload["data"]["data"]["children"][0])
        findings = normalize_results(payload, query="workflow", limit=10)
        self.assertEqual(len(findings), 2)
        self.assertEqual(findings[0]["platform"], "reddit")
        self.assertEqual(findings[0]["signal_type"], "social_post")
        self.assertEqual(findings[0]["confidence"], 0.3)
        self.assertTrue(findings[0]["url"].startswith("https://www.reddit.com/"))
        self.assertIn("post body is preserved", findings[0]["text"])

    def test_empty_rdt_listing_is_graceful(self):
        completed = subprocess.CompletedProcess(
            ["rdt"], 0, json.dumps({"ok": True, "data": {"kind": "Listing", "data": {"children": []}}}), ""
        )
        result = search("nothing", executable="rdt", runner=lambda *args, **kwargs: completed)
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["findings"], [])
        self.assertIn("no usable", result["reason"])

    def test_rate_limit_error_becomes_unavailable(self):
        completed = subprocess.CompletedProcess(
            ["rdt"],
            1,
            json.dumps({
                "ok": False,
                "schema_version": "1",
                "error": {"code": "rate_limited", "message": "Rate limited by Reddit"},
            }),
            "",
        )
        result = search("rate", executable="rdt", runner=lambda *args, **kwargs: completed)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("rate_limited", result["reason"])

    def test_malformed_rdt_payload_is_graceful(self):
        completed = subprocess.CompletedProcess(
            ["rdt"], 0, json.dumps({"ok": True, "schema_version": "1", "data": {"unexpected": []}}), ""
        )
        result = search("malformed", executable="rdt", runner=lambda *args, **kwargs: completed)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("invalid rdt output", result["reason"])

    def test_missing_rdt_executable_is_graceful(self):
        result = search("missing", executable="/path/that/does/not/exist")
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("executable not found", result["reason"])

    def test_rdt_timeout_is_graceful(self):
        def timeout_runner(command, **kwargs):
            raise subprocess.TimeoutExpired(command, 60)

        result = search("slow", executable="rdt", runner=timeout_runner)
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("provider unavailable", result["reason"])

    def test_command_is_routed_with_json_and_full_text_flags(self):
        seen: dict[str, list[str]] = {}

        def fake_runner(command, **kwargs):
            seen["command"] = command
            return subprocess.CompletedProcess(command, 0, json.dumps(fixture_payload()), "")

        # CI does not install rdt-cli. The injected runner must remain usable
        # when the real executable is absent.
        with patch("scripts.reddit_search.shutil.which", return_value=None):
            result = search("workflow", limit=2, executable="rdt", runner=fake_runner)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["findings"]), 2)
        self.assertEqual(seen["command"][1:3], ["search", "workflow"])
        self.assertIn("--json", seen["command"])
        self.assertIn("--full-text", seen["command"])

    def test_recon_compatibility_and_fixture_cli(self):
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "reddit.json"
            completed = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "cli.py"),
                    "reddit-search",
                    "workflow",
                    "--limit",
                    "2",
                    "--fixture",
                    str(FIXTURE),
                    "--json",
                    "--output",
                    str(output),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            provider = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(provider["status"], "ok")
            brief = normalize_recon({
                "question": "What is the community signal?",
                "generated_at": "2027-01-01T12:00:00Z",
                "providers": {"reddit": provider},
            })
            self.assertEqual(sum(signal["platform"] == "reddit" for signal in brief["signals"]), 2)
            self.assertTrue(all(signal["confidence"] == 0.3 for signal in brief["signals"] if signal["platform"] == "reddit"))


if __name__ == "__main__":
    unittest.main()
