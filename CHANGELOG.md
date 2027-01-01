# Changelog

## 5.5.0

- Added `hdr reddit-search`, an optional provider adapter around the installed `rdt-cli` public Reddit search command.
- Normalized rdt JSON into the existing `hdr recon` findings envelope with source deduplication and graceful unavailable results for missing tools, rate limits, malformed output, and empty searches.
- Added a saved rdt response fixture and offline CLI/regression tests. The adapter is explicitly a collection boundary for Brief mode, not Deep Research or semantic verification.

## 5.4.0

- Added `hdr recon`, a provider-neutral boundary for normalized web, Reddit, X, GitHub, and Hacker News findings.
- Missing or unavailable providers now become explicit `[LACK_OF_DATA]` signals before the existing brief renderer runs.
- Added provider-envelope examples and normalization regression tests without adding live search or paid API calls.

## 5.3.0

- Added `hdr brief`, a deterministic short reconnaissance brief for structured findings.
- Added schema validation for platforms, URLs, source uniqueness, confidence, and lack-of-data markers.
- Documented the tradeoff between Brief and Deep Research and included an example input/output pair.

## 5.2.0

- Added `hdr demo`, a one-minute offline demonstration of the evidence-integrity contract.
- Added a public-facing README quickstart, CI badge, architecture explanation, and trust boundary.
- Kept the demo deterministic and network-free so reviewers can verify it immediately.
