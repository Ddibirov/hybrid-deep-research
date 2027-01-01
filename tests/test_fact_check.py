"""Tests for fact_check_claims.py + eval_citations.py (arXiv citation triad)."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import fact_check_claims  # noqa: E402
import eval_citations  # noqa: E402


def make_run(tmp: Path) -> dict:
    """Registry + claims + report + access + verdicts, mirroring a finished run."""
    tmp.mkdir(parents=True, exist_ok=True)
    registry = {
        "version": 1, "frozen": True, "sources": [
            {"id": "S1", "title": "One", "url": "https://one.example.com",
             "canonical_url": "https://one.example.com", "source_type": "web"},
            {"id": "S2", "title": "Two", "url": "https://two.example.com",
             "canonical_url": "https://two.example.com", "source_type": "web"},
        ],
    }
    (tmp / "source_registry.json").write_text(json.dumps(registry), encoding="utf-8")

    claims = [
        {"id": "C1", "claim": "One supports X", "confidence": "high",
         "evidence": [{"source_id": "S1", "support": "direct"}]},
        {"id": "C2", "claim": "Two says Y", "confidence": "medium",
         "evidence": [{"source_id": "S2", "support": "direct"}]},
    ]
    lines = [json.dumps({"_meta": {"version": 1, "frozen": True}})] + [json.dumps(c) for c in claims]
    (tmp / "claims.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = """---
status: validated
---
# T

Claim one [S1]. <!-- claims: C1 -->
Claim two [S2]. <!-- claims: C2 -->

## Sources

