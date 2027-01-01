#!/usr/bin/env python3
"""Prepare judge tasks or collect supplied verdicts. Never invokes a model.

For finalization, pass --report and --registry to BOTH commands. Without
--report the legacy workflow produces diagnostics only. See README.md.
Exit codes: 0 success, 1 incomplete/negative assessment, 2 invalid inputs.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from claim_ledger import load_ledger
from evidence_integrity import Snapshot, frozen_inputs, read_object, stamp_artifact
from io_utils import atomic_write_json, digest_object, strict_json_loads, utc_now
from report_model import parse_frontmatter, scan_narrative_blocks, split_sources
from source_registry import load_registry

SUPPORTED = "supported"
REFUTED = "refuted"
NOT_FOUND = "not_found"
VERDICTS = {SUPPORTED, REFUTED, NOT_FOUND}
NUMBER = re.compile(r"\d{4}-\d{2}-\d{2}|[+-]?\d+(?:[.,]\d+)*%?")

JUDGE_PROMPT = """You are a fact-check judge. Decide whether the cited source actually supports the claim.

CLAIM: {claim}

Read the listed evidence_sources. Identify the source you actually used.

RULES:
- supported: the page content directly states or clearly implies the claim
- refuted: the page content states something that contradicts the claim
- not_found: the page exists but does not address the claim (or is a search page, login wall, or unrelated content)
- A generic page about the topic is NOT enough: the claim must be findable in THIS source.
- If you could not read the page (blocked, timeout, paywall), answer not_found with rationale "unable to read source".

NUMERIC CHECK (verbatim, strict):
The claim may contain numbers (prices, dates, percentages, statistics, versions). The
source MUST carry THE SAME number for the claim to be `supported`. A page that talks
about the topic but gives a different figure, or no figure at all, is NOT `supported`
for that claim — it is `not_found` (if no number) or `refuted` (if a different number).
List every number you found in the source next to the number claimed.

