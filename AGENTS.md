# EventTimelineEngine Project Guidance

EventTimelineEngine is a multi-source event clustering and timeline service. The import package is `chronicle`; the distribution name is `event-timeline-engine`.

## Layout

- `chronicle/`: core configuration, storage, deduplication, clustering, embeddings, summaries.
- `collectors/`: `RawDocument`, `BaseCollector`, registry, runner, RSS, Baidu, experimental Weibo.
- `apps/`: FastAPI, multi-source collector service, clustering scheduler.
- `tests/`: core tests, collector mock tests, schema and multi-source pipeline tests.
- `docs/`: requirements, technical design, collector guide, compliance, phase reports.

## Core rules

- Do not rewrite the MinHash LSH, HDBSCAN, agglomerative fallback, or timeline semantics. Keep changes at the adapter and orchestration edges.
- Preserve original tests. Do not delete or weaken a failing test to make it pass. Fix the implementation or document an environment skip.
- Keep platform logic inside `collectors/`. `chronicle/*` must not import a concrete platform collector.
- Collectors must not write to SQLite. The runner is the only write path from collectors.
- Tests must be offline. Use fixtures and `httpx.MockTransport`; real network tests are marked `live` and skipped by default.
- Never commit `.env`, API keys, cookies, tokens, databases, model caches, or large binary artifacts.
- Respect robots.txt, rate limits, login and captcha restrictions. Do not add bypass code.

## Commands

```bash
python -m pip install -e ".[dev]"
ruff check chronicle apps collectors tests scripts
black --check chronicle apps collectors tests scripts
mypy chronicle apps collectors scripts
pytest -q
```

Run all four quality gates before considering a code change complete. For documentation-only changes, still scan edited files for U+2014 (em dash) and verify links.

## Style

- Python 3.11+, type hints on public functions, Ruff and Black with line length 100.
- Chinese documentation is primary; keep the English one-line project description.
- Do not use the em dash character U+2014 in edited files.
- Describe implemented behavior precisely. Do not claim tests passed unless they were actually run.
- Keep `pyproject.toml`, `chronicle/__init__.py`, `CHANGELOG.md`, README badges, and tags consistent.

## Git

- Default branch: `main`.
- Use Conventional Commits, for example `feat: add RSS collector` or `docs: add T5 report`.
- One task per commit where practical. Do not bundle unrelated refactors.
- Create `v0.1.0` only after human confirmation and a complete validation pass.
