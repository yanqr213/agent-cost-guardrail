# Changelog

## 0.4.0 - 2026-06-09

- Added `import-usage` adapters for OpenAI Responses/Chat usage, Anthropic Claude usage, LiteLLM JSON/JSONL records, and Codex-style JSONL events.
- Added a compact `--summary-output` Markdown report for GitHub Actions Step Summary while keeping full JSON/Markdown/JUnit reports available as artifacts.
- Exported provider import helpers from the Python API for teams that want to normalize usage before applying budget policy.
- Added provider example fixtures, CLI smoke coverage, importer unit tests, and CI validation for normalized usage.
- Expanded Chinese and English README docs with provider import workflows and CI integration examples.

## 0.3.0 - 2026-06-09

- Added `estimate` for preflight budget checks before an agent task runs.
- Estimates accept model name, token budgets, cached/reasoning tokens, tool-call counts, session metadata, policy, prices, and JSON/Markdown/JUnit output.
- Reused the existing policy engine and exit-code behavior so estimates can block CI the same way real session reports do.
- Added CLI tests and GitHub Actions smoke coverage for estimate reports.
- Expanded Chinese and English README docs with preflight workflows.

## 0.2.0 - 2026-06-08

- Added JUnit XML output for CI test report dashboards.
- Added JUnit reporter and CLI coverage.
- Added CI smoke coverage for JUnit output.
- Updated project URLs to the public GitHub repository.

## 0.1.0 - 2026-06-08

- Initial public release.
- Added JSON and Markdown reports, policy checks, exit codes, examples, and CI.
