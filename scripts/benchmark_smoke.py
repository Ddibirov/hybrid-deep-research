#!/usr/bin/env python3
"""Run a deterministic, offline benchmark of the evidence-integrity gate.

This is intentionally separate from the answer-quality benchmark in
``evals/questions.json``. It proves that the runtime accepts a complete bound
run and rejects common integrity failures without a model, search backend, or
network access.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from evidence_integrity import artifact_digest, read_object
from finalize_report import finalize

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "valid-en"


def _run_case(root: Path, name: str, mutate, expected: str) -> dict:
    run = root / name
    shutil.copytree(FIXTURE, run)
    if mutate:
        mutate(run)
    result = finalize(
        run / "report.md",
        run / "report_manifest.json",
        run / "source_registry.json",
        run / "claims.jsonl",
        semantic_verification="passed",
    )
    observed = result.get("status")
    return {
        "name": name,
        "expected_status": expected,
        "observed_status": observed,
        "passed": observed == expected,
    }


def _tamper_report(run: Path) -> None:
    path = run / "report.md"
    path.write_text(path.read_text(encoding="utf-8").replace("1.2.3", "9.9.9", 1), encoding="utf-8")


def _remove_coverage(run: Path) -> None:
    (run / "coverage.json").unlink()


def _foreign_access_id(run: Path) -> None:
    path = run / "source_access.json"
    data = read_object(path)
    data["sources"]["S999"] = {"status": "ok", "checked_at": "now", "method": "HEAD"}
    data["artifact_sha256"] = artifact_digest(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_smoke() -> dict:
    with tempfile.TemporaryDirectory(prefix="hdr-benchmark-") as temp:
        root = Path(temp)
        scenarios = [
            _run_case(root, "valid-run", None, "validated"),
            _run_case(root, "tampered-report", _tamper_report, "unverified_gaps"),
            _run_case(root, "missing-coverage", _remove_coverage, "unverified_gaps"),
            _run_case(root, "foreign-access-id", _foreign_access_id, "unverified_gaps"),
        ]
    return {
        "benchmark": "evidence-integrity-smoke",
        "version": 1,
        "offline": True,
        "scenarios": scenarios,
        "passed": all(item["passed"] for item in scenarios),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print machine-readable output")
    args = parser.parse_args(argv)
    result = run_smoke()
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"{result['benchmark']}: {'PASS' if result['passed'] else 'FAIL'}")
        for item in result["scenarios"]:
            print(f"  {item['name']}: {item['observed_status']} (expected {item['expected_status']})")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
