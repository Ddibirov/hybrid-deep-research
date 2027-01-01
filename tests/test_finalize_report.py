import json,tempfile,unittest
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'scripts'))

class FinalizerTests(unittest.TestCase):
    def make_artifacts(self,tmp,claim_verification='supported',claim_confidence='high',draft_status='validated'):
        from source_registry import init_registry,add_source,freeze_registry
        from claim_ledger import init_ledger,add_claim,freeze_ledger
        tmp=Path(tmp); registry=tmp/'source_registry.json'; claims=tmp/'claims.jsonl'; report=tmp/'report.md'; manifest=tmp/'report_manifest.json'
        init_registry(registry); add_source(registry,title='Official',url='https://example.com/source',source_type='official_docs',content='content',finding='finding'); freeze_registry(registry)
        init_ledger(claims); add_claim(claims,claim='Version is 1.2.3',claim_class='release',importance='high',evidence=[{'source_id':'S1','support':'direct'}],confidence=claim_confidence,verification=claim_verification); freeze_ledger(claims)
        report.write_text(f'''---\nstatus: {draft_status}\ntopic: Example\nrounds: 1\nsources_count: 999\nsemantic_verification: passed\nstructural_validation: passed\n---\n# Example\n\n## Findings\nVersion is 1.2.3 [S1] <!-- claims:C1 -->\n\n## Sources\n[S1] Official — https://example.com/source\n''',encoding='utf-8')
        manifest.write_text(json.dumps({'status':'pending','topic':'Example','rounds':1}),encoding='utf-8')
        from evidence_integrity import frozen_inputs, stamp_artifact
        from fact_check_claims import report_tasks
        from claim_ledger import load_ledger, ledger_digest
        from source_registry import load_registry, registry_digest
        snapshot = frozen_inputs(claims, registry, report)
        task_hash = report_tasks(snapshot)['C1']['task_sha256']
        fact = stamp_artifact({
            'generated_at': '2026-08-10T12:00:00Z',
            'claims_sha256': ledger_digest(load_ledger(claims)),
            'registry_sha256': registry_digest(load_registry(registry)),
            'report_sha256': snapshot.digests['report_sha256'],
            'total_claims_with_evidence': 1, 'verdicts': 1, 'supported': 1,
            'refuted': 0, 'not_found': 0, 'missing_verdicts': [],
            'problems': [], 'numeric_precision': {'claims_with_numbers': 1, 'exact': 1, 'rate': 1.0},
            'verdicts_detail': {'C1': {
                'claim_id': 'C1', 'verdict': 'supported', 'evidence_source_id': 'S1',
                'task_sha256': task_hash, 'report_alignment': 'consistent',
                'rationale': 'Fixture evidence directly supports the claim.',
                'checked_at': '2026-08-10T12:00:00Z',
                'numeric_check': {'match': 'match', 'claimed': ['1.2.3'], 'found': ['1.2.3']},
            }},
        })
        (tmp/'claim_verification.json').write_text(json.dumps(fact), encoding='utf-8')
        (tmp/'source_access.json').write_text(json.dumps(stamp_artifact({
            'version': 1, 'registry_sha256': registry_digest(load_registry(registry)),
            'checked_at': '2026-08-10T12:00:00Z', 'sources': {'S1': {
                'status': 'ok', 'http_code': 200, 'checked_at': '2026-08-10T12:00:00Z', 'method': 'HEAD',
            }},
        })), encoding='utf-8')
        (tmp/'coverage.json').write_text(json.dumps(stamp_artifact({
            'generated_at': '2026-08-10T12:00:00Z', 'claims_sha256': ledger_digest(load_ledger(claims)),
            'registry_sha256': registry_digest(load_registry(registry)), 'status': 'pass',
            'claims_checked': 1, 'gaps': [],
        })), encoding='utf-8')
        (tmp/'escalations.json').write_text(json.dumps(stamp_artifact({
            'generated_at': '2026-08-10T12:00:00Z', 'claims_sha256': ledger_digest(load_ledger(claims)),
            'registry_sha256': registry_digest(load_registry(registry)),
            'fact_check_sha256': fact['artifact_sha256'], 'status': 'clean', 'escalations': [],
        })), encoding='utf-8')
        return report,manifest,registry,claims

    def test_finalizer_overrides_self_certification_and_validates(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp,draft_status='validated')
            result=finalize(report,manifest,registry,claims,semantic_verification='passed')
            self.assertEqual(result['status'],'validated'); self.assertEqual(result['structural_validation'],'passed'); self.assertEqual(result['sources_count'],1); self.assertEqual(result['coverage'],'complete'); self.assertEqual(result['confidence'],'high')
            text=report.read_text(); self.assertIn('sources_count: 1',text); self.assertIn('status: validated',text)

    def test_semantic_failure_cannot_be_validated(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            result=finalize(report,manifest,registry,claims,semantic_verification='failed')
            self.assertEqual(result['status'],'unverified_gaps'); self.assertEqual(result['semantic_verification'],'failed')

    def test_partial_claim_coverage_is_unverified(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp,claim_verification='unverified',claim_confidence='low')
            result=finalize(report,manifest,registry,claims,semantic_verification='passed')
            self.assertEqual(result['status'],'unverified_gaps'); self.assertEqual(result['coverage'],'partial'); self.assertEqual(result['confidence'],'low')

    def test_finalizer_requires_frozen_registry_and_ledger(self):
        from finalize_report import finalize
        from source_registry import load_registry
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            data=load_registry(registry); data['frozen']=False; registry.write_text(json.dumps(data),encoding='utf-8')
            self.assertEqual(finalize(report,manifest,registry,claims,semantic_verification='passed')['status'], 'unverified_gaps')

    def test_escalations_needs_review_forbids_validated(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            esc=Path(tmp)/'escalations.json'
            esc.write_text(json.dumps({
                'status':'needs_review',
                'escalations':[{'claim_id':'C1','verdict':'refuted','reasons':['refuted'],
                                'conflicting_sources':['S1'],'recommended_action':'re-anchor'}],
            }),encoding='utf-8')
            result=finalize(report,manifest,registry,claims,semantic_verification='passed',escalations_path=esc)
            self.assertEqual(result['status'],'needs_review')

    def test_escalations_clean_allows_validated(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            esc=Path(tmp)/'escalations.json'
            result=finalize(report,manifest,registry,claims,semantic_verification='passed',escalations_path=esc)
            self.assertEqual(result['status'],'validated')

class IntegrityFinalizerTests(FinalizerTests):
    def test_tampered_frozen_registry_is_rejected(self):
        from finalize_report import finalize
        from source_registry import load_registry
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            data=load_registry(registry); data['sources'][0]['title']='tampered'; registry.write_text(json.dumps(data),encoding='utf-8')
            self.assertEqual(finalize(report,manifest,registry,claims,semantic_verification='passed')['status'], 'unverified_gaps')

    def test_tampered_frozen_claim_ledger_is_rejected(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report,manifest,registry,claims=self.make_artifacts(tmp)
            text=claims.read_text().replace('Version is 1.2.3','Version is 9.9.9'); claims.write_text(text)
            self.assertEqual(finalize(report,manifest,registry,claims,semantic_verification='passed')['status'], 'unverified_gaps')

class EvidenceIntegrityRegressionTests(FinalizerTests):
    def test_report_edit_cannot_be_validated_by_semantic_flag(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            report.write_text(report.read_text().replace("1.2.3", "9.9.9", 1), encoding="utf-8")
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertNotEqual(result["status"], "validated")
            self.assertTrue(any("report_sha256" in e or "task" in e for e in result["validator_errors"]))

    def test_missing_access_and_fact_check_cannot_validate(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            (Path(tmp) / "source_access.json").unlink()
            (Path(tmp) / "claim_verification.json").unlink()
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertEqual(result["status"], "unverified_gaps")
            self.assertTrue(any("artifact is missing" in e for e in result["validator_errors"]))

    def test_foreign_source_access_id_and_hash_cannot_validate(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            path = Path(tmp) / "source_access.json"
            data = json.loads(path.read_text())
            data["sources"]["S999"] = data["sources"]["S1"]
            path.write_text(json.dumps(data), encoding="utf-8")
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertNotEqual(result["status"], "validated")
            self.assertTrue(any("source_access" in e for e in result["validator_errors"]))

    def test_verdict_without_numeric_check_cannot_validate(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            path = Path(tmp) / "claim_verification.json"
            data = json.loads(path.read_text())
            del data["verdicts_detail"]["C1"]["numeric_check"]
            data["artifact_sha256"] = __import__("evidence_integrity").artifact_digest(data)
            path.write_text(json.dumps(data), encoding="utf-8")
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertNotEqual(result["status"], "validated")
            self.assertTrue(any("verdict invalid" in e for e in result["validator_errors"]))

    def test_inconsistent_fact_check_counts_cannot_validate(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            path = Path(tmp) / "claim_verification.json"
            data = json.loads(path.read_text())
            data["supported"] = 0
            data["artifact_sha256"] = __import__("evidence_integrity").artifact_digest(data)
            path.write_text(json.dumps(data), encoding="utf-8")
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertNotEqual(result["status"], "validated")
            self.assertTrue(any("count" in e for e in result["validator_errors"]))

    def test_finalization_is_idempotent_when_derived_frontmatter_changes(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            first = finalize(report, manifest, registry, claims, semantic_verification="passed")
            second = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertEqual(first["status"], "validated")
            self.assertEqual(second["status"], "validated")
            self.assertEqual(first["report_sha256"], second["report_sha256"])

    def test_corrupt_claim_ledger_returns_diagnostic_failure(self):
        from finalize_report import finalize
        with tempfile.TemporaryDirectory() as tmp:
            report, manifest, registry, claims = self.make_artifacts(tmp)
            claims.write_text("{broken\n", encoding="utf-8")
            result = finalize(report, manifest, registry, claims, semantic_verification="passed")
            self.assertNotEqual(result["status"], "validated")
            self.assertTrue(any("claim ledger" in e for e in result["validator_errors"]))
