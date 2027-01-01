import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.brief import BriefValidationError
from scripts.recon import normalize_recon

ROOT = Path(__file__).resolve().parents[1]


def recon_input() -> dict:
    return {
        "question": "What is the current signal?",
        "generated_at": "2027-01-01T12:00:00Z",
        "providers": {
            "web": {"status": "ok", "findings": [{
                "title": "Web result", "url": "https://example.com/a", "text": "A web signal.",
                "signal_type": "fact", "confidence": 0.8,
            }]},
            "reddit": {"status": "unavailable", "reason": "no Reddit session"},
            "x": {"status": "ok", "findings": [{
                "title": "Social result", "url": "https://x.com/a/status/1", "text": "A social signal.",
                "signal_type": "community", "confidence": 0.4,
            }]},
        },
    }


class ReconTests(unittest.TestCase):
    def test_normalizes_provider_findings_to_brief_contract(self):
        result = normalize_recon(recon_input())
        self.assertEqual(result["question"], "What is the current signal?")
        self.assertEqual([s["platform"] for s in result["signals"]].count("web"), 1)
        self.assertEqual([s["platform"] for s in result["signals"]].count("reddit"), 1)
        reddit = next(s for s in result["signals"] if s["platform"] == "reddit")
        self.assertEqual(reddit["signal_type"], "lack_of_data")
        self.assertIn("[LACK_OF_DATA]", reddit["text"])
        self.assertIn("No data was available from hacker_news.", result["unknown"])

    def test_missing_providers_become_explicit_lack_of_data_signals(self):
        result = normalize_recon({
            "question": "q", "generated_at": "now", "providers": {},
        })
        self.assertEqual(len(result["signals"]), 5)
        self.assertTrue(all(signal["signal_type"] == "lack_of_data" for signal in result["signals"]))
        self.assertTrue(all(signal["confidence"] == 0.0 for signal in result["signals"]))

    def test_unknown_provider_is_rejected(self):
        data = recon_input()
        data["providers"]["youtube"] = {"status": "unavailable", "reason": "unsupported"}
        with self.assertRaisesRegex(BriefValidationError, "unknown providers"):
            normalize_recon(data)

    def test_provider_findings_are_deduplicated_by_brief_validation(self):
        data = recon_input()
        data["providers"]["x"]["findings"][0]["url"] = "https://EXAMPLE.com/a/"
        with self.assertRaisesRegex(BriefValidationError, "duplicate"):
            normalize_recon(data)

    def test_provider_status_and_findings_shape_are_validated(self):
        data = recon_input()
        data["providers"]["web"]["status"] = "broken"
        with self.assertRaisesRegex(BriefValidationError, "status"):
            normalize_recon(data)
        data = recon_input()
        data["providers"]["web"]["findings"][0].pop("title")
        with self.assertRaisesRegex(BriefValidationError, "title"):
            normalize_recon(data)

    def test_real_cli_emits_existing_brief_shape(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / "recon.json"
            output = root / "brief.md"
            source.write_text(json.dumps(recon_input()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/cli.py"), "recon", str(source), "--output", str(output)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            rendered = output.read_text(encoding="utf-8")
            self.assertIn("status: brief_ready", rendered)
            self.assertIn("[LACK_OF_DATA]", rendered)
            self.assertIn("## Signals", rendered)


if __name__ == "__main__":
    unittest.main()
