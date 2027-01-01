"""Shared input identities for the evidence chain. No semantic judgments here."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from claim_ledger import ledger_digest, load_ledger, verify_ledger_integrity
from io_utils import sha256_text, strict_json_loads
from report_model import parse_frontmatter
from source_registry import load_registry, registry_digest, verify_registry_integrity


def read_object(path: Path) -> dict:
    data = strict_json_loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: expected a JSON object")
    return data


def report_digest(text: str) -> str:
    """Hash the entire UTF-8 body with LF line endings, including trailing spaces."""
    _, body = parse_frontmatter(text.replace("\r\n", "\n").replace("\r", "\n"))
    return sha256_text(body)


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
