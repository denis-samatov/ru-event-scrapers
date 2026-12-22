# Contributing

Contributions are welcome! Please follow the guidelines below to keep the codebase clean and reliable.

## Development Setup

```bash
pip install -e ".[dev,telegram,mts]"
```

## Quality Checks

Run all checks locally before opening a pull request:

```bash
ruff check src tests
ruff format --check src tests
mypy src
pytest -v --cov=ru_event_scrapers --cov-report=term-missing
```

## Pull Request Guidelines

- Branch from `main` using a descriptive prefix (`feat/`, `fix/`, `refactor/`, `docs/`, `test/`, `chore/`).
- Keep pull requests focused and include offline unit tests for any behavior changes (no live network calls or browser launches in tests).
- Follow conventional, imperative commit subjects (capitalized, max 72 characters, no trailing period).
- Ensure CI passes across all configured Python versions.
