"""Командный интерфейс для парсера МТС Live."""

import argparse
import logging
import sys
from typing import List

from .models import Event
from .parser import MTSLiveParser
from .settings import MTSSettingsConfig
from .storage import EventStorage
from .exporters import EventExporter, ReportGenerator


def setup_logging(verbose: bool = False, log_file: str = "mts_parser.log") -> None:
    """Настраивает формат и уровень логирования."""

    handlers: List[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
    )


def create_parser() -> argparse.ArgumentParser:
    """Создает и возвращает парсер аргументов командной строки."""

    parser = argparse.ArgumentParser(
        description="Сбор событий с сайта live.mts.ru",
    )

    parser.add_argument("--region", default="moscow", help="Регион для парсинга (по умолчанию: moscow)")
    parser.add_argument(
        "--fetch-details",
        action="store_true",
        help="Загружать детальные страницы событий (описание, теги)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        help="Максимальное количество страниц на категорию",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=1.0,
        help="Задержка между запросами при загрузке деталей (секунды)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Таймаут HTTP-запросов (секунды)",
    )
    parser.add_argument(
        "--retries",
        type=int,
        default=3,
        help="Количество повторов HTTP-запросов при ошибках",
    )
    parser.add_argument(
        "--storage",
        default="mts_live_events.db",
        help="Файл SQLite-хранилища",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Каталог для сохранения экспортируемых файлов",
    )
    parser.add_argument(
        "--formats",
        nargs="+",
        default=["csv", "jsonl"],
        choices=["csv", "jsonl", "parquet"],
        help="Форматы экспорта",
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Не экспортировать результаты в файлы",
    )
    parser.add_argument(
        "--stats",
        action="store_true",
        help="Показать статистику из хранилища и выйти",
    )
    parser.add_argument(
        "--cleanup",
        action="store_true",
        help="Удалить события старше N дней",
    )
    parser.add_argument(
        "--cleanup-days",
        type=int,
        default=30,
        help="Используется с --cleanup: сколько дней хранить события",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Подробный режим логирования",
    )

    return parser


def _store_events(storage: EventStorage, events: List[Event]) -> List[Event]:
    """Сохраняет события в хранилище и возвращает список новых."""

    new_events: List[Event] = []
    for event in events:
        if storage.add_event(event):
            new_events.append(event)
    return new_events


def show_stats(storage: EventStorage) -> None:
    """Печатает статистику по сохраненным событиям."""

    total = storage.get_event_count()
    print("\n" + "=" * 60)
    print("СТАТИСТИКА ХРАНИЛИЩА")
    print("=" * 60)
    print(f"Всего событий: {total}")

    if total:
        print("\nПо регионам:")
        for region in ("moscow", "saint-petersburg", "novosibirsk", "kazan"):
            count = storage.get_event_count(region)
            if count:
                print(f"  {region:20} {count:>6}")

    print("=" * 60 + "\n")


def cleanup_old_events(storage: EventStorage, days: int) -> None:
    """Удаляет старые записи и выводит информацию."""

    deleted = storage.clear_old_events(days)
    print(f"Удалено {deleted} событий старше {days} дней")


def run(args: argparse.Namespace) -> None:
    """Точка входа для основного сценария парсинга."""

    setup_logging(verbose=args.verbose)
    logger = logging.getLogger("mts_live.cli")

    storage = EventStorage(args.storage)

    if args.stats:
        show_stats(storage)
        return

    if args.cleanup:
        cleanup_old_events(storage, args.cleanup_days)
        return

    config = MTSSettingsConfig(
        region=args.region,
        delay=args.delay,
        request_timeout=args.timeout,
        retry_total=args.retries,
    )

    parser = MTSLiveParser(config=config)

    logger.info(
        "Запуск парсинга: регион=%s, детали=%s, максимум страниц=%s",
        args.region,
        args.fetch_details,
        args.max_pages or "все",
    )

    events = parser.parse_all_categories(
        fetch_details=args.fetch_details,
        max_pages=args.max_pages,
    )

    if not events:
        logger.warning("Не удалось собрать события")
        return

    logger.info("Собрано %s событий", len(events))

    new_events = _store_events(storage, events)
    logger.info("Новых событий: %s", len(new_events))

    report_source = new_events if new_events else events

    if not args.no_export:
        exporter = EventExporter(args.output_dir)
        export_results = exporter.export_all(report_source, args.region, args.formats)
        print("\n" + "=" * 60)
        print("РЕЗУЛЬТАТЫ ЭКСПОРТА")
        print("=" * 60)
        for fmt, path in export_results.items():
            if path:
                print(f"✓ {fmt.upper():8} → {path}")
            else:
                print(f"✗ {fmt.upper():8} → ошибка")
        print("=" * 60 + "\n")

    report = ReportGenerator.generate_summary(report_source, args.region)
    print("\n" + report)


def main() -> None:
    """CLI входная точка."""

    parser = create_parser()
    args = parser.parse_args()

    try:
        run(args)
    except KeyboardInterrupt:
        print("\nПарсинг прерван пользователем")
    except Exception as exc:  # pragma: no cover - защитный блок
        logging.getLogger("mts_live.cli").error("Критическая ошибка: %s", exc, exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
