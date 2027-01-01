#!/usr/bin/env python3
"""Finalize a report only when its complete evidence chain is valid."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from claim_ledger import load_ledger
from fact_check_claims import report_tasks, validate_verdict
from evidence_integrity import (
    artifact_digest,
    frozen_inputs,
    read_object,
    validate_coverage,
    validate_escalations,
    validate_fact_check,
    validate_source_access,
)
from io_utils import atomic_write_json, atomic_write_text, utc_now
from report_model import parse_frontmatter, parse_sources_section, split_sources
from verify_report import validate

FRONTMATTER_ORDER = [
    "status", "topic", "rounds", "sources_count", "semantic_verification",
    "structural_validation", "coverage", "confidence", "source_access",
    "registry_sha256", "claims_sha256", "report_sha256", "fact_check_sha256",
    "coverage_sha256", "escalations_sha256", "generated_at", "finalized_at",
]


def _rewrite_frontmatter(path: Path, updates: dict[str, object]) -> None:
    text = path.read_text(encoding="utf-8")
    current, body = parse_frontmatter(text)
    values = {**current, **{k: str(v) for k, v in updates.items()}}
    lines = ["---"]
    used = set()
    for key in FRONTMATTER_ORDER:
        if key in values:
            lines.append(f"{key}: {values[key]}")
            used.add(key)
    for key in sorted(set(values) - used):
        lines.append(f"{key}: {values[key]}")
    preserved_body = body
    lines.append("---")
    atomic_write_text(path, "\n".join(lines) + "\n" + preserved_body)


def _coverage_and_confidence(claims: list[dict]) -> tuple[str, str]:
    coverage, confidence = "complete", "high"
    for claim in claims:
        importance = str(claim.get("importance", "medium")).lower()
        verification = str(claim.get("verification", "unverified")).lower()
        claim_conf = str(claim.get("confidence", "medium")).lower()
        if verification not in {"supported", "partially_supported"}:
            coverage = "partial"
        if importance in {"high", "critical"} and verification != "supported":
            coverage, confidence = "partial", "low"
        elif claim_conf == "low" or verification == "partially_supported":
            confidence = "medium" if confidence == "high" else confidence
    if not claims:
        coverage, confidence = "partial", "low"
    return coverage, confidence


def _load_required(path: Path | None, label: str, errors: list[str]) -> dict | None:
    if path is None:
        errors.append(f"{label} artifact is required")
        return None
    if not path.is_file():
        errors.append(f"{label} artifact is missing: {path}")
        return None
    try:
        return read_object(path)
    except (OSError, ValueError) as exc:
        errors.append(f"{label} artifact is invalid: {exc}")
        return None


def _fact_check_complete(data: dict | None, claims: list[dict], errors: list[str], expected_tasks: dict | None = None) -> bool:
    if data is None:
        return False
    details = data.get("verdicts_detail")
    expected = {claim.get("id") for claim in claims}
    if not isinstance(details, dict) or set(details) != expected or not all(isinstance(item, dict) for item in details.values()):
        errors.append("fact-check must contain exactly one verdict for every claim")
        return False
    for cid, item in details.items():
        if item.get("verdict") != "supported":
            errors.append("fact-check contains a non-supported verdict")
            return False
        if expected_tasks is not None:
            task = expected_tasks.get(cid)
            if not task or item.get("task_sha256") != task.get("task_sha256"):
                errors.append(f"fact-check task_sha256 mismatch for {cid}")
                return False
            try:
                validate_verdict(task, item)
            except ValueError as exc:
                errors.append(f"fact-check verdict invalid for {cid}: {exc}")
                return False
            if item.get("report_alignment") != "consistent":
                errors.append(f"fact-check report_alignment is not consistent for {cid}")
                return False
            if item.get("evidence_source_id") not in {e["source_id"] for e in task["evidence_sources"]}:
                errors.append(f"fact-check evidence source mismatch for {cid}")
                return False
    precision = data.get("numeric_precision")
    numeric_claims = sum(bool(claim.get("claim") and __import__("re").search(r"\d", claim["claim"])) for claim in claims)
    if not isinstance(precision, dict) or precision.get("claims_with_numbers") != numeric_claims or precision.get("exact") != numeric_claims:
        errors.append("fact-check numeric_precision is incomplete")
        return False
    if data.get("problems") != [] or data.get("missing_verdicts") != []:
        errors.append("fact-check contains missing verdicts or problems")
        return False
    if data.get("supported") != len(details) or data.get("refuted") != 0 or data.get("not_found") != 0:
        errors.append("fact-check counts do not describe an all-supported result")
        return False
    return True


def finalize(
    report_path: Path,
    manifest_path: Path,
    registry_path: Path,
    claims_path: Path,
    *,
    semantic_verification: str,
    access_path: Path | None = None,
    escalations_path: Path | None = None,
    coverage_path: Path | None = None,
    fact_check_path: Path | None = None,
) -> dict:
    report_path, manifest_path = Path(report_path), Path(manifest_path)
    run_dir = report_path.parent
    access_path = access_path or run_dir / "source_access.json"
    coverage_path = coverage_path or run_dir / "coverage.json"
    escalations_path = escalations_path or run_dir / "escalations.json"
    fact_check_path = fact_check_path or run_dir / "claim_verification.json"
    errors: list[str] = []
    try:
        ledger = load_ledger(claims_path)
    except (OSError, ValueError) as exc:
        errors.append(f"claim ledger is invalid: {exc}")
        ledger = {"meta": {}, "claims": []}
    try:
        snapshot = frozen_inputs(claims_path, registry_path, report_path)
    except (OSError, ValueError, RuntimeError) as exc:
        errors.append(str(exc))
        snapshot = None
    registry = snapshot.registry if snapshot else {}
    claims = snapshot.claims if snapshot else ledger.get("claims", [])
    expected_tasks = report_tasks(snapshot) if snapshot else None

    _, body = parse_frontmatter(report_path.read_text(encoding="utf-8"))
    _, sources_text = split_sources(body)
    source_entries, _ = parse_sources_section(sources_text)
    coverage, confidence = _coverage_and_confidence(claims)

    access = _load_required(access_path, "source_access", errors)
    coverage_artifact = _load_required(coverage_path, "coverage", errors)
    escalations = _load_required(escalations_path, "escalations", errors)
    fact_check = _load_required(fact_check_path, "fact-check", errors)

    if snapshot:
        if access:
            errors.extend(validate_source_access(access, registry))
        if coverage_artifact:
            errors.extend(validate_coverage(coverage_artifact, ledger, registry))
        if fact_check:
            errors.extend(validate_fact_check(fact_check, ledger, registry, snapshot.digests["report_sha256"]))
        if escalations:
            errors.extend(validate_escalations(escalations, ledger, registry, fact_check))
    if not _fact_check_complete(fact_check, claims, errors, expected_tasks):
        pass
    if coverage_artifact and coverage_artifact.get("status") != "pass":
        errors.append("coverage artifact does not pass")
    if escalations and escalations.get("status") != "clean":
        errors.append("escalations artifact is not clean")
    access_status = "unavailable"
    if access and isinstance(access.get("sources"), dict):
        statuses = [item.get("status") for item in access["sources"].values()]
        access_status = "complete" if statuses and all(status == "ok" for status in statuses) else "partial"

    preflight = {
        "status": "pending", "sources_count": len(source_entries),
        "semantic_verification": semantic_verification,
        "structural_validation": "pending", "coverage": coverage,
        "confidence": confidence, "source_access": access_status,
        "registry_sha256": registry.get("registry_sha256", ""),
        "claims_sha256": ledger.get("meta", {}).get("ledger_sha256", ""),
        "report_sha256": snapshot.digests["report_sha256"] if snapshot else "",
    }
    _rewrite_frontmatter(report_path, preflight)
    structural_errors = validate(report_path, registry_path, claims_path, enforce_final_status=False)
    if structural_errors:
        errors.extend(structural_errors)
    structural = "passed" if not structural_errors else "failed"

    eligible = (
        semantic_verification == "passed" and not errors and structural == "passed"
        and coverage_artifact is not None and coverage_artifact.get("status") == "pass"
        and escalations is not None and escalations.get("status") == "clean"
        and access_status == "complete" and coverage == "complete"
        and _fact_check_complete(fact_check, claims, [], expected_tasks)
    )
    status = "validated" if eligible else "unverified_gaps"
    if escalations and escalations.get("status") == "needs_review":
        status = "needs_review"
    elif coverage_artifact and coverage_artifact.get("status") == "coverage_gap":
        status = "coverage_gap"

    try:
        manifest = read_object(manifest_path) if manifest_path.exists() else {}
    except (OSError, ValueError) as exc:
        errors.append(f"report manifest is invalid: {exc}")
        manifest = {}
    manifest.update({
        **preflight, "status": status, "structural_validation": structural,
        "validator_errors": errors, "finalized_at": utc_now(),
    })
    for name, artifact in (("fact_check", fact_check), ("coverage", coverage_artifact), ("escalations", escalations)):
        if artifact:
            manifest[f"{name}_sha256"] = artifact.get("artifact_sha256") or artifact_digest(artifact)
    atomic_write_json(manifest_path, manifest)
    _rewrite_frontmatter(report_path, {k: v for k, v in manifest.items() if k != "validator_errors"})
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--claims", required=True, type=Path)
    parser.add_argument("--semantic-verification", required=True, choices=["passed", "failed", "unavailable"])
    parser.add_argument("--access", type=Path)
    parser.add_argument("--escalations", type=Path)
    parser.add_argument("--coverage", type=Path)
    parser.add_argument("--fact-check", type=Path)
    args = parser.parse_args(argv)
    result = finalize(args.report, args.manifest, args.registry, args.claims,
                      semantic_verification=args.semantic_verification,
                      access_path=args.access, escalations_path=args.escalations,
                      coverage_path=args.coverage, fact_check_path=args.fact_check)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if result["status"] == "validated" else 1


if __name__ == "__main__":
    raise SystemExit(main())
