"""Классификатор «по смыслу» (intent.py, rubert-tiny2)."""
import pytest

import intent
from core import registry
import commands  # noqa: F401  регистрация команд
from nlu import normalize

pytestmark = pytest.mark.skipif(not intent.available(), reason="нет models/intent/model.onnx")


def _name(phrase):
    hit = intent.find(normalize(phrase), registry.commands)
    return hit.cmd["name"] if hit else None


@pytest.mark.parametrize("phrase, expected", [
    ("а можно погромче", "volume_up"),
    ("сделай звук потише", "volume_down"),
    ("вруби музон", "play_music"),
    ("давай следующую песню", "music_next"),
    ("что там с погодой", "get_weather_cmd"),
    ("запусти ютубчик", "open_youtube"),
    ("убери окно вниз", "minimize_window"),
    ("покажи домашку", "school_homework"),
])
def test_paraphrase_found(phrase, expected):
    assert _name(phrase) == expected


@pytest.mark.parametrize("phrase", [
    "как дела у мамы", "мы смотрим видео", "смешной кот", "подожди я ем",
    "у меня болит голова", "завтра контрольная по алгебре", "ну короче он сказал",
])
def test_not_a_command(phrase):
    assert _name(phrase) is None


def test_risky_and_lock_never_guessed():
    names = {registry.commands[o]["name"] for o in set(intent._idx.owners)}
    risky = {c["name"] for c in registry.commands if c.get("risky")}
    assert not names & risky
    assert "lock_pc" not in names
    assert _name("выруби комп") is None


def test_shares_root():
    assert intent.shares_root("а можно погромче", "погромче")
    assert intent.shares_root("запусти ютубчик", "запусти ютуб")
    assert not intent.shares_root("смешной кот", "вс кот")


def test_handle_command_uses_meaning(monkeypatch):
    import core
    calls = []
    for cmd in registry.commands:
        if cmd["name"] == "volume_up":
            monkeypatch.setitem(cmd, "func", lambda text: calls.append(text) or "Громче")
    core.handle_command("а можно погромче", source="test", ai=False)
    assert calls, "фраза по смыслу должна дойти до volume_up"
