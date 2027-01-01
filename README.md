# Hybrid Deep Research

> A provider-neutral research pipeline that makes every answer auditable.

[![CI](https://github.com/Ddibirov/hybrid-deep-research/actions/workflows/test.yml/badge.svg)](https://github.com/Ddibirov/hybrid-deep-research/actions/workflows/test.yml)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

A multi-round hybrid research pipeline for AI agents. Combines iterative deepening, parallel subagents, a director/investigator pattern, social signal collection (Reddit, X, Hacker News, YouTube, GitHub), pre-synthesis quality filtering, and deterministic URL verification.

The core answer is a small, deterministic evidence layer that binds claims, sources, access checks, coverage, fact-checks, and the final report together. Codex, Hermes, LangGraph, CrewAI, or another orchestrator can run the research. The same gates decide whether the result is complete.

## Try it in one minute

The repository includes an offline demo that needs no API key, model, search backend, or network access:

```bash
git clone https://github.com/Ddibirov/hybrid-deep-research.git
cd hybrid-deep-research
python -m pip install -e .
hdr demo
```

The demo runs four integrity scenarios. It accepts a complete bound run and deliberately rejects a tampered report, missing coverage, and a foreign source-access record. For machine-readable output, use `hdr benchmark-smoke --json`.

For a real run, pair the deterministic core with an agent orchestrator and follow the contract in [`SKILL.md`](SKILL.md):

```bash
hdr verify report.md --registry source_registry.json --claims claims.jsonl
hdr finalize report.md --manifest report_manifest.json --registry source_registry.json \
  --claims claims.jsonl --semantic-verification passed
```

The final command can only mark a report `validated` when the bound artifacts agree with the exact report body.

## Brief versus Deep Research

`hdr brief` is a fast reconnaissance mode. It accepts structured findings from an orchestrator and renders a deterministic Markdown brief with signals, confidence, known points, unknowns, and an explicit limit. It is useful when speed and orientation matter more than exhaustive source coverage.

```bash
hdr brief findings.json --output brief.md
```

The brief is not a validated Deep Research report. When the open questions or source limits matter, escalate with `hdr research "<question>"` through the full orchestration and evidence-gate workflow in `SKILL.md`. See [`examples/brief-input.json`](examples/brief-input.json) and [`examples/brief-output.md`](examples/brief-output.md).

External orchestrators can feed a provider-neutral envelope to `hdr recon`:

```bash
hdr recon recon-input.json --output brief.md
```

The envelope contains `question`, `generated_at`, and a `providers` object keyed by `web`, `reddit`, `x`, `github`, and `hacker_news`. Each provider returns `status: ok` with normalized findings or `status: unavailable` with a reason. Missing or unavailable providers become explicit `[LACK_OF_DATA]` signals. The runtime normalizes and validates the findings, but it does not search, call APIs, or invent claims. See [`examples/recon-input.json`](examples/recon-input.json) and [`examples/recon-output.md`](examples/recon-output.md).

### Optional Reddit adapter via rdt-cli

When `rdt-cli` is installed, the explicit `reddit-search` command can collect public Reddit search results and emit a provider envelope that can be placed under `providers.reddit` for `hdr recon`:

```bash
hdr reddit-search "evidence integrity" --limit 5 --json
```

The adapter invokes `rdt search --json --full-text` only for this command. It preserves titles, post text, permalinks, and provider metadata from the returned payload, removes duplicate source URLs, and returns `status: unavailable` with a reason when `rdt` is missing, rate-limited, malformed, or empty. It is a collection boundary for a fast brief, not Deep Research and not a semantic fact-check. Use the saved fixture for a deterministic offline check:

```bash
hdr reddit-search "evidence integrity" --limit 2 \
  --fixture examples/reddit-search-response.json --json
```

## See a finished research artifact

The offline demo proves the gates. This historical example shows the user-facing result those gates protect:

```text
User: Research the current state of open-source AI agent frameworks.
      Compare the main options, include community signals, contradictions,
      and a source list.

Output: examples/real-report.md
```

Open [`examples/real-report.md`](examples/real-report.md) to see the complete shape: frontmatter, executive summary, key findings, community pulse, contradictions, uncertainties, and sources. It is a **July 2026 historical example**, not a claim about the current state of those projects. See [`examples/README.md`](examples/README.md) for the distinction between the reproducible fixture and the full report example.

## What It Does

Given a research question, the pipeline silently produces a cited research report. The user gives a request — gets a result. No intermediate output.

1. **Generates a structured brief** — auto-detects category (product / comparison / howto / factcheck / general), applies default depth (override with "quick research" / "deep dive")
2. **Decomposes** into subtopics × source matrix with per-query research goals (Director)
3. **Dispatches parallel investigators** — Web, Social, GitHub — each with focused queries and compression (200 words max per finding)
4. **Critic review** (exhaustive mode) — filters findings before synthesis: dead URLs, stale data, mislabeled credibility, internal contradictions removed
5. **Gap check + smart stop** — simplified CONTINUE/SYNTHESIZE decision, breadth halving per round
6. **Synthesizes** with source authority weighting (official docs > news > blogs > social posts), evolving report updated each round
7. **Verifies** — deterministic URL accessibility check (curl) + LLM fact-check + citation validation (max 3 retries)

## Architecture

```
User Input → Brief (auto category + depth) → Director → Investigators (parallel)
    → Gap Check → Critic (exhaustive only) → Director Review
    → (CONTINUE: Synthesist updates evolving report → loop)
    → (SYNTHESIZE: Synthesist final polish → Verifier → Report)
```

All roles share one model — the agent's default (`delegation.model`).

## Depth Modes

| Mode | Rounds | Subtopics | Critic | Verification | Use case |
|------|--------|-----------|--------|-------------|----------|
| **surface** | 1 | 3 | No | No | Quick overviews (~2 min) |
| **moderate** | 2 | 3-5 | No | 1 retry | Default for most questions (~10 min) |
| **exhaustive** | 4 | 5 | Yes | 3 retries | Complex multi-faceted questions (~30 min) |

Depth defaults to `moderate` — no guessing from question complexity. Override with "quick research" (surface) or "deep dive" (exhaustive).

## Key Features

- **Silent execution** — request → result, no intermediate output
- **Evolving report** — Synthesist updates draft each round (not build-from-scratch), uses synthesis window (last 10 findings) to control context
- **Goal-based extraction** — structured finding records: rational, evidence, summary, confidence, follow-up questions
- **Auto category detection** — product / comparison / howto / factcheck / general → format template
- **Breadth halving** — `ceil(breadth/2)` per round: start wide (4 queries), narrow deep (2 → 1)
- **Research goal carrier** — each query carries intent ("why this query, what we expect to find"), passed between rounds
- **Compression layer** — investigators compress findings to ≤200 words evidence before returning
- **Critic agent** (exhaustive mode) — pre-synthesis filtering: dead URLs, stale data, mislabeled credibility, contradictions removed
- **Source authority weighting** — `official_docs (1.0) > news (0.7) > analysis/repo (0.6) > blog (0.4) > social_post (0.3)`. On conflict, higher weight wins.
- **URL accessibility check** — Verifier curls every URL. 404/403 → `[URL_DEAD]`, timeout → `[URL_TIMEOUT]`
- **Reddit via cookies** — authenticated curl with `cookies.txt` (Reddit blocks unauthenticated JSON/RSS with 403 Cloudflare)
- **Rate limit handling** — `[SOURCE_ERROR: RATE_LIMIT]` markers, fallback to `site:` search
- **Agent failure recovery** — subagent crashes retried once, then `[AGENT_FAILED]`
- **Fallback report** — if Synthesist fails, raw findings published as `status: unverified_gaps`
- **Short report expansion** — if final report < 400 words, auto-expand with follow-up prompt
- **Dynamic time-boxing** — auto-detects "last 24 hours" for breaking news
- **Date grounding** — current date preamble prevents stale queries from training cutoff
- **Crash recovery** — state persists after each phase in `state.json`

## Why this exists

Research agents are good at finding and synthesizing information, but a polished answer can still hide a dead link, an unsupported number, a missing source, or a report that no longer matches the artifacts used to check it. Hybrid Deep Research separates those concerns:

- **Agents explore.** The orchestrator chooses queries, delegates investigators, and writes the report.
- **The runtime proves.** Standard-library scripts enforce identity, provenance, coverage, access health, escalation, and finalization invariants.
- **People decide.** Semantic fact-checking and unresolved contradictions remain visible instead of being silently converted into confidence.

This is an evidence contract. It does not claim that one model or benchmark is universally better than another.

## Installation

### Codex-first / standalone core

The deterministic core is independent of Hermes or any other agent. Install it locally from the repository:

```bash
python -m pip install -e .
hdr --help
```

Use `SKILL.md` as the orchestration contract in Codex or another Agent Skills-compatible tool. The `hdr` command routes verification, fact-check, coverage, escalation, and finalization scripts; it never invokes a model by itself.

Example:

```bash
hdr verify report.md --registry source_registry.json --claims claims.jsonl
hdr finalize report.md --manifest report_manifest.json --registry source_registry.json \
  --claims claims.jsonl --semantic-verification passed
```

For development and CI:

```bash
python -m pip install -e '.[test]'
python -m pytest
```

### Optional Hermes adapter

The same `SKILL.md` can be copied into Hermes when that is your preferred orchestrator:

```bash
cp -r hybrid-deep-research ~/.hermes/skills/research/
```

Hermes is not required by the runtime or by the Codex workflow.

### Other agent frameworks

`SKILL.md` and `references/roles.md` contain the orchestration contract and role prompts. They can be adapted to LangGraph, CrewAI, AutoGen, or another framework while the deterministic core remains the same.

## Prerequisites

- An AI agent framework that supports:
  - **Parallel subagent dispatch** (for example, Codex Tasks, Hermes `delegate_task`, or LangGraph branches)
  - **Web search** capability
  - **HTTP requests** via curl or equivalent (for GitHub API, HN Algolia API, Reddit JSON)
- A search backend (e.g., SearXNG, or any web search API)
- Optional but recommended for Reddit: authenticated access via [rdt-cli](https://github.com/htsummersky/rdt-cli) + `browser-cookie3` (reads Chrome cookies automatically, no manual export needed). Without it, Reddit sources are marked `[LACK_OF_DATA]` — there is intentionally no `site:reddit.com` fallback, since it returns irrelevant results for niche topics and lets the model fake coverage.
- Optional: an X/Twitter provider executable accepting `--query`, `--limit`, and `--json`; without it, X returns `[LACK_OF_DATA: X]`. YouTube transcript tools remain optional and are not part of the default Codex-first demo.

## Configuration

No configuration required. All roles run on `delegation.model` from the agent config.

## Usage

Ask your agent to research something:

```
Research the current state of local LLM inference frameworks —
what people are using, what's new in the last 30 days, and what
the community thinks about performance vs ease of use.
```

The agent will:
1. Auto-detect category, apply default depth
2. Run parallel investigators (silent — no intermediate output)
3. Critic-filter findings (exhaustive mode)
4. Synthesize with source authority weighting
5. Verify URLs and citations
6. Save the report to `.hybrid-research/{slug}/{slug}.md`

## File Structure

```
hybrid-deep-research/
├── SKILL.md                    # Main Agent Skill — pipeline procedure
├── AGENTS.md                  # Codex/contributor instructions
├── README.md                   # This file
├── pyproject.toml              # Package metadata and `hdr` entry point
├── LICENSE                     # MIT
├── .gitignore
├── scripts/                      # Deterministic runtime (stdlib Python)
│   ├── cli.py                    # Provider-neutral `hdr` command router
│   ├── benchmark_smoke.py        # Offline integrity benchmark
│   ├── x_search.py               # Optional X/Twitter provider adapter
│   ├── reddit_search.py           # Optional Reddit adapter via rdt-cli
│   ├── source_registry.py        # Frozen source registry — URL fabrication impossible
│   ├── claim_ledger.py           # Claim ledger with evidence links
│   ├── check_sources.py          # HTTP accessibility classification
│   ├── verify_report.py          # Structural validation of the report
│   ├── evidence_integrity.py     # Versioned identities and bound artifact checks
│   ├── finalize_report.py        # Writes status: validated only after complete evidence checks
│   ├── annotate_report.py        # Auto-inserts claim markers (<!-- claims: C# -->)
│   ├── fact_check_claims.py      # Bound semantic verdicts + strict numeric checks
│   ├── eval_citations.py         # Citation-quality scoring: link works / relevant / fact check
│   ├── dedup_claims.py           # Deterministic claim dedup (same numbers, source overlap)
│   ├── check_coverage.py         # Coverage assertions: domain independence + primary preference
│   ├── escalations.py            # Structured human escalation (refuted ⇒ needs_review)
│   ├── run_benchmark.py          # Benchmark runner: briefs from evals + baseline tracking
│   ├── research_state.py         # Global budgets + adaptive stop + per-subtopic saturation
│   └── ...                       # io_utils, report_model, benchmark
├── .github/workflows/test.yml  # Python 3.10–3.13 CI
├── benchmarks/                  # Reproducible benchmark documentation
├── tests/                       # Unit/integration tests
├── fixtures/                     # Valid EN/ES end-to-end fixtures
├── evals/                        # Benchmark questions
├── references/
│   ├── roles.md                # Detailed role prompts for all 8 roles
│   ├── improvement-candidates-2026-08.md
│   └── research-evidence-2026-08.md
└── examples/
    └── sample-report.md        # Example output
```

LLMs make semantic decisions. The runtime scripts enforce invariants. Run `python3 -m pytest tests/` to verify. The runtime layer is required. A run without frozen registry and ledger, structural verification, complete source access, coverage, escalation and fact-check artifacts is incomplete and never marked `validated`. `--semantic-verification passed` records a model result, but cannot replace the bound fact-check artifact. Artifacts carry SHA-256 identities for the exact report body, claim ledger and source registry they checked.

## Benchmarking

Track the original research idea with two separate benchmark layers.

### Offline evidence-integrity smoke benchmark

This uses no model, search backend, or network. A valid bound run must pass; report and artifact tampering must be rejected:

```bash
hdr benchmark-smoke --json
```

### Paired answer-quality comparison

After producing the same question IDs with a baseline agent and Codex, compare the saved artifacts:

```bash
hdr benchmark-compare \
  --baseline eval-runs/baseline \
  --candidate eval-runs/codex \
  --out eval-runs/comparison.json \
  --json
```

The comparator refuses unpaired question IDs and reports per-question and mean metric deltas. It deliberately does not call them an improvement or infer causality.

### Research experiments

Use the fixed question set in `evals/questions.json`. Run the same question IDs with a baseline agent and with Hybrid Deep Research, then score the stored runs:

```bash
python3 scripts/run_benchmark.py prepare --question software-01 --out .hybrid-research/bench-software-01
python3 scripts/run_benchmark.py score --runs .hybrid-research/bench-software-01 \
  --baseline .hybrid-research/benchmark-results.json
python3 scripts/run_benchmark.py baseline --baseline .hybrid-research/benchmark-results.json
```

`score` combines validation, citation coverage, primary-source ratio, access health, budget utilization, triad scores, and the DRACO-style rubric. Factual precision and completeness require an external human/model judge or a task-specific gold set. Do not report a causal improvement until both systems have run the same question IDs and their artifacts are preserved.

## Output

Reports saved to `.hybrid-research/{slug}/`:

- `{slug}.md` — Final report with YAML frontmatter (status, topic, rounds, sources count, verification result)
- `raw_findings/` — Per-subtopic investigator findings
- `state.json` — Pipeline state for crash recovery (multi-round runs)

## Limitations

- All roles share one model (`delegation.model`) — no per-role model override in `delegate_task`.
- Reddit requires `cookies.txt` (or rdt-cli) for reliable access. Without it, Reddit sources are marked `[LACK_OF_DATA]` — no `site:` fallback.
- GitHub API rate limits: 60 req/hour without token, 5000 with token.
- Social platform APIs may require authentication or have rate limits.

## License

MIT — see [LICENSE](LICENSE)
