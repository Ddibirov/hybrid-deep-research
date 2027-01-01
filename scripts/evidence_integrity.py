"""Shared input identities for the evidence chain. No semantic judgments here."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from claim_ledger import ledger_digest, load_ledger, verify_ledger_integrity
from io_utils import canonical_json, sha256_text, strict_json_loads
from report_model import parse_frontmatter
from source_registry import load_registry, registry_digest, verify_registry_integrity


def read_object(path: Path) -> dict:
    data = strict_json_loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: expected a JSON object")
    return data


def report_digest(text: str) -> str:
    """Hash stable report content while ignoring finalizer-managed metadata."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    frontmatter, body = parse_frontmatter(normalized)
    volatile = {
        "status", "semantic_verification", "structural_validation", "coverage",
        "confidence", "source_access", "sources_count", "registry_sha256", "claims_sha256",
        "report_sha256", "fact_check_sha256", "coverage_sha256",
        "escalations_sha256", "generated_at", "finalized_at", "validator_errors",
    }
    stable_frontmatter = {key: value for key, value in frontmatter.items() if key not in volatile}
    return sha256_text(canonical_json({"frontmatter": stable_frontmatter, "body": body}))


def input_digests(ledger: dict, registry: dict) -> dict:
    """Also usable for diagnostics on drafts. Finalization requires frozen_inputs."""
    return {"claims_sha256": ledger_digest(ledger), "registry_sha256": registry_digest(registry)}


@dataclass(frozen=True)
class Snapshot:
    claims: list[dict]
    registry: dict
    report: str
    digests: dict[str, str]


def _check_ids(items: list, prefix: str) -> set[str]:
    seen = set()
    if not isinstance(items, list):
        raise ValueError(f"expected a list of {prefix} records")
    for item in items:
        key = item.get("id") if isinstance(item, dict) else None
        if not isinstance(key, str) or not re.fullmatch(prefix + r"\d+", key) or key in seen:
            raise ValueError(f"invalid or duplicate {prefix} ID: {key!r}")
        seen.add(key)
    return seen


def frozen_inputs(claims_path: Path, registry_path: Path, report_path: Path) -> Snapshot:
    ledger = load_ledger(claims_path)
    registry = load_registry(registry_path)
    if not isinstance(registry, dict) or registry.get("frozen") is not True:
        raise RuntimeError("source registry must be frozen")
    if ledger["meta"].get("frozen") is not True:
        raise RuntimeError("claim ledger must be frozen")
    if not verify_registry_integrity(registry):
        raise RuntimeError("source registry integrity check failed")
    if not verify_ledger_integrity(ledger):
        raise RuntimeError("claim ledger integrity check failed")

    sources = _check_ids(registry.get("sources"), "S")
    _check_ids(ledger["claims"], "C")
    for claim in ledger["claims"]:
        text = claim.get("claim")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{claim['id']}: empty claim")
        evidence = claim.get("evidence", [])
        if not isinstance(evidence, list):
            raise ValueError(f"{claim['id']}: invalid evidence")
        for entry in evidence:
            sid = entry.get("source_id") if isinstance(entry, dict) else None
            if not isinstance(sid, str) or sid not in sources:
                raise ValueError(f"{claim['id']}: unknown evidence source {sid!r}")
    report = Path(report_path).read_text(encoding="utf-8")
    digests = input_digests(ledger, registry)
    digests["report_sha256"] = report_digest(report)
    return Snapshot(ledger["claims"], registry, report, digests)

IDENTITY_FIELDS = {"claims_sha256", "registry_sha256", "report_sha256", "fact_check_sha256", "artifact_sha256"}


