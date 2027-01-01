# Benchmarks

Hybrid Deep Research has two deliberately separate benchmark layers.

## 1. Offline evidence-integrity smoke benchmark

This benchmark is deterministic and requires no model, search backend, or network:

```bash
hdr benchmark-smoke --json
```

The machine-readable scenario list is in `benchmarks/scenarios.json`. It runs four scenarios from the English fixture:

- a complete bound run must become `validated`;
- a changed report must become `unverified_gaps`;
- a missing coverage artifact must become `unverified_gaps`;
- a foreign source-access ID must become `unverified_gaps`.

This measures the runtime's safety properties, not the truth of a research answer.

## 2. Answer-quality benchmark

Use `evals/questions.json` for research experiments. It contains 30 answer-independent questions. For a fair comparison, run the same question IDs with:

- a baseline agent without the skill;
- Codex with Hybrid Deep Research;
- optionally another agent adapter.

Store each completed run directory, then score it:

```bash
hdr prepare-fact-check --help  # deterministic subcommand reference
python scripts/run_benchmark.py score \\
  --runs eval-runs/codex/* \\
  --baseline eval-runs/benchmark-results.json
```

The built-in metrics cover validation status, citation coverage, claim markers, primary-source ratio, source-access health, budget utilization, and the DRACO-style negative-hallucination rubric. Factual precision and completeness remain external judge metrics unless a task-specific gold set is supplied. Do not report the answer-quality benchmark as a causal improvement claim until both systems have been run on the same question IDs and artifacts are preserved.

## Paired answer-quality comparison

After producing the same question IDs with a baseline agent and Codex, compare the saved artifacts:

```bash
hdr benchmark-compare \
  --baseline eval-runs/baseline \
  --candidate eval-runs/codex \
  --out eval-runs/comparison.json \
  --json
```

The command refuses to compare unpaired question IDs. It reports per-question and mean metric deltas, but deliberately does not call them an improvement or infer causality. Preserve the two run directories and any external factuality judgments alongside the comparison JSON.