Verdict MUST be exactly one of: supported | refuted | not_found
Answer field `numeric_check` with: {{"match": "match|mismatch|none", "claimed": ["numbers in the claim"], "found": ["numbers actually present in the source"]}}
"""


def load_claims(claims_path: Path) -> list[dict]:
    """Legacy standalone mode accepts a JSON array, wrapper, or native JSONL."""
    text = Path(claims_path).read_text(encoding="utf-8")
    if text.lstrip().startswith("["):
        return strict_json_loads(text)
    if text.lstrip().startswith("{"):
        try:
            item = strict_json_loads(text)
        except ValueError:
            pass  # Multiple JSONL records are parsed strictly below.
        else:
            if "claims" in item:
                return item["claims"]
    return load_ledger(claims_path)["claims"]


def _evidence_source_ids(claim: dict) -> list[str]:
    return [e["source_id"] for e in claim.get("evidence", [])
            if isinstance(e, dict) and isinstance(e.get("source_id"), str)]


def _claimed_numbers(claim: dict) -> list[str]:
    return NUMBER.findall(claim.get("claim", ""))


def _tasks(claims: list[dict], registry: dict | None, snapshot: Snapshot | None) -> dict:
    """Rebuild the same tasks at prepare, collect and finalize, without timestamps."""
    sources = {s["id"]: s for s in registry["sources"]} if registry else {}
    excerpts = {}
    if snapshot:
        _, body = parse_frontmatter(snapshot.report)
        narrative, _ = split_sources(body)
        for block in scan_narrative_blocks(narrative):
            for cid in block.claim_ids:
                excerpts.setdefault(cid, []).append(block.text)

    tasks = {}
    for claim in claims:
        cid = claim.get("id")
        if not isinstance(cid, str) or not re.fullmatch(r"C\d+", cid) or cid in tasks:
            raise ValueError(f"invalid or duplicate claim_id: {cid!r}")
        if snapshot and cid not in excerpts:
            continue
        ids = _evidence_source_ids(claim)
        if not ids and not snapshot:
            continue
        evidence = []
        for sid in ids:
            if registry is not None and sid not in sources:
                raise ValueError(f"{cid}: unknown evidence source {sid}")
            src = sources.get(sid, {})
            evidence.append({"source_id": sid, "url": src.get("canonical_url") or src.get("url", ""),
                             "title": src.get("title", "")})
        task = {
            "claim_id": cid,
            "claim": claim["claim"],
            "confidence": claim.get("confidence", "unknown"),
            "importance": claim.get("importance", "unknown"),
            "claimed_numbers": _claimed_numbers(claim),
            "evidence_sources": evidence,
            "judge_prompt": JUDGE_PROMPT.format(claim=claim["claim"]).strip(),
        }
        if snapshot:
            task.update(snapshot.digests)
            task["report_excerpts"] = excerpts[cid]
            task["judge_prompt"] += (
                "\nSeparately check every report_excerpt against this claim. Mark report_alignment "
                "consistent only if every use preserves its meaning and numbers. Copy task_sha256."
            )
            task["task_sha256"] = digest_object(task)
        tasks[cid] = task
    return tasks


def report_tasks(snapshot: Snapshot) -> dict:
    return _tasks(snapshot.claims, snapshot.registry, snapshot)


def prepare(claims_path: Path, registry_path: Path, out: Path, report_path: Path | None = None) -> int:
    snapshot = frozen_inputs(claims_path, registry_path, report_path) if report_path else None
    tasks = report_tasks(snapshot) if snapshot else _tasks(load_claims(claims_path), load_registry(registry_path), None)
    for cid, task in tasks.items():
        atomic_write_json(out / "tasks" / f"{cid}.json", {**task, "generated_at": utc_now()})
    schema = {
        "claim_id": "copy from task",
        "verdict": "supported | refuted | not_found",
        "rationale": "explain the source evidence and the report wording",
        "evidence_source_id": "one source_id from this task's evidence_sources",
        "numeric_check": "match: match|mismatch|none, claimed: copy claimed_numbers, found: verbatim strings",
        "checked_at": "ISO-8601",
    }
    if snapshot:
        schema.update(task_sha256="copy from task", report_alignment="consistent | inconsistent")
    manifest = {
        **(snapshot.digests if snapshot else {}),
        "generated_at": utc_now(),
        "task_count": len(tasks),
        "urls": sorted({e["url"] for t in tasks.values() for e in t["evidence_sources"]}),
        "output_dir": str(out),
        "verdict_schema": schema,
    }
    atomic_write_json(out / "manifest.json", manifest)
    print(f"Fact-check tasks: {len(tasks)} claims → {out / 'tasks'}")
    return 0


def validate_verdict(task: dict, verdict: dict) -> None:
    """Check the judge's evidence references and internal consistency, not truth."""
    if not isinstance(verdict, dict) or verdict.get("claim_id") != task["claim_id"]:
        raise ValueError("incorrect claim_id")
    if verdict.get("verdict") not in tuple(VERDICTS):
        raise ValueError("invalid verdict")
    if verdict.get("evidence_source_id") not in [e["source_id"] for e in task["evidence_sources"]]:
        raise ValueError("evidence_source_id absent from claim evidence")
    if "task_sha256" in task:
        if verdict.get("task_sha256") != task["task_sha256"]:
            raise ValueError("missing or stale task_sha256")
        if verdict.get("report_alignment") not in ("consistent", "inconsistent"):
            raise ValueError("invalid report_alignment")
        for field in ("rationale", "checked_at"):
            if not isinstance(verdict.get(field), str) or not verdict[field].strip():
                raise ValueError(f"missing {field}")

    nc = verdict.get("numeric_check")
    numbers = task["claimed_numbers"]
    if not isinstance(nc, dict) or nc.get("claimed") != numbers:
        raise ValueError("numeric_check.claimed must reproduce claimed_numbers")
    found = nc.get("found")
    if not isinstance(found, list) or not all(isinstance(n, str) and NUMBER.fullmatch(n) for n in found):
        raise ValueError("invalid numeric_check.found")
    expected = "none" if not numbers else ("match" if set(numbers) <= set(found) else "mismatch")
    if nc.get("match") != expected or (not numbers and found):
        raise ValueError("numeric_check contradicts claimed/found numbers")
    if expected == "mismatch" and verdict["verdict"] == SUPPORTED:
        raise ValueError("numeric_check mismatch cannot support a claim")


