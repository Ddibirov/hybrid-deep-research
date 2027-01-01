#!/usr/bin/env python3
"""Compare two paired sets of saved research runs without inventing a verdict.

Each side may be one run directory or a directory containing run directories.
Every run must have ``brief.json`` with a ``question_id``. The comparator refuses
unpaired question IDs and reports metric deltas only; it does not call a model
or declare that one system is better.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from statistics import fmean

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import benchmark


def _run_dirs(root: Path) -> list[Path]:
    root = Path(root)
    if (root / "brief.json").is_file():
        return [root]
    return sorted(path for path in root.iterdir() if path.is_dir() and (path / "brief.json").is_file())


def _question_id(run: Path) -> str:
    data = json.loads((run / "brief.json").read_text(encoding="utf-8"))
    question_id = data.get("question_id")
    if not isinstance(question_id, str) or not question_id:
        raise ValueError(f"{run}: brief.json has no question_id")
    return question_id


def collect_scores(root: Path) -> dict[str, dict]:
    scores = {}
    for run in _run_dirs(root):
        question_id = _question_id(run)
        if question_id in scores:
            raise ValueError(f"duplicate question_id {question_id!r} under {root}")
        scores[question_id] = benchmark.score_run(run)
    if not scores:
        raise ValueError(f"no run directories with brief.json under {root}")
    return scores


def compare_score_maps(baseline: dict[str, dict], candidate: dict[str, dict]) -> dict:
    baseline_ids = set(baseline)
    candidate_ids = set(candidate)
    if baseline_ids != candidate_ids:
        missing_from_candidate = sorted(baseline_ids - candidate_ids)
        missing_from_baseline = sorted(candidate_ids - baseline_ids)
        raise ValueError(
            "question IDs do not match: "
            f"missing_from_candidate={missing_from_candidate}, "
            f"missing_from_baseline={missing_from_baseline}"
        )

    metric_names = sorted({
        key
        for question_id in baseline_ids
        for key, value in baseline[question_id].items()
        if isinstance(value, (int, float)) and isinstance(candidate[question_id].get(key), (int, float))
    })
    metrics = {}
    for name in metric_names:
        baseline_values = [float(baseline[q][name]) for q in sorted(baseline_ids)]
        candidate_values = [float(candidate[q][name]) for q in sorted(candidate_ids)]
        baseline_mean = fmean(baseline_values)
        candidate_mean = fmean(candidate_values)
        metrics[name] = {
            "baseline_mean": round(baseline_mean, 6),
            "candidate_mean": round(candidate_mean, 6),
            "delta_candidate_minus_baseline": round(candidate_mean - baseline_mean, 6),
        }

    per_question = {}
    for question_id in sorted(baseline_ids):
        per_question[question_id] = {
            name: {
                "baseline": baseline[question_id][name],
                "candidate": candidate[question_id][name],
                "delta_candidate_minus_baseline": round(
                    float(candidate[question_id][name]) - float(baseline[question_id][name]), 6
                ),
            }
            for name in metric_names
        }
    return {
        "comparison": "paired-research-runs",
        "question_ids": sorted(baseline_ids),
        "paired_questions": len(baseline_ids),
        "metrics": metrics,
        "per_question": per_question,
        "interpretation": "Deltas are descriptive. They are not a causal or statistical improvement claim.",
    }


def compare(baseline_root: Path, candidate_root: Path) -> dict:
    return compare_score_maps(collect_scores(baseline_root), collect_scores(candidate_root))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = compare(args.baseline, args.candidate)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.json or args.out:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    else:
        print(f"Paired questions: {result['paired_questions']}")
        for name, values in result["metrics"].items():
            print(f"  {name}: Δ {values['delta_candidate_minus_baseline']:+.6f}")
        print(result["interpretation"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
