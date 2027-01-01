#!/usr/bin/env python3
"""Validate structured reconnaissance findings and render a short Markdown brief."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

try:
    from io_utils import normalize_url
except ModuleNotFoundError:  # package import in tests
    from scripts.io_utils import normalize_url

ALLOWED_PLATFORMS = {"web", "reddit", "x", "github", "hacker_news"}
REQUIRED_ROOT_FIELDS = {"question", "summary", "generated_at", "signals", "known", "unknown"}
REQUIRED_SIGNAL_FIELDS = {"platform", "title", "url", "text", "signal_type", "confidence"}
LACK_OF_DATA = "[LACK_OF_DATA]"


class BriefValidationError(ValueError):
    """Raised when input does not satisfy the deterministic brief schema."""


def _required_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BriefValidationError(f"{field} must be a non-empty string")
    return value.strip()


def _validate_url(value: object, field: str) -> str:
    url = _required_string(value, field)
    parts = urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"} or not parts.netloc:
        raise BriefValidationError(f"{field} must be an absolute http(s) URL")
    return normalize_url(url)


def validate_brief(data: object) -> dict:
    if not isinstance(data, dict):
        raise BriefValidationError("input must be a JSON object")
    missing = sorted(REQUIRED_ROOT_FIELDS - set(data))
    if missing:
        raise BriefValidationError("missing required fields: " + ", ".join(missing))

    question = _required_string(data["question"], "question")
    summary = _required_string(data["summary"], "summary")
    generated_at = _required_string(data["generated_at"], "generated_at")
    signals = data["signals"]
    if not isinstance(signals, list):
        raise BriefValidationError("signals must be a list")
    known = data["known"]
    unknown = data["unknown"]
    for field, values in (("known", known), ("unknown", unknown)):
        if not isinstance(values, list) or not all(isinstance(item, str) and item.strip() for item in values):
            raise BriefValidationError(f"{field} must be a list of non-empty strings")

    clean_signals: list[dict] = []
    seen_urls: set[str] = set()
    for index, signal in enumerate(signals, 1):
        if not isinstance(signal, dict):
            raise BriefValidationError(f"signals[{index}] must be an object")
        missing_signal = sorted(REQUIRED_SIGNAL_FIELDS - set(signal))
        if missing_signal:
            raise BriefValidationError(f"signals[{index}] missing fields: {', '.join(missing_signal)}")
        platform = _required_string(signal["platform"], f"signals[{index}].platform")
        if platform not in ALLOWED_PLATFORMS:
            raise BriefValidationError(
                f"signals[{index}].platform must be one of {', '.join(sorted(ALLOWED_PLATFORMS))}"
            )
        url = _validate_url(signal["url"], f"signals[{index}].url")
        if url in seen_urls:
            raise BriefValidationError(f"duplicate source URL in signals[{index}]: {url}")
        seen_urls.add(url)
        title = _required_string(signal["title"], f"signals[{index}].title")
        text = _required_string(signal["text"], f"signals[{index}].text")
        signal_type = _required_string(signal["signal_type"], f"signals[{index}].signal_type")
        confidence = signal["confidence"]
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise BriefValidationError(f"signals[{index}].confidence must be a number from 0 to 1")
        has_marker = LACK_OF_DATA in text
        if has_marker != (signal_type == "lack_of_data"):
            raise BriefValidationError(
                f"signals[{index}] may use {LACK_OF_DATA} only with signal_type=lack_of_data"
            )
        clean_signals.append({
            "platform": platform,
            "title": title,
            "url": url,
            "text": text,
            "signal_type": signal_type,
            "confidence": float(confidence),
        })

    return {
        "question": question,
        "summary": summary,
        "generated_at": generated_at,
        "signals": clean_signals,
        "known": [item.strip() for item in known],
        "unknown": [item.strip() for item in unknown],
    }


def _frontmatter_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def render_brief(data: dict) -> str:
    brief = validate_brief(data)
    signals = brief["signals"]
    lines = [
        "---",
        "status: brief_ready",
        f"question: {_frontmatter_string(brief['question'])}",
        f"generated_at: {_frontmatter_string(brief['generated_at'])}",
        f"signal_count: {len(signals)}",
        "---",
        "",
        "# Research Brief",
        "",
        "## Summary",
        brief["summary"],
        "",
        "## Signals",
    ]
    if signals:
        for signal in signals:
            lines.extend([
                f"- [{signal['title']}]({signal['url']}) — {signal['platform']} · confidence {signal['confidence']:.2f}",
                f"  {signal['text']}",
            ])
    else:
        lines.append("- No signals were collected.")
    lines.extend(["", "## What we know"])
    lines.extend(f"- {item}" for item in brief["known"])
    if not brief["known"]:
        lines.append("- No confirmed points were supplied.")
    lines.extend(["", "## What we do not know"])
    lines.extend(f"- {item}" for item in brief["unknown"])
    if not brief["unknown"]:
        lines.append("- No open questions were supplied.")
    lines.extend([
        "",
        "## Limits and next step",
        "This is a fast reconnaissance brief. It is not a full Deep Research report and should not be treated as validated evidence.",
        f"For a deeper, current investigation, continue with `hdr research {json.dumps(brief['question'], ensure_ascii=False)}`.",
        "",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="structured findings JSON")
    parser.add_argument("--output", type=Path, help="write Markdown here instead of stdout")
    args = parser.parse_args(argv)
    try:
        data = json.loads(args.input.read_text(encoding="utf-8"))
        output = render_brief(data)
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
