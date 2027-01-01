import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.brief import BriefValidationError, render_brief, validate_brief

ROOT = Path(__file__).resolve().parents[1]


def valid_input() -> dict:
    return {
        "question": "What changed in the project?",
        "summary": "The project has a recent release and an open compatibility question.",
        "generated_at": "2027-01-01T12:00:00Z",
        "signals": [
            {
                "platform": "web",
                "title": "Release notes",
                "url": "https://example.com/releases/1",
                "text": "The release notes describe the current changes.",
                "signal_type": "fact",
                "confidence": 0.9,
            },
            {
                "platform": "github",
                "title": "Issue discussion",
                "url": "https://github.com/example/project/issues/1",
                "text": "The issue remains open.",
                "signal_type": "community",
                "confidence": 0.6,
            },
        ],
        "known": ["A release note exists."],
        "unknown": ["Whether the compatibility issue is resolved."],
    }


class BriefValidationTests(unittest.TestCase):
    def test_valid_input_renders_complete_brief(self):
        output = render_brief(valid_input())
        self.assertIn("status: brief_ready", output)
        self.assertIn('question: "What changed in the project?"', output)
        self.assertIn("signal_count: 2", output)
        self.assertIn("## Signals", output)
        self.assertIn("## What we know", output)
        self.assertIn("## What we do not know", output)
        self.assertIn('hdr research "What changed in the project?"', output)

    def test_missing_required_root_field_is_rejected(self):
        data = valid_input()
        del data["summary"]
        with self.assertRaisesRegex(BriefValidationError, "summary"):
            validate_brief(data)

    def test_platform_must_be_allowed(self):
        data = valid_input()
        data["signals"][0]["platform"] = "youtube"
        with self.assertRaisesRegex(BriefValidationError, "platform"):
            validate_brief(data)

    def test_url_must_be_absolute_http(self):
        data = valid_input()
        data["signals"][0]["url"] = "/relative/path"
        with self.assertRaisesRegex(BriefValidationError, "absolute"):
            validate_brief(data)

    def test_confidence_must_be_between_zero_and_one(self):
        for value in (-0.01, 1.01, True, "0.5"):
            data = valid_input()
            data["signals"][0]["confidence"] = value
            with self.subTest(value=value), self.assertRaisesRegex(BriefValidationError, "confidence"):
                validate_brief(data)

    def test_duplicate_source_urls_are_rejected_after_normalization(self):
        data = valid_input()
        data["signals"][1]["url"] = "https://EXAMPLE.com/releases/1/"
        with self.assertRaisesRegex(BriefValidationError, "duplicate"):
            validate_brief(data)

    def test_lack_of_data_marker_requires_matching_signal_type(self):
        data = valid_input()
        data["signals"][0]["text"] = "[LACK_OF_DATA] provider was unavailable"
        with self.assertRaisesRegex(BriefValidationError, "LACK_OF_DATA"):
            validate_brief(data)
        data["signals"][0]["signal_type"] = "lack_of_data"
        self.assertIn("brief_ready", render_brief(data))

    def test_lack_of_data_type_requires_marker(self):
        data = valid_input()
        data["signals"][0]["signal_type"] = "lack_of_data"
        with self.assertRaisesRegex(BriefValidationError, "LACK_OF_DATA"):
            validate_brief(data)

    def test_cli_writes_markdown_and_returns_validation_error(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            input_path = root / "findings.json"
            output_path = root / "brief.md"
            input_path.write_text(json.dumps(valid_input()), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "scripts/cli.py"), "brief", str(input_path), "--output", str(output_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("status: brief_ready", output_path.read_text(encoding="utf-8"))

            input_path.write_text(json.dumps({"question": "missing"}), encoding="utf-8")
            failed = subprocess.run(
                [sys.executable, str(ROOT / "scripts/cli.py"), "brief", str(input_path)],
                capture_output=True, text=True,
            )
            self.assertEqual(failed.returncode, 2)
            self.assertIn("missing required fields", failed.stderr)


if __name__ == "__main__":
    unittest.main()
