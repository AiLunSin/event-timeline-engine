# Changelog

All notable changes to this project are documented in this file.

The format is based on Keep a Changelog and this project follows Semantic Versioning for public tags.

## [0.1.0] - 2026-11-12

### Added

- Pluggable collector interface with `RawDocument`, `BaseCollector`, registry, and runner.
- RSS and Atom collector with multiple feeds, retries, timeout isolation, and optional full-text extraction.
- Baidu hot search collector with robots checks, rate limiting, fixture tests, and failure isolation.
- Experimental Weibo hot search adapter, disabled by default.
- SQLite schema v4 with `docs.raw_meta` and `source_runs`.
- `/sources` API and database-aware `/health`.
- Duplicate-to-representative cluster mapping so multi-source reports stay in the timeline.
- CJK-aware MinHash tokenization and TF-IDF character n-grams.
- Optional OpenAI-compatible LLM summary with extractive fallback.
- Docker Compose deployment with an init service and persistent SQLite volume.
- CI jobs for quality, tests, Docker startup, dependency audit, and secret scan.
- GitHub issue forms, pull request template, contribution guide, code of conduct, and security policy.

### Changed

- Distribution name changed to `event-timeline-engine`; the import package remains `chronicle`.
- Python target is 3.11 or newer.
- `chronicle-collector` now runs the multi-source runner. The original Hacker News collector remains available as `chronicle-collector-hn`.

### Fixed

- `readability-lxml` works with lxml 6 by adding `lxml-html-clean`.
- Source feed failures no longer block other feeds.
- Near-duplicate documents are no longer dropped from event timelines.

### Security

- `.env` and local data are ignored.
- CI scans tracked files for common secret patterns and oversized artifacts.
- LLM keys are read from environment variables only and are not logged.

### Credits

- Based on Chronicle 0.2.0 by Nick Anderson, MIT licensed.