def artifact_digest(data: dict) -> str:
    return __import__("hashlib").sha256(
        __import__("json").dumps({k: v for k, v in data.items() if k not in {"artifact_sha256"}},
                                ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def stamp_artifact(data: dict) -> dict:
    result = dict(data)
    result["artifact_sha256"] = artifact_digest(result)
    return result


def verify_artifact(data: dict) -> bool:
    expected = data.get("artifact_sha256")
    return isinstance(expected, str) and expected == artifact_digest(data)


def _identity(ledger: dict, registry: dict) -> tuple[str, str]:
    return ledger_digest(ledger), registry_digest(registry)


def validate_source_access(data: dict, registry: dict) -> list[str]:
    errors = []
    if data.get("version") != 1 or not isinstance(data.get("checked_at"), str):
        errors.append("source_access has an invalid envelope")
    ids = {s["id"] for s in registry.get("sources", [])}
    if data.get("registry_sha256") != registry.get("registry_sha256") or data.get("registry_sha256") != registry_digest(registry):
        errors.append("source_access registry_sha256 mismatch")
    sources = data.get("sources")
    if not isinstance(sources, dict) or set(sources) != ids:
        errors.append("source_access source IDs do not match registry")
    allowed = {"ok", "restricted", "dead", "rate_limited", "transient_error", "http_error", "network_error"}
    if isinstance(sources, dict):
        for sid, item in sources.items():
            if (not isinstance(item, dict) or item.get("status") not in allowed
                    or not isinstance(item.get("checked_at"), str)
                    or not isinstance(item.get("method"), str)):
                errors.append(f"source_access invalid status for {sid}")
    if not verify_artifact(data):
        errors.append("source_access artifact_sha256 mismatch or missing")
    return errors


def validate_coverage(data: dict, ledger: dict, registry: dict) -> list[str]:
    errors = []
    claims_sha, registry_sha = _identity(ledger, registry)
    if data.get("claims_sha256") != claims_sha:
        errors.append("coverage claims_sha256 mismatch")
    if data.get("registry_sha256") != registry_sha:
        errors.append("coverage registry_sha256 mismatch")
    if data.get("claims_checked") != len(ledger.get("claims", [])):
        errors.append("coverage claims_checked mismatch")
    if data.get("status") not in {"pass", "coverage_gap"}:
        errors.append("coverage invalid status")
    gaps = data.get("gaps")
    if not isinstance(data.get("generated_at"), str):
        errors.append("coverage generated_at is missing")
    if not isinstance(gaps, list):
        errors.append("coverage gaps must be a list")
    elif (data.get("status") == "pass") != (len(gaps) == 0):
        errors.append("coverage status does not match gaps")
    if not verify_artifact(data):
        errors.append("coverage artifact_sha256 mismatch or missing")
    return errors


def validate_fact_check(data: dict, ledger: dict, registry: dict, report_sha256: str | None = None) -> list[str]:
    errors = []
    claims_sha, registry_sha = _identity(ledger, registry)
    if data.get("claims_sha256") != claims_sha:
        errors.append("fact-check claims_sha256 mismatch")
    if data.get("registry_sha256") != registry_sha:
        errors.append("fact-check registry_sha256 mismatch")
    if report_sha256 is not None and data.get("report_sha256") != report_sha256:
        errors.append("fact-check report_sha256 mismatch")
    details = data.get("verdicts_detail")
    claim_ids = {c.get("id") for c in ledger.get("claims", [])}
    if not isinstance(details, dict) or not set(details).issubset(claim_ids):
        errors.append("fact-check verdict IDs do not match ledger")
    if data.get("verdicts") != (len(details) if isinstance(details, dict) else -1):
        errors.append("fact-check verdict count mismatch")
    if isinstance(details, dict):
        counts = {name: sum(item.get("verdict") == name for item in details.values() if isinstance(item, dict))
                  for name in ("supported", "refuted", "not_found")}
        for name, count in counts.items():
            if data.get(name) != count:
                errors.append(f"fact-check {name} count mismatch")
        if data.get("total_claims_with_evidence") != len(details):
            errors.append("fact-check total claim count mismatch")
        if data.get("missing_verdicts") != [] or data.get("problems") != []:
            errors.append("fact-check contains missing verdicts or problems")
    if not verify_artifact(data):
        errors.append("fact-check artifact_sha256 mismatch or missing")
    return errors


def validate_escalations(data: dict, ledger: dict, registry: dict, fact_check: dict | None = None) -> list[str]:
    errors = []
    claims_sha, registry_sha = _identity(ledger, registry)
    if data.get("claims_sha256") != claims_sha:
        errors.append("escalations claims_sha256 mismatch")
    if data.get("registry_sha256") != registry_sha:
        errors.append("escalations registry_sha256 mismatch")
    if fact_check is not None and data.get("fact_check_sha256") != artifact_digest(fact_check):
        errors.append("escalations fact_check_sha256 mismatch")
    rows = data.get("escalations")
    ids = {c.get("id") for c in ledger.get("claims", [])}
    if not isinstance(rows, list):
        errors.append("escalations must be a list")
    elif len({r.get("claim_id") for r in rows if isinstance(r, dict)}) != len(rows):
        errors.append("escalations contain duplicate claim IDs")
    elif any(not isinstance(r, dict) or r.get("claim_id") not in ids for r in rows):
        errors.append("escalations contain unknown claim IDs")
    if data.get("status") not in {"clean", "review_recommended", "needs_review"}:
        errors.append("escalations invalid status")
    elif isinstance(rows, list):
        if data.get("status") == "clean" and rows:
            errors.append("clean escalations artifact contains escalations")
        if data.get("status") == "needs_review" and not rows:
            errors.append("needs_review escalations artifact is empty")
    if not verify_artifact(data):
        errors.append("escalations artifact_sha256 mismatch or missing")
    return errors
