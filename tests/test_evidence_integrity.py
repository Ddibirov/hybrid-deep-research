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

    def test_digest_covers_semantic_frontmatter(self):
        snap = self.snapshot()
        self.assertNotEqual(snap.digests["report_sha256"], report_digest(
            snap.report.replace("topic: Example", "topic: Changed", 1)))
        self.assertNotEqual(snap.digests["report_sha256"], report_digest(
            snap.report.replace("rounds: 1", "rounds: 2", 1)))

    def test_snapshot_uses_frozen_identities(self):
        digests = self.snapshot().digests
        self.assertEqual(digests["registry_sha256"], read_object(self.registry)["registry_sha256"])
        meta = json.loads(self.claims.read_text().splitlines()[0])["_meta"]
        self.assertEqual(digests["claims_sha256"], meta["ledger_sha256"])

    def test_frontmatter_rewrite_preserves_report_body_identity(self):
        from finalize_report import _rewrite_frontmatter
        original = self.report.read_text(encoding="utf-8").replace("---\n# Example", "---\n\n# Example", 1) + "tail  \n\n"
        self.report.write_text(original, encoding="utf-8")
        before = report_digest(original)
        _rewrite_frontmatter(self.report, {"status": "pending", "generated_at": "now"})
        after = self.report.read_text(encoding="utf-8")
        self.assertEqual(before, report_digest(after))
        self.assertTrue(after.endswith("tail  \n\n"))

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

class ArtifactValidationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = shutil.copytree(ROOT / "fixtures/valid-en", Path(tmp.name) / "run")
        from claim_ledger import load_ledger
        from source_registry import load_registry
        self.ledger = load_ledger(self.run_dir / "claims.jsonl")
        self.registry_data = load_registry(self.run_dir / "source_registry.json")

    def test_artifacts_require_hashes_and_exact_ids(self):
        from evidence_integrity import stamp_artifact, validate_source_access, validate_coverage
        access = stamp_artifact({"version": 1, "checked_at": "now",
            "registry_sha256": self.registry_data["registry_sha256"],
            "sources": {"S1": {"status": "ok", "checked_at": "now", "method": "HEAD"}}})
        self.assertEqual(validate_source_access(access, self.registry_data), [])
        access["sources"]["S999"] = {"status": "restricted"}
        self.assertIn("source IDs", " ".join(validate_source_access(access, self.registry_data)))
        del access["sources"]["S999"]
        self.assertEqual(validate_source_access(access, self.registry_data), [])
        access["registry_sha256"] = "bad"
        self.assertIn("registry_sha256", " ".join(validate_source_access(access, self.registry_data)))
        coverage = stamp_artifact({"claims_sha256": "bad", "registry_sha256": self.registry_data["registry_sha256"],
            "claims_checked": 2, "status": "pass", "gaps": []})
        self.assertIn("claims_sha256", " ".join(validate_coverage(coverage, self.ledger, self.registry_data)))

    def test_fact_check_and_escalations_are_bound(self):
        from evidence_integrity import stamp_artifact, validate_fact_check, validate_escalations, artifact_digest
        fc = stamp_artifact({"claims_sha256": "x", "registry_sha256": "y", "verdicts": 0,
            "verdicts_detail": {}, "generated_at": "now"})
        self.assertTrue(validate_fact_check(fc, self.ledger, self.registry_data))
        esc = stamp_artifact({"claims_sha256": "x", "registry_sha256": "y",
            "fact_check_sha256": artifact_digest(fc), "status": "clean", "escalations": []})
        self.assertTrue(validate_escalations(esc, self.ledger, self.registry_data, fc))

    def test_artifact_statuses_must_agree_with_contents(self):
        from evidence_integrity import stamp_artifact, validate_coverage, validate_escalations
        coverage = stamp_artifact({
            "generated_at": "now", "claims_sha256": "bad", "registry_sha256": "bad",
            "status": "pass", "claims_checked": 2, "gaps": [{"rule": "test"}],
        })
        self.assertIn("coverage status", " ".join(validate_coverage(coverage, self.ledger, self.registry_data)))
        esc = stamp_artifact({
            "claims_sha256": "bad", "registry_sha256": "bad", "status": "clean",
            "escalations": [{"claim_id": "C1"}],
        })
        self.assertIn("clean escalations", " ".join(validate_escalations(esc, self.ledger, self.registry_data)))
