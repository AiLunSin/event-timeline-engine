## Summary

Describe the change and the user-facing impact.

## Type of change

- [ ] Bug fix
- [ ] Feature
- [ ] Collector
- [ ] Documentation
- [ ] Build / CI
- [ ] Refactor without behavior change

## Verification

Commands run:

```bash
ruff check chronicle apps collectors tests scripts
black --check chronicle apps collectors tests scripts
mypy chronicle apps collectors scripts
pytest -q
```

- [ ] Tests pass locally.
- [ ] New behavior has a test or a fixture.
- [ ] Collector changes use mock HTTP, not live network.
- [ ] No `.env`, API key, cookie, or database file is included.
- [ ] New data sources respect robots.txt and a low request rate.
- [ ] README or docs updated when behavior or configuration changed.

## Related issues

Closes #
