#!/usr/bin/env python3
"""Run the smallest useful public demonstration of the HDR evidence contract."""
from __future__ import annotations

from benchmark_smoke import run_smoke


def main(argv: list[str] | None = None) -> int:
    del argv
    result = run_smoke()
    print("Hybrid Deep Research — offline evidence demo")
    print("No model, search backend, API key, or network access is required.")
    print()
    for item in result["scenarios"]:
        mark = "PASS" if item["passed"] else "FAIL"
        print(
            f"[{mark}] {item['name']}: {item['observed_status']}"
            f" (expected {item['expected_status']})"
        )
    print()
    print("Result:", "PASS — integrity gates are working" if result["passed"] else "FAIL")
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
