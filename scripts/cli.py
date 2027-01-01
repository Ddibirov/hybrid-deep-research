"""Provider-neutral command line entry point for the deterministic research core.

The orchestration layer may be Codex, Hermes, or another agent. This CLI only
routes deterministic artifact checks and never invokes a model or network
research by itself.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

COMMANDS = {
    "verify": ("verify_report.py", "Validate report structure and citations."),
    "check-sources": ("check_sources.py", "Classify registered source URLs."),
    "prepare-fact-check": ("fact_check_claims.py", "prepare", "Create bound fact-check tasks."),
    "collect-fact-check": ("fact_check_claims.py", "collect", "Collect bound verdicts."),
    "coverage": ("check_coverage.py", "Check claim/source coverage."),
    "escalations": ("escalations.py", "Build escalation artifact."),
    "finalize": ("finalize_report.py", "Finalize a report when all gates pass."),
    "benchmark-smoke": ("benchmark_smoke.py", "Run the offline evidence-integrity benchmark."),
    "demo": ("demo.py", "Run the one-minute offline evidence demo."),
    "brief": ("brief.py", "Render a deterministic short reconnaissance brief."),
    "recon": ("recon.py", "Normalize provider findings into a short brief."),
    "reddit-search": ("reddit_search.py", "Collect public Reddit findings through rdt-cli."),
    "benchmark-compare": ("compare_benchmarks.py", "Compare paired baseline and candidate runs."),
    "x-search": ("x_search.py", "Search or normalize optional X/Twitter results."),
}


def _help() -> str:
    lines = [
        "usage: hdr <command> [script arguments]",
        "",
        "Deterministic Hybrid Deep Research core; agent orchestration is external.",
        "",
        "commands:",
    ]
    for name, spec in COMMANDS.items():
        description = spec[-1]
        lines.append(f"  {name:<20} {description}")
    lines.extend([
        "",
        "Examples:",
        "  hdr verify report.md --registry source_registry.json --claims claims.jsonl",
        "  hdr finalize report.md --manifest report_manifest.json --registry source_registry.json \\",
        "      --claims claims.jsonl --semantic-verification passed",
    ])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print(_help())
        return 0
    command = args.pop(0)
    spec = COMMANDS.get(command)
    if spec is None:
        print(f"hdr: unknown command: {command}\n\n{_help()}", file=sys.stderr)
        return 2

    scripts_dir = Path(__file__).resolve().parent
    script_name = spec[0]
    script_args = list(spec[1:-1]) + args
    # Existing scripts intentionally use flat imports (e.g. report_model).
    # Put the installed scripts package on sys.path before dispatching them.
    scripts_path = str(scripts_dir)
    if scripts_path not in sys.path:
        sys.path.insert(0, scripts_path)
    sys.argv = [str(scripts_dir / script_name), *script_args]
    runpy.run_path(sys.argv[0], run_name="__main__")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
