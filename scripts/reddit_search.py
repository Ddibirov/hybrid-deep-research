#!/usr/bin/env python3
"""Normalize an optional public Reddit search provider into the recon contract.

The adapter deliberately delegates collection to the locally installed
``rdt-cli`` command.  It never invents post content and returns an explicit
``unavailable`` provider envelope when rdt is absent, fails, or returns no
usable posts.  ``--fixture`` makes the same CLI path deterministic for tests
and offline demonstrations.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit


DEFAULT_LIMIT = 10
MAX_LIMIT = 100
RDT_TIMEOUT_SECONDS = 60
LACK_OF_DATA = "[LACK_OF_DATA]"
REDDIT_ORIGIN = "https://www.reddit.com"


class RedditSearchError(ValueError):
    """Raised when an rdt payload cannot be normalized safely."""


def _clean_text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _error_message(payload: object) -> str:
    if not isinstance(payload, dict):
        return "provider returned an error"
    error = payload.get("error")
    if isinstance(error, dict):
        code = _clean_text(error.get("code"))
        message = _clean_text(error.get("message"))
        if code and message:
            return f"{code}: {message}"
        if message:
            return message
        if code:
            return code
    if isinstance(error, str) and error.strip():
        return error.strip()
    return "provider returned an error"


def _unwrap_rows(rows: list[object]) -> list[dict[str, Any]]:
    posts: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        item = row.get("data") if isinstance(row.get("data"), dict) else row
        if isinstance(item, dict):
            posts.append(item)
    return posts


def _extract_rows(payload: object) -> list[dict[str, Any]]:
    """Extract post dictionaries from rdt's stable envelope or Reddit listing."""
    if isinstance(payload, list):
        return _unwrap_rows(payload)
    if not isinstance(payload, dict):
        raise RedditSearchError("provider output must be a JSON object or array")
    if payload.get("ok") is False:
        raise RedditSearchError(_error_message(payload))

    root: object = payload.get("data", payload)
    if isinstance(root, list):
        return _unwrap_rows(root)
    if not isinstance(root, dict):
        raise RedditSearchError("provider data must be an object or array")

    # rdt --json returns {ok, schema_version, data: {kind, data: {children}}}.
    nested = root.get("data")
    if isinstance(nested, dict) and isinstance(nested.get("children"), list):
        return _unwrap_rows(nested["children"])
    if isinstance(root.get("children"), list):
        return _unwrap_rows(root["children"])
    # Compact or exported fixtures can contain a direct items list.
    if isinstance(root.get("items"), list):
        return _unwrap_rows(root["items"])
    raise RedditSearchError("provider payload has no Reddit listing items")


def _post_url(post: dict[str, Any]) -> str | None:
    permalink = _clean_text(post.get("permalink"))
    if permalink.startswith("/"):
        return f"{REDDIT_ORIGIN}{permalink}"
    if permalink.startswith(("http://", "https://")):
        return permalink
    url = _clean_text(post.get("url"))
    if url.startswith(("http://", "https://")):
        return url
    return None


def _canonical_url(url: str) -> str:
    parts = urlsplit(url)
    path = parts.path.rstrip("/") or "/"
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}{path}"


def _safe_signal_text(title: str, selftext: str) -> str:
    # The brief schema reserves this exact marker for unavailable providers.
    # Preserve the source wording while making a literal occurrence explicit.
    parts = [title]
    if selftext and selftext != title:
        parts.append(selftext)
    text = "\n\n".join(parts)
    return text.replace(LACK_OF_DATA, "[LACK_OF_DATA literal]")


