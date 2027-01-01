import json, subprocess, sys
from http.server import BaseHTTPRequestHandler
import shutil,tempfile,unittest
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))

class IntegrationTests(unittest.TestCase):
    def run_fixture(self,name,mutate=None):
        from finalize_report import finalize
        from verify_report import validate
        src=ROOT/'fixtures'/name
        with tempfile.TemporaryDirectory() as tmp:
            dst=Path(tmp)/name; shutil.copytree(src,dst)
            if mutate: mutate(dst)
            result=finalize(dst/'report.md',dst/'report_manifest.json',dst/'source_registry.json',dst/'claims.jsonl',semantic_verification='passed')
            errors=validate(dst/'report.md',dst/'source_registry.json',dst/'claims.jsonl')
            return result,errors

    def test_english_fixture_validates_end_to_end(self):
        result,errors=self.run_fixture('valid-en'); self.assertEqual(result['status'],'validated'); self.assertEqual(errors,[])

    def test_spanish_fixture_validates_end_to_end(self):
        result,errors=self.run_fixture('valid-es'); self.assertEqual(result['status'],'validated'); self.assertEqual(errors,[])

    def test_corrupted_source_url_is_rejected(self):
        def mutate(dst):
            p=dst/'report.md'; p.write_text(p.read_text().replace('https://example.com/source','https://example.com/invented'))
        result,errors=self.run_fixture('valid-en',mutate); self.assertEqual(result['status'],'unverified_gaps'); self.assertTrue(any('source URL mismatch' in e for e in errors))

    def test_uncited_table_data_row_is_rejected(self):
        def mutate(dst):
            p=dst/'report.md'; p.write_text(p.read_text().replace('1.2.3 [S1] <!-- claims:C1 -->','1.2.3 <!-- claims:C1 -->'))
        result,errors=self.run_fixture('valid-en',mutate); self.assertEqual(result['status'],'unverified_gaps'); self.assertTrue(any('table' in e and 'missing source citation' in e for e in errors))

class LocalSourceHandler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200)
        self.end_headers()

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Version 1.2.3")

    def log_message(self, *_):
        pass


class CliEvidenceChainTests(unittest.TestCase):
    def run_cli(self, args, expected=0):
        result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result

    def test_real_cli_chain_is_validated_without_external_research(self):
        from http.server import ThreadingHTTPServer
        import threading
        server = ThreadingHTTPServer(("127.0.0.1", 0), LocalSourceHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        with tempfile.TemporaryDirectory() as td:
            run = Path(td)
            url = f"http://127.0.0.1:{server.server_address[1]}/source"
            registry = run / "source_registry.json"
            claims = run / "claims.jsonl"
            report = run / "report.md"
            manifest = run / "report_manifest.json"
            self.run_cli([str(ROOT / "scripts/source_registry.py"), "init", str(registry)])
            self.run_cli([str(ROOT / "scripts/source_registry.py"), "add", str(registry),
                          "--title", "Local official", "--url", url, "--source-type", "official_docs"])
            self.run_cli([str(ROOT / "scripts/source_registry.py"), "freeze", str(registry)])
            self.run_cli([str(ROOT / "scripts/claim_ledger.py"), "init", str(claims)])
            self.run_cli([str(ROOT / "scripts/claim_ledger.py"), "add", str(claims),
                          "--claim", "The stable release is version 1.2.3",
                          "--claim-class", "release", "--importance", "high",
                          "--source-id", "S1", "--confidence", "high",
                          "--verification", "supported"])
            self.run_cli([str(ROOT / "scripts/claim_ledger.py"), "freeze", str(claims)])
            report.write_text(f"""---
status: pending
topic: Local
rounds: 1
sources_count: 1
semantic_verification: pending
structural_validation: pending
---
# Local

## Findings
The stable release is version 1.2.3 [S1] <!-- claims:C1 -->

## Sources
[S1] Local official — {url}
""", encoding="utf-8")
            manifest.write_text(json.dumps({"status": "pending", "topic": "Local", "rounds": 1}))
            self.run_cli([str(ROOT / "scripts/verify_report.py"), str(report),
                          "--registry", str(registry), "--claims", str(claims)])
            self.run_cli([str(ROOT / "scripts/check_sources.py"), str(registry),
                          "--output", str(run / "source_access.json")])
            fc_dir = run / "fact_check"
            self.run_cli([str(ROOT / "scripts/fact_check_claims.py"), "prepare",
                          "--claims", str(claims), "--registry", str(registry),
                          "--report", str(report), "--out", str(fc_dir)])
            task = json.loads((fc_dir / "tasks/C1.json").read_text())
            verdict_dir = fc_dir / "verdicts"
            verdict_dir.mkdir()
            (verdict_dir / "C1.json").write_text(json.dumps({
                "claim_id": "C1", "task_sha256": task["task_sha256"],
                "verdict": "supported", "rationale": "Local response states the version.",
                "evidence_source_id": "S1", "report_alignment": "consistent",
                "numeric_check": {"match": "match", "claimed": ["1.2.3"], "found": ["1.2.3"]},
                "checked_at": "2026-08-10T12:00:00Z",
            }))
            self.run_cli([str(ROOT / "scripts/fact_check_claims.py"), "collect",
                          "--claims", str(claims), "--registry", str(registry),
                          "--report", str(report), "--verdicts", str(verdict_dir),
                          "--out", str(run / "claim_verification.json")])
            self.run_cli([str(ROOT / "scripts/check_coverage.py"), str(claims),
                          "--registry", str(registry), "--out", str(run / "coverage.json")])
            self.run_cli([str(ROOT / "scripts/escalations.py"), str(claims),
                          "--registry", str(registry), "--fact-check", str(run / "claim_verification.json"),
                          "--out", str(run / "escalations.json")])
            self.run_cli([str(ROOT / "scripts/finalize_report.py"), str(report),
                          "--manifest", str(manifest), "--registry", str(registry), "--claims", str(claims),
                          "--access", str(run / "source_access.json"),
                          "--coverage", str(run / "coverage.json"),
                          "--escalations", str(run / "escalations.json"),
                          "--fact-check", str(run / "claim_verification.json"),
                          "--semantic-verification", "passed"])
            self.run_cli([str(ROOT / "scripts/verify_report.py"), str(report),
                          "--registry", str(registry), "--claims", str(claims)])
            self.assertEqual(json.loads(manifest.read_text())["status"], "validated")
