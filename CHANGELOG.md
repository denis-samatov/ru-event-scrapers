# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-22

### Added
- Standard `src/ru_event_scrapers/` package layout with PEP 621 `pyproject.toml`, console entry points (`ru-event-scrapers` and `mts-live-scraper`), and optional dependency extras.
- Unified async `MTSParser` adapter integrating MTS Live into `create_parser("mts")` and the unified CLI.
- Lazy parser registry (`available_parsers()` and `create_parser()`) so optional browser dependencies are not imported eagerly.
- Typed configuration coercion helpers (`parse_bool`, `parse_int`, `parse_optional_int`, `parse_float`) and `DependencyError` exception.
- Comprehensive offline unit test suite covering text/config/retry helpers, adapters, Telegram, Yandex Afisha, MTS Live, and CLI/exporters.
- GitHub Actions CI matrix across Python 3.11, 3.12, and 3.13 running Ruff, mypy (strict), and pytest with coverage.
- MIT `LICENSE`, `CONTRIBUTING.md`, `CHANGELOG.md`, example Telegram channels config, and English documentation across root and module READMEs.

### Changed
- Renamed project and repository from `event-parser` to `ru-event-scrapers`.
- Replaced `asyncio.get_event_loop()` with `asyncio.get_running_loop()` and deprecated `datetime.utcnow()` with timezone-aware `datetime.now(UTC)`.
- Updated `normalize_whitespace()` to collapse horizontal whitespace while preserving line breaks needed for Telegram title extraction.
- Translated module docstrings and CLI messages to English.

### Fixed
- Fixed `@retry_with_backoff` breaking async generator methods (`scrape_category`) by wrapping them in a coroutine instead of an async generator; added safe retry-before-first-yield semantics.
- Fixed string boolean parsing bug where `--config headless=false` evaluated to `True`.
- Fixed broken imports in `mts` (`MTSSelectors` non-existent export and non-relative `models`/`settings` imports).
- Fixed `EventStorage.clear_old_events()` to use `cursor.rowcount` and create parent directories for SQLite paths.
- Fixed `_export_parsed()` to create parent directories and use a context manager.
- Removed insecure global `ssl._create_unverified_context` override from `SeleniumAfishaParser.initialize()`.

### Removed
- Removed tracked runtime artifacts and scratch files (`.DS_Store`, `main.ipynb`, and `mts_parser/output/*`).

## [0.1.0] - 2025-11-08

### Added
- Initial unified `BaseParser` interface, `ParsedEvent` model, and downstream adapters (`to_openroom`, `to_ml_dataset_item`).
- Telegram public channel parser, Yandex Afisha Selenium parser, and standalone MTS Live parser.
- Basic docstrings and initial `_close_popups_async` syntax fix.