[S1] One — https://one.example.com
[S2] Two — https://two.example.com
"""
    (tmp / "report.md").write_text(report, encoding="utf-8")

    access = {"version": 1, "sources": {
        "S1": {"status": "ok", "http_code": 200},
        "S2": {"status": "restricted", "http_code": 403},
    }}
    (tmp / "source_access.json").write_text(json.dumps(access), encoding="utf-8")

    return {"registry": registry, "claims": claims}


class TestFactCheckClaims(unittest.TestCase):
    def test_prepare_creates_tasks(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            out = tmp / "fc"
            rc = fact_check_claims.prepare(tmp / "claims.jsonl", tmp / "source_registry.json", out)
            self.assertEqual(rc, 0)
            self.assertTrue((out / "tasks" / "C1.json").exists())
            task = json.loads((out / "tasks" / "C1.json").read_text())
            self.assertEqual(task["evidence_sources"][0]["source_id"], "S1")
            self.assertEqual(task["evidence_sources"][0]["url"], "https://one.example.com")

    def test_collect_exit_zero_all_supported(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            verdicts = tmp / "v"
            verdicts.mkdir()
            for cid, verdict in [("C1", "supported"), ("C2", "supported")]:
                (verdicts / f"{cid}.json").write_text(json.dumps({
                    "claim_id": cid, "verdict": verdict, "rationale": "ok",
                    "numeric_check": {"match": "none", "claimed": [], "found": []},
                    "evidence_source_id": "S1" if cid == "C1" else "S2",
                }))
            out = tmp / "claim_verification.json"
            rc = fact_check_claims.collect(tmp / "claims.jsonl", verdicts, out)
            self.assertEqual(rc, 0)
            data = json.loads(out.read_text())
            self.assertEqual(data["supported"], 2)

    def test_collect_exit_one_on_refuted(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            verdicts = tmp / "v"
            verdicts.mkdir()
            (verdicts / "C1.json").write_text(json.dumps({
                "claim_id": "C1", "verdict": "refuted", "rationale": "page contradicts",
                "numeric_check": {"match": "none", "claimed": [], "found": []},
                "evidence_source_id": "S1",
            }))
            out = tmp / "claim_verification.json"
            rc = fact_check_claims.collect(tmp / "claims.jsonl", verdicts, out)
            self.assertEqual(rc, 1)
            data = json.loads(out.read_text())
            self.assertEqual(data["refuted"], 1)

    def test_collect_flags_missing_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            verdicts = tmp / "v"
            verdicts.mkdir()
            out = tmp / "claim_verification.json"
            rc = fact_check_claims.collect(tmp / "claims.jsonl", verdicts, out)
            self.assertEqual(rc, 1)
            data = json.loads(out.read_text())
            self.assertEqual(sorted(data["missing_verdicts"]), ["C1", "C2"])

    def test_prepare_extracts_claimed_numbers(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            out = tmp / "fc"
            fact_check_claims.prepare(tmp / "claims.jsonl", tmp / "source_registry.json", out)
            # C1 has no numbers
            task = json.loads((out / "tasks" / "C1.json").read_text())
            self.assertEqual(task["claimed_numbers"], [])

    def test_collect_numeric_precision(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            verdicts = tmp / "v"
            verdicts.mkdir()
            (verdicts / "C1.json").write_text(json.dumps({
                "claim_id": "C1", "verdict": "supported", "rationale": "ok",
                "evidence_source_id": "S1",
                "numeric_check": {"match": "match", "claimed": ["99"], "found": ["99"]},
            }))
            (verdicts / "C2.json").write_text(json.dumps({
                "claim_id": "C2", "verdict": "supported", "rationale": "ok",
                "evidence_source_id": "S2",
                "numeric_check": {"match": "none", "claimed": [], "found": []},
            }))
            out = tmp / "claim_verification.json"
            fact_check_claims.collect(tmp / "claims.jsonl", verdicts, out)
            data = json.loads(out.read_text())
            self.assertEqual(data["numeric_precision"], {"claims_with_numbers": 0, "exact": 0, "rate": None})
            self.assertTrue(data["problems"])

    def test_collect_rejects_invalid_numeric_check(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            verdicts = tmp / "v"
            verdicts.mkdir()
            (verdicts / "C1.json").write_text(json.dumps({
                "claim_id": "C1", "verdict": "supported", "rationale": "ok",
                "evidence_source_id": "S1",
                "numeric_check": {"match": "bogus"},
            }))
            out = tmp / "claim_verification.json"
            rc = fact_check_claims.collect(tmp / "claims.jsonl", verdicts, out)
            self.assertEqual(rc, 1)
            data = json.loads(out.read_text())
            self.assertTrue(any("numeric_check" in p for p in data["problems"]))


class VerdictIntegrityTests(unittest.TestCase):
    def setUp(self):
        import shutil
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = shutil.copytree(SCRIPTS.parent / "fixtures/valid-en", Path(tmp.name) / "run")
        self.claims = self.run_dir / "claims.jsonl"
        self.registry = self.run_dir / "source_registry.json"
        self.report = self.run_dir / "report.md"
        self.fc = self.run_dir / "fc"
        self.out = self.run_dir / "summary.json"
        self.verdicts = self.fc / "verdicts"
        self.verdicts.mkdir(parents=True)
        fact_check_claims.prepare(self.claims, self.registry, self.fc, self.report)
        for cid, value in (("C1", "1.2.3"), ("C2", "2026-08-10")):
            task = json.loads((self.fc / "tasks" / f"{cid}.json").read_text())
            self.assertEqual(task["claimed_numbers"], [value])
            verdict = {"claim_id": cid, "task_sha256": task["task_sha256"],
                       "rationale": "Test evidence", "checked_at": "2026-08-10T12:00:00Z",
                       "evidence_source_id": "S1", "verdict": "supported", "report_alignment": "consistent",
                       "numeric_check": {"match": "match", "claimed": [value], "found": [value]}}
            (self.verdicts / f"{cid}.json").write_text(json.dumps(verdict))
        self.c1 = self.verdicts / "C1.json"

    def collect(self, expected=1):
        rc = fact_check_claims.collect(self.claims, self.verdicts, self.out, self.registry, self.report)
        self.assertEqual(rc, expected)
        return json.loads(self.out.read_text())

    def test_numeric_version_and_date_exact(self):
        task = json.loads((self.fc / "tasks/C1.json").read_text())
        self.assertEqual(len(task["report_excerpts"]), 2)
        data = self.collect(0)
        self.assertEqual(data["numeric_precision"], {"claims_with_numbers": 2, "exact": 2, "rate": 1.0})
        self.assertEqual(data["report_sha256"], task["report_sha256"])

    def test_missing_numeric_check_and_missing_verdict_count_as_zero_of_two(self):
        v = json.loads(self.c1.read_text())
        del v["numeric_check"]
        self.c1.write_text(json.dumps(v))
        (self.verdicts / "C2.json").unlink()
        data = self.collect()
        self.assertEqual(data["numeric_precision"], {"claims_with_numbers": 2, "exact": 0, "rate": 0.0})
        self.assertIn("numeric_check", data["problems"][0])

    def test_source_must_belong_to_this_claim_even_if_registered(self):
        make_run(self.run_dir)
        for cid in ("C1", "C2"):
            (self.verdicts / f"{cid}.json").write_text(json.dumps({
                "claim_id": cid, "verdict": "supported", "evidence_source_id": "S2",
                "numeric_check": {"match": "none", "claimed": [], "found": []}}))
        rc = fact_check_claims.collect(self.claims, self.verdicts, self.out, self.registry)
        self.assertEqual(rc, 1)
        data = json.loads(self.out.read_text())
        self.assertEqual(data["missing_verdicts"], ["C1"])
        self.assertIn("evidence_source_id", data["problems"][0])

    def test_report_edit_cannot_rebind_old_verdict(self):
        self.report.write_text(self.report.read_text().replace("1.2.3", "9.9.9", 1))
        fact_check_claims.prepare(self.claims, self.registry, self.fc, self.report)
        data = self.collect()
        self.assertEqual(data["verdicts"], 0)
        self.assertIn("stale task_sha256", data["problems"][0])

    def test_duplicate_verdict_rejected(self):
        (self.verdicts / "C1-copy.json").write_text(self.c1.read_text())
        self.assertIn("duplicate", self.collect()["problems"][0])

    def test_numeric_mismatch_cannot_claim_support(self):
        v = json.loads(self.c1.read_text())
        for check in (
            {"match": "match", "claimed": ["9.9.9"], "found": ["9.9.9"]},
            {"match": "match", "claimed": ["1.2.3"], "found": ["9.9.9"]},
            {"match": "mismatch", "claimed": ["1.2.3"], "found": ["9.9.9"]},
            {"match": "none", "claimed": [], "found": []},
        ):
            v["numeric_check"] = check
            self.c1.write_text(json.dumps(v))
            data = self.collect()
            self.assertEqual(data["numeric_precision"]["rate"], 0.5)
            self.assertIn("numeric_check", data["problems"][0])

    def test_refuted_mismatch_preserved_for_escalations(self):
        v = json.loads(self.c1.read_text())
        v["numeric_check"].update(match="mismatch", found=["9.9.9"])
        v["verdict"] = "refuted"
        self.c1.write_text(json.dumps(v))
        self.assertEqual(self.collect()["refuted"], 1)

    def test_inconsistent_report_is_not_a_positive_review(self):
        v = json.loads(self.c1.read_text())
        v["report_alignment"] = "inconsistent"
        self.c1.write_text(json.dumps(v))
        self.assertEqual(self.collect()["supported"], 2)

    def test_unbound_summary_cannot_inherit_a_report_digest(self):
        self.assertEqual(fact_check_claims.collect(self.claims, self.verdicts, self.out), 0)
        self.assertNotIn("report_sha256", json.loads(self.out.read_text()))


class TestEvalCitations(unittest.TestCase):
    def test_score_all_dimensions(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            # fake fact-check output
            (tmp / "claim_verification.json").write_text(json.dumps({
                "verdicts": 2, "supported": 1, "refuted": 1, "not_found": 0,
            }), encoding="utf-8")
            rc = eval_citations.score(tmp, None, None, None, None)
            self.assertEqual(rc, 0)
            data = json.loads((tmp / "eval_citations.json").read_text())
            self.assertEqual(data["link_works"]["ok_or_restricted"], 2)
            self.assertEqual(data["link_works"]["checked"], 2)
            self.assertEqual(data["relevant_content"]["cited_in_report"], 2)
            self.assertEqual(data["fact_check"]["supported"], 1)

    def test_score_reports_numeric_precision(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            run = make_run(tmp)
            (tmp / "claim_verification.json").write_text(json.dumps({
                "verdicts": 2, "supported": 2, "refuted": 0, "not_found": 0,
                "numeric_precision": {"claims_with_numbers": 2, "exact": 1, "rate": 0.5},
            }), encoding="utf-8")
            eval_citations.score(tmp, None, None, None, None)
            data = json.loads((tmp / "eval_citations.json").read_text())
            self.assertEqual(data["fact_check"]["numeric_precision"]["rate"], 0.5)

    def test_cli_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            make_run(tmp)
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "eval_citations.py"), str(tmp)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("Link Works", r.stdout)


if __name__ == "__main__":
    unittest.main()
