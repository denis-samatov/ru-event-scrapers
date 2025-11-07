# МТС Live Parser

Парсер мероприятий с сайта [https://live.mts.ru](https://live.mts.ru). Проходит по всем категориям региона, поддерживает пагинацию и сохраняет события в удобные форматы.

## Возможности
- Обход всех категорий выбранного региона
- Загрузка описаний и тегов события (опционально)
- Удаление дубликатов и сохранение в SQLite-хранилище
- Экспорт в `CSV`, `JSONL`, `Parquet`
- Текстовые отчеты с топом площадок

## Установка
```bash
pip install requests beautifulsoup4 pandas pyarrow
```
*(для экспорта в Parquet требуются `pandas` и `pyarrow`)*

## CLI
```bash
python -m mts_parser.cli --region moscow
```
Полезные флаги:
```bash
python -m mts_parser.cli --region kazan --fetch-details --max-pages 2 --formats csv jsonl
python -m mts_parser.cli --stats          # показать статистику из хранилища
python -m mts_parser.cli --cleanup --cleanup-days 60
```

## Использование как библиотеки
```python
from mts_parser.parser import MTSLiveParser
from mts_parser.settings import MTSSettingsConfig

config = MTSSettingsConfig(region="moscow", delay=1.0)
parser = MTSLiveParser(config=config)
events = parser.parse_all_categories(fetch_details=False)

parser.save_to_json(events, "events.json")
parser.save_to_jsonl(events, "events.jsonl")

stats = parser.get_statistics(events)
print(f"Найдено {stats['total_events']} событий")
```

## Модель события
```python
from mts_parser.models import Event

Event(
    name="Концерт",
    url="https://live.mts.ru/events/...",
    date="27 октября, 19:00",
    place="Крокус Сити Холл",
    price="от 2 500 ₽",
    image_url="https://...",
    tags=["Концерт"],
    description="Описание",
    category="concerts",
    region="moscow",
)
```
Каждый объект получает `event_id`, вычисляемый из URL, даты и площадки.

## Хранилище
```python
from mts_parser.storage import EventStorage

storage = EventStorage("mts_live_events.db")
new_events = [event for event in events if storage.add_event(event)]
print("Новых событий:", len(new_events))
print("Всего в базе:", storage.get_event_count())
```

## Экспорт и отчеты
```python
from mts_parser.exporters import EventExporter, ReportGenerator

exporter = EventExporter("output")
exporter.export_all(events, "moscow", ["csv", "jsonl"])

report = ReportGenerator.generate_summary(events, "moscow")
print(report)
```

## Логирование
```python
import logging

logging.basicConfig(level=logging.INFO)
```

## Ограничения
- Разметка сайта может измениться, что потребует корректировки селекторов
- Соблюдайте разумные задержки между запросами
- Экспорт Parquet требует `pandas` и `pyarrow`
