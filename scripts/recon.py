#!/usr/bin/env python3
"""Normalize provider envelopes into the deterministic ``hdr brief`` contract."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

try:
    from scripts.brief import ALLOWED_PLATFORMS, BriefValidationError, render_brief, validate_brief
except ModuleNotFoundError:  # flat import when dispatched as a script
    from brief import ALLOWED_PLATFORMS, BriefValidationError, render_brief, validate_brief

PROVIDER_STATUSES = {"ok", "unavailable"}


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BriefValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _unavailable_signal(provider: str, reason: str) -> dict:
    return {
        "platform": provider,
        "title": f"{provider} unavailable",
        "url": f"https://example.invalid/hdr/{provider}",
        "text": f"[LACK_OF_DATA] {_text(reason, f'providers.{provider}.reason')}",
        "signal_type": "lack_of_data",
        "confidence": 0.0,
    }


def normalize_recon(data: object) -> dict:
    if not isinstance(data, dict):
        raise BriefValidationError("recon input must be a JSON object")
    for field in ("question", "generated_at", "providers"):
        if field not in data:
            raise BriefValidationError(f"missing required fields: {field}")
    question = _text(data["question"], "question")
    generated_at = _text(data["generated_at"], "generated_at")
    providers = data["providers"]
    if not isinstance(providers, dict):
        raise BriefValidationError("providers must be an object")
    unknown = sorted(set(providers) - ALLOWED_PLATFORMS)
    if unknown:
        raise BriefValidationError("unknown providers: " + ", ".join(unknown))

    signals: list[dict] = []
    available: list[str] = []
    unavailable: list[str] = []
    finding_count = 0
    for provider in sorted(ALLOWED_PLATFORMS):
        payload = providers.get(provider)
        if payload is None:
            unavailable.append(provider)
            signals.append(_unavailable_signal(provider, "provider was not configured"))
            continue
        if not isinstance(payload, dict):
            raise BriefValidationError(f"providers.{provider} must be an object")
        status = payload.get("status", "unavailable")
        if status not in PROVIDER_STATUSES:
            raise BriefValidationError(f"providers.{provider}.status must be ok or unavailable")
        if status == "unavailable":
            unavailable.append(provider)
            signals.append(_unavailable_signal(provider, payload.get("reason", "provider unavailable")))
            continue
        findings = payload.get("findings", [])
        if not isinstance(findings, list):
            raise BriefValidationError(f"providers.{provider}.findings must be a list")
        if not findings:
            unavailable.append(provider)
            signals.append(_unavailable_signal(provider, "provider returned no findings"))
            continue
        available.append(provider)
        finding_count += len(findings)
        for index, finding in enumerate(findings, 1):
            if not isinstance(finding, dict):
                raise BriefValidationError(f"providers.{provider}.findings[{index}] must be an object")
            signal = dict(finding)
            signal["platform"] = provider
            for field in ("title", "url", "text", "signal_type", "confidence"):
                if field not in signal:
                    raise BriefValidationError(f"providers.{provider}.findings[{index}] missing field: {field}")
            signals.append(signal)

    summary = data.get("summary")
    if summary is None:
        summary = f"Fast reconnaissance normalized {finding_count} provider findings."
    known = data.get("known", [])
    unknown_questions = data.get("unknown", [])
    if not isinstance(known, list) or not isinstance(unknown_questions, list):
        raise BriefValidationError("known and unknown must be lists when supplied")
    if unavailable:
        unknown_questions = list(unknown_questions) + [f"No data was available from {provider}." for provider in unavailable]
    result = {
        "question": question,
        "summary": _text(summary, "summary"),
        "generated_at": generated_at,
        "signals": signals,
        "known": known,
        "unknown": unknown_questions,
    }
    return validate_brief(result)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="provider envelope JSON")
    parser.add_argument("--output", type=Path, help="write brief Markdown here instead of stdout")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        output = render_brief(normalize_recon(data))
    except (OSError, json.JSONDecodeError, BriefValidationError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    else:
        print(output, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
