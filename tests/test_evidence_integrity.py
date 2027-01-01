import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from evidence_integrity import frozen_inputs, read_object, report_digest


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = shutil.copytree(ROOT / "fixtures/valid-en", Path(tmp.name) / "run")
        self.registry = self.run_dir / "source_registry.json"
        self.claims = self.run_dir / "claims.jsonl"
        self.report = self.run_dir / "report.md"

    def snapshot(self):
        return frozen_inputs(self.claims, self.registry, self.report)

    def test_digest_ignores_service_header_and_line_endings_only(self):
        snap = self.snapshot()
        digest = snap.digests["report_sha256"]
        self.assertEqual(digest, report_digest(snap.report.replace("pending", "passed").replace("\n", "\r\n")))
        for old in ("1.2.3", "| Version |", "example.com", "<!-- claims:C1 -->"):
            self.assertNotEqual(digest, report_digest(snap.report.replace(old, "edited", 1)))
        self.assertNotEqual(digest, report_digest(snap.report + " "))

    def test_snapshot_uses_frozen_identities(self):
        digests = self.snapshot().digests
        self.assertEqual(digests["registry_sha256"], read_object(self.registry)["registry_sha256"])
        meta = json.loads(self.claims.read_text().splitlines()[0])["_meta"]
        self.assertEqual(digests["claims_sha256"], meta["ledger_sha256"])

    def test_unfrozen_inputs_fail(self):
        self.claims.write_text(self.claims.read_text().replace('"frozen": true', '"frozen": false'))
        with self.assertRaisesRegex(RuntimeError, "ledger must be frozen"):
            self.snapshot()

    def test_corrupted_ledger_fails(self):
        self.claims.write_text(self.claims.read_text().replace("1.2.3", "9.9.9"))
        with self.assertRaisesRegex(RuntimeError, "ledger integrity"):
            self.snapshot()

    def test_corrupted_registry_fails(self):
        self.registry.write_text(self.registry.read_text().replace("example.com", "example.org"))
        with self.assertRaisesRegex(RuntimeError, "registry integrity"):
            self.snapshot()

    def test_ambiguous_evidence_is_rejected(self):
        for text in ('{"status":"pass","status":"fail"}', '[]', '{"x":NaN}'):
            self.registry.write_text(text)
            with self.assertRaises(ValueError):
                read_object(self.registry)
        self.claims.write_text(self.claims.read_text() + self.claims.read_text().splitlines()[0])
        with self.assertRaisesRegex(ValueError, "duplicate ledger metadata"):
            self.snapshot()
