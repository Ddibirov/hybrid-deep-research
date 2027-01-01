# Examples

These files show the difference between a test fixture and a user-facing research artifact.

## `sample-report.md`

A small deterministic fixture used by tests. It is intentionally minimal and exists to exercise the evidence contract, not to answer a current research question.

## `real-report.md`

A historical full-length report example generated on **2026-07-22** from this prompt:

> Research the current state of open-source AI agent frameworks in 2026. Compare the main options, include community signals, contradictions, uncertainties, and a source list.

It demonstrates the shape a user receives after orchestration: frontmatter, executive summary, key findings, community pulse, contradictions, and sources. Treat every date-sensitive claim in it as historical. Re-run the same question through a current search backend before relying on any fact, version, star count, or community signal.

The runtime does not silently treat an example as current evidence. A live run must create fresh source, claim, access, coverage, fact-check, escalation, and manifest artifacts before it can be finalized as `validated`.

## `reddit-search-response.json`

A saved `rdt-cli` JSON response used by the Reddit adapter tests and offline CLI example. It is provider data for exercising normalization, not a current community finding. Run `hdr reddit-search "workflow" --fixture examples/reddit-search-response.json --json` to reproduce the adapter output without a network request.