def normalize_results(payload: object, *, query: str = "", limit: int = DEFAULT_LIMIT) -> list[dict]:
    """Convert rdt/Reddit posts to findings accepted by ``hdr recon``.

    Rows without a title or an absolute URL are ignored.  Duplicate source
    URLs are removed in first-seen order so one provider cannot make a recon
    envelope fail the brief's source-uniqueness check.
    """
    if limit < 1:
        raise RedditSearchError("limit must be at least 1")
    rows = _extract_rows(payload)
    findings: list[dict] = []
    seen_urls: set[str] = set()
    for post in rows:
        title = _clean_text(post.get("title"))
        url = _post_url(post)
        if not title or not url:
            continue
        canonical = _canonical_url(url)
        if canonical in seen_urls:
            continue
        seen_urls.add(canonical)
        selftext = _clean_text(post.get("selftext"))
        finding = {
            "platform": "reddit",
            "title": title,
            "url": url,
            "text": _safe_signal_text(title, selftext),
            "signal_type": "social_post",
            # This is a deterministic source-type prior, not a semantic claim.
            "confidence": 0.3,
        }
        post_id = _clean_text(post.get("name")) or _clean_text(post.get("id"))
        if post_id:
            finding["source_id"] = post_id
        subreddit = _clean_text(post.get("subreddit"))
        if subreddit:
            finding["subreddit"] = subreddit
        findings.append(finding)
        if len(findings) >= limit:
            break
    return findings


def unavailable(query: str, reason: str) -> dict:
    return {
        "platform": "reddit",
        "query": query,
        "status": "unavailable",
        "reason": reason,
        "findings": [],
    }


def _bounded_limit(limit: int) -> int:
    if limit < 1:
        raise RedditSearchError("limit must be at least 1")
    return min(limit, MAX_LIMIT)


def search(
    query: str,
    *,
    limit: int = DEFAULT_LIMIT,
    executable: str = "rdt",
    runner: Callable[..., Any] | None = None,
) -> dict:
    """Run ``rdt search`` and return a provider envelope for ``hdr recon``."""
    query = _clean_text(query)
    if not query:
        raise RedditSearchError("query must be a non-empty string")
    limit = _bounded_limit(limit)
    if runner is None:
        runner = subprocess.run
        resolved = shutil.which(executable) or (executable if Path(executable).is_file() else None)
        if not resolved:
            return unavailable(query, f"rdt executable not found: {executable}")
    else:
        # An injected runner is the transport boundary used by tests and
        # offline orchestrators. It may emulate an executable absent locally.
        resolved = shutil.which(executable) or executable
    command = [resolved, "search", query, "--limit", str(limit), "--json", "--full-text"]
    try:
        completed = runner(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=RDT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return unavailable(query, f"rdt provider unavailable: {exc}")

    stdout = getattr(completed, "stdout", "") or ""
    stderr = _clean_text(getattr(completed, "stderr", ""))
    try:
        payload = json.loads(stdout)
    except (TypeError, json.JSONDecodeError):
        detail = stderr or "stdout was not valid JSON"
        return unavailable(query, f"invalid rdt output: {detail}")

    if getattr(completed, "returncode", 0) != 0:
        reason = _error_message(payload)
        if reason == "provider returned an error":
            reason = stderr or f"exit code {completed.returncode}"
        return unavailable(query, f"rdt search failed: {reason}")

    try:
        findings = normalize_results(payload, query=query, limit=limit)
    except RedditSearchError as exc:
        return unavailable(query, f"invalid rdt output: {exc}")
    if not findings:
        return unavailable(query, "rdt returned no usable Reddit posts")
    return {
        "platform": "reddit",
        "query": query,
        "status": "ok",
        "findings": findings,
    }


def _load_fixture(path: Path, query: str, limit: int) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    try:
        findings = normalize_results(payload, query=query, limit=limit)
    except RedditSearchError as exc:
        return unavailable(query, f"invalid rdt fixture: {exc}")
    if not findings:
        return unavailable(query, "rdt fixture contains no usable Reddit posts")
    return {"platform": "reddit", "query": query, "status": "ok", "findings": findings}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="Reddit search query")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    parser.add_argument("--rdt", default="rdt", help="rdt executable or path")
    parser.add_argument("--fixture", type=Path, help="saved rdt JSON response, without network access")
    parser.add_argument("--output", "--out", dest="output", type=Path)
    parser.add_argument("--json", action="store_true", help="emit the provider envelope as JSON")
    args = parser.parse_args(argv)
    try:
        limit = _bounded_limit(args.limit)
        if args.fixture:
            result = _load_fixture(args.fixture, args.query, limit)
        else:
            result = search(args.query, limit=limit, executable=args.rdt)
        text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            args.output.write_text(text, encoding="utf-8")
        print(text, end="")
        return 0
    except (OSError, json.JSONDecodeError, RedditSearchError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