def _numeric_precision(results: dict, tasks: dict) -> dict:
    numeric = [cid for cid, task in tasks.items() if task["claimed_numbers"]]
    exact = sum(results.get(cid, {}).get("numeric_check", {}).get("match") == "match" for cid in numeric)
    return {"claims_with_numbers": len(numeric), "exact": exact,
            "rate": round(exact / len(numeric), 3) if numeric else None}


def summarize(tasks: dict, results: dict) -> dict:
    return {
        "total_claims_with_evidence": len(tasks),
        "verdicts": len(results),
        "supported": sum(v["verdict"] == SUPPORTED for v in results.values()),
        "refuted": sum(v["verdict"] == REFUTED for v in results.values()),
        "not_found": sum(v["verdict"] == NOT_FOUND for v in results.values()),
        "numeric_precision": _numeric_precision(results, tasks),
        "missing_verdicts": [cid for cid in tasks if cid not in results],
        "verdicts_detail": results,
    }


def collect(claims_path: Path, verdicts_dir: Path, out: Path,
            registry_path: Path | None = None, report_path: Path | None = None) -> int:
    if report_path and not registry_path:
        raise ValueError("--report requires --registry")
    snapshot = frozen_inputs(claims_path, registry_path, report_path) if report_path else None
    if snapshot:
        tasks = report_tasks(snapshot)
    else:
        registry = load_registry(registry_path) if registry_path else None
        tasks = _tasks(load_claims(claims_path), registry, None)
    if not verdicts_dir.is_dir():
        print(f"ERROR: verdicts dir not found: {verdicts_dir}", file=sys.stderr)
        return 2

    results = {}
    problems = []
    for path in sorted(verdicts_dir.glob("*.json")):
        try:
            verdict = read_object(path)
            cid = verdict.get("claim_id")
            if not isinstance(cid, str) or cid not in tasks:
                raise ValueError(f"unknown claim_id {cid}")
            if cid in results or path.stem != cid:
                raise ValueError(f"duplicate or misnamed verdict for {cid}")
            validate_verdict(tasks[cid], verdict)
            results[cid] = verdict
        except (OSError, ValueError) as exc:
            problems.append(f"{path.name}: {exc}")

    summary = stamp_artifact({**(snapshot.digests if snapshot else {}), **summarize(tasks, results),
               "problems": problems, "generated_at": utc_now()})
    atomic_write_json(out, summary)
    print(f"Fact-check: {summary['supported']}/{len(tasks)} supported, "
          f"{summary['refuted']} refuted, {summary['not_found']} not_found")
    precision = summary["numeric_precision"]
    print(f"numeric_precision: {precision['exact']}/{precision['claims_with_numbers']}")
    for problem in problems:
        print(problem, file=sys.stderr)
    if summary["missing_verdicts"]:
        print(f"MISSING verdicts: {summary['missing_verdicts']}", file=sys.stderr)
    aligned = all(v.get("report_alignment", "consistent") == "consistent" for v in results.values())
    return 0 if tasks and summary["supported"] == len(tasks) and aligned and not problems else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for command in ("prepare", "collect"):
        cmd = sub.add_parser(command)
        cmd.add_argument("--claims", type=Path, required=True)
        cmd.add_argument("--registry", type=Path, required=command == "prepare")
        cmd.add_argument("--report", type=Path, help="Bind judge tasks to this report and frozen inputs")
        cmd.add_argument("--out", type=Path, required=True)
        if command == "collect":
            cmd.add_argument("--verdicts", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "prepare":
            return prepare(args.claims, args.registry, args.out, args.report)
        return collect(args.claims, args.verdicts, args.out, args.registry, args.report)
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
