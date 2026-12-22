"""Offline tests for the package factory and unified CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ru_event_scrapers import available_parsers, create_parser
from ru_event_scrapers.cli import (
    _export_ml_dataset,
    _export_openroom,
    _export_parsed,
    _load_config_arg,
)
from ru_event_scrapers.common.base import ParsedEvent
from ru_event_scrapers.mts.adapter import MTSParser
from ru_event_scrapers.telegram.parser import TelegramChannelParser
from ru_event_scrapers.yandex.parser import SeleniumAfishaParser


def test_available_parsers_and_factory() -> None:
    assert available_parsers() == ("mts", "telegram", "yandex")
    assert isinstance(create_parser("telegram"), TelegramChannelParser)
    assert isinstance(create_parser("yandex"), SeleniumAfishaParser)
    assert isinstance(create_parser("selenium"), SeleniumAfishaParser)
    assert isinstance(create_parser("mts"), MTSParser)

    with pytest.raises(ValueError, match="Unsupported parser"):
        create_parser("unknown")


def test_load_config_arg_modes(tmp_path: Path) -> None:
    assert _load_config_arg(None) == {}

    dict_file = tmp_path / "cfg.json"
    dict_file.write_text(json.dumps({"region": "kazan", "max_pages": 2}), encoding="utf-8")
    assert _load_config_arg(str(dict_file)) == {"region": "kazan", "max_pages": 2}

    list_file = tmp_path / "channels.json"
    list_file.write_text(json.dumps([{"name": "demo"}]), encoding="utf-8")
    assert _load_config_arg(str(list_file)) == {"channels_file": str(list_file)}

    other_file = tmp_path / "config.yaml"
    other_file.write_text("key: value", encoding="utf-8")
    assert _load_config_arg(str(other_file)) == {"config_file": str(other_file)}

    assert _load_config_arg("headless=false, max_categories=2") == {
        "headless": "false",
        "max_categories": "2",
    }


def test_cli_exporters_create_parent_dirs(tmp_path: Path) -> None:
    events = [
        ParsedEvent(
            title="Show",
            url="https://example.com/show",
            category="theatre",
            price="1000 ₽",
        )
    ]

    parsed_out = tmp_path / "a" / "parsed.jsonl"
    _export_parsed(events, str(parsed_out))
    lines = parsed_out.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["title"] == "Show"

    openroom_out = tmp_path / "b" / "openroom.json"
    _export_openroom(events, str(openroom_out))
    openroom_data = json.loads(openroom_out.read_text(encoding="utf-8"))
    assert openroom_data[0]["open_room_name"] == "Show"

    ml_out = tmp_path / "c" / "dataset.json"
    _export_ml_dataset(events, str(ml_out), source="mts", city="Moscow")
    ml_data = json.loads(ml_out.read_text(encoding="utf-8"))
    assert ml_data[0]["source"] == "mts"
    assert ml_data[0]["price_min"] == 1000.0
