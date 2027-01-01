#!/usr/bin/env python3
"""Optional X/Twitter search adapter with a provider-neutral JSON contract.

The repository does not assume a particular X client, API plan, or cookie
export. Pass an executable that accepts ``--query TEXT --limit N --json`` and
returns X API-like JSON, or omit it to receive a graceful LACK_OF_DATA result.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote


def _users_by_id(payload: dict) -> dict[str, dict]:
    includes = payload.get("includes", {}) if isinstance(payload, dict) else {}
    users = includes.get("users", []) if isinstance(includes, dict) else []
    return {str(item.get("id")): item for item in users if isinstance(item, dict) and item.get("id")}


def normalize_results(payload: object, *, query: str = "") -> list[dict]:
    if isinstance(payload, list):
        rows = payload
        root = {}
    elif isinstance(payload, dict):
        rows = payload.get("data", payload.get("results", []))
        root = payload
    else:
        raise ValueError("provider output must be a JSON object or array")
    if not isinstance(rows, list):
        raise ValueError("provider data/results must be a list")
    users = _users_by_id(root)
    normalized = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        tweet_id = str(row["id"])
        author_id = str(row.get("author_id", ""))
        user = users.get(author_id, {})
        username = user.get("username") or row.get("username")
        url = row.get("url") or (
            f"https://x.com/{quote(str(username), safe='')}/status/{tweet_id}"
            if username else f"https://x.com/i/web/status/{tweet_id}"
        )
        metrics = row.get("public_metrics") or row.get("metrics") or {}
        if not isinstance(metrics, dict):
            metrics = {}
        normalized.append({
            "platform": "x",
            "id": tweet_id,
            "url": url,
            "text": str(row.get("text", "")),
            "author": {
                "id": author_id or None,
                "username": username,
                "name": user.get("name") or row.get("author_name"),
            },
            "created_at": row.get("created_at"),
            "lang": row.get("lang"),
            "engagement": {
                key: int(metrics[key]) for key in (
                    "like_count", "reply_count", "retweet_count", "quote_count", "bookmark_count"
                ) if isinstance(metrics.get(key), (int, float))
            },
            "source_type": "social_post",
            "credibility": "social_post",
            "query": query,
        })
    return normalized


def lack_of_data(query: str, reason: str) -> dict:
    return {
        "platform": "x",
        "query": query,
        "status": "lack_of_data",
        "marker": "[LACK_OF_DATA: X]",
        "reason": reason,
        "results": [],
    }


def search(query: str, *, provider: str | None, limit: int) -> dict:
    if not provider:
        return lack_of_data(query, "no X provider configured")
    executable = shutil.which(provider) or (provider if Path(provider).is_file() else None)
    if not executable:
        return lack_of_data(query, f"X provider not found: {provider}")
    try:
        completed = subprocess.run(
            [executable, "--query", query, "--limit", str(limit), "--json"],
            check=False, capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return lack_of_data(query, f"X provider unavailable: {exc}")
    if completed.returncode != 0:
        return lack_of_data(query, f"X provider failed with exit code {completed.returncode}")
    try:
        payload = json.loads(completed.stdout)
        results = normalize_results(payload, query=query)
    except (json.JSONDecodeError, ValueError) as exc:
        return lack_of_data(query, f"invalid X provider output: {exc}")
    if not results:
        return lack_of_data(query, "X provider returned no usable posts")
    return {"platform": "x", "query": query, "status": "ok", "results": results[:limit]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p_search = sub.add_parser("search")
    p_search.add_argument("--query", required=True)
    p_search.add_argument("--provider", help="Executable accepting --query, --limit and --json")
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--out", type=Path)
    p_search.add_argument("--json", action="store_true")
    p_norm = sub.add_parser("normalize")
    p_norm.add_argument("--input", type=Path, required=True)
    p_norm.add_argument("--query", default="")
    p_norm.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "normalize":
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            result = {"platform": "x", "query": args.query, "status": "ok", "results": normalize_results(payload, query=args.query)}
        else:
            result = search(args.query, provider=args.provider, limit=max(1, args.limit))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True)
    if getattr(args, "out", None):
        args.out.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
