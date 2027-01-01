#!/usr/bin/env python3
"""Structured human escalation for unresolved research claims.

Machine-readable escalation file (escalations.json) replacing prose-only
blocks. Built from the fact-check verdicts + the frozen claim ledger.

A claim becomes an escalation when it reaches the final stage with an
unresolved problem:
  - refuted  — source contradicts the claim
  - not_found — evidence does not address the claim
  - numeric mismatch — claimed number does not appear in the source
  - low confidence (no escalation by itself, but recorded for the manual
    review block in the report)

The deterministic rule (v4.8.0): if any `refuted` claim survives to the final
report, the run MUST be `status: needs_review` — `validated` is forbidden.
`finalize_report.py` enforces this by reading escalations.json.

Usage:
  python3 scripts/escalations.py "$RUN/claims.jsonl" \
      --registry "$RUN/source_registry.json" \
      --fact-check "$RUN/claim_verification.json" \
      --out "$RUN/escalations.json"

Exit codes: 0 = written (may contain escalations); 2 = usage/input error.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from evidence_integrity import read_object, stamp_artifact
from claim_ledger import load_ledger, ledger_digest
from source_registry import registry_digest
from io_utils import atomic_write_json, utc_now
from source_registry import load_registry

ACTIONS = ("re-anchor", "drop", "keep-with-caveat")


def _load_json(path: Path) -> dict | None:
    try:
        return read_object(path)
    except (OSError, ValueError):
        return None


def build(
    claims_path: Path,
    registry_path: Path,
    fact_check_path: Path | None,
) -> dict:
    registry = load_registry(registry_path)
    sources = {s["id"]: s for s in registry.get("sources", [])}

    claims = load_ledger(claims_path).get("claims", [])
    by_id = {c["id"]: c for c in claims}

    verdicts: dict[str, dict] = {}
    fact_check_data = None
    if fact_check_path is not None:
        if not fact_check_path.exists():
            raise FileNotFoundError(f"fact-check artifact not found: {fact_check_path}")
        fact_check_data = _load_json(fact_check_path)
        if not isinstance(fact_check_data, dict) or not isinstance(fact_check_data.get("verdicts_detail"), dict):
            raise ValueError("fact-check artifact must contain a verdicts_detail object")
        verdicts = fact_check_data["verdicts_detail"]
        valid_verdicts = {"supported", "refuted", "not_found"}
        if set(verdicts) != set(by_id):
            raise ValueError("fact-check must contain exactly one verdict per claim")
        for cid, verdict in verdicts.items():
            if cid not in by_id or not isinstance(verdict, dict) or verdict.get("verdict") not in valid_verdicts:
                raise ValueError(f"fact-check contains an invalid claim verdict: {cid}")

    escalations: list[dict] = []
    for cid, claim in by_id.items():
        verdict = verdicts.get(cid) or {}
        v = verdict.get("verdict")
        nc = verdict.get("numeric_check") or {}
        reasons: list[str] = []
        if v == "refuted":
            reasons.append("refuted")
        if v == "not_found":
            reasons.append("not_found")
        if nc.get("match") == "mismatch":
            reasons.append("numeric_mismatch")
        if str(claim.get("confidence", "medium")).lower() == "low":
            reasons.append("low_confidence")
        if not reasons:
            continue

        # recommended action
        action = "keep-with-caveat"
        if "refuted" in reasons or "numeric_mismatch" in reasons:
            action = "re-anchor"
        conflicting = []
        for e in claim.get("evidence", []):
            sid = e.get("source_id") if isinstance(e, dict) else None
            if sid and sid in sources:
                conflicting.append(sid)

        escalations.append({
            "claim_id": cid,
            "verdict": v or "unknown",
            "reasons": reasons,
            "conflicting_sources": conflicting,
            "recommended_action": action,
            "recommended_actions": [a for a in ACTIONS if a != action] or ACTIONS,
            "claim": claim.get("claim", "")[:300],
        })

    has_refuted = any("refuted" in e["reasons"] or "numeric_mismatch" in e["reasons"] for e in escalations)
    status = "needs_review" if has_refuted else ("review_recommended" if escalations else "clean")
    fact_sha = None
    if fact_check_path is not None and fact_check_data is not None:
        from evidence_integrity import artifact_digest
        fact_sha = artifact_digest(fact_check_data)
    return stamp_artifact({
        "generated_at": utc_now(),
        "claims_sha256": ledger_digest(load_ledger(claims_path)),
        "registry_sha256": registry_digest(registry),
        "fact_check_sha256": fact_sha,
        "status": status,
        "escalations": escalations,
        "rule": "refuted or numeric-mismatch claim in final report ⇒ status: needs_review; validated forbidden (enforced by finalize_report.py)",
    })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("claims", type=Path)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--fact-check", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    if not args.claims.is_file():
        print(f"ERROR: claims file not found: {args.claims}", file=sys.stderr)
        return 2
    if not args.registry.is_file():
        print(f"ERROR: registry not found: {args.registry}", file=sys.stderr)
        return 2

    try:
        result = build(args.claims, args.registry, args.fact_check)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    atomic_write_json(args.out, result)
    print(f"Escalations: {result['status']} — {len(result['escalations'])} claim(s) need attention → {args.out}")
    for e in result["escalations"]:
        print(f"  {e['claim_id']}: {', '.join(e['reasons'])} → {e['recommended_action']} (sources: {e['conflicting_sources']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
