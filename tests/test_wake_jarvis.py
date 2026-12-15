"""Профиль «Джарвис»: своя копия wake_text, собранная с этим профилем (остальные тесты — на «Кеше»)."""
import importlib.util
from pathlib import Path

import pytest

import config

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def jarvis(monkeypatch):
    profile = config.WAKE_PROFILES["jarvis"]
    monkeypatch.setattr(config, "WAKE", profile)
    monkeypatch.setattr(config, "WAKE_WORDS", profile["words"])
    monkeypatch.setattr(config, "WAKE_ALIASES", profile["aliases"])
    spec = importlib.util.spec_from_file_location("wake_text_jarvis", ROOT / "wake_text.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("text, cmd", [
    ("Джарвис, открой браузер", "открой браузер"), ("открой браузер, джарвис", "открой браузер"),
    ("эй Жарвис который час", "который час"), ("Jarvis, стоп", "стоп"),
    ("чарвиз открой браузер", "открой браузер"), ("дарвис который час", "который час")])
def test_jarvis_wakes(jarvis, text, cmd):
    assert jarvis.has_wake(text) and jarvis.strip_wake(text) == cmd


@pytest.mark.parametrize("text", ["Кеша, открой браузер", "сервис на завтра", "гоша привет", "напиши что жарко", "Дарвин был прав", "это чарвиз", "салют"])
def test_jarvis_ignores(jarvis, text):
    assert not jarvis.has_wake(text)


def test_jarvis_soft_check(jarvis):
    assert jarvis.near_kesha("джаривс") and not jarvis.near_kesha("сервис")


def test_jarvis_trusts_confident_detector(jarvis):
    for junk in ("кеша", "ну", "дай", "поздравляю", "эгоистка"):
        assert not jarvis.trusted_bare(junk, 1.0), junk
    for heard in ("чарльс", "арвиз", "чавис", "дарус"):
        assert jarvis.trusted_bare(heard, 1.0), heard
    assert jarvis.trusted_bare("чарльс", 1.0) and jarvis.trusted_bare("сервис приём", 0.99)
    assert not jarvis.trusted_bare("чарльз", 0.9) and not jarvis.trusted_bare("сервис снова не работает", 1.0)


@pytest.mark.parametrize("text, heard, cmd", [
    ("сервис открой браузер", "сервис", "открой браузер"), ("чарльз который час", "чарльз", "который час"),
    ("а вишь", "а вишь", ""), ("открой браузер", "кал", "открой браузер"), ("сверни окно", "чавис", "сверни окно")])
def test_jarvis_drops_misheard_word(jarvis, text, heard, cmd):
    assert jarvis.drop_misheard(text, heard) == cmd


@pytest.fixture
def both(monkeypatch):
    profile = config.WAKE_PROFILES["both"]
    monkeypatch.setattr(config, "WAKE", profile)
    monkeypatch.setattr(config, "WAKE_WORDS", profile["words"])
    monkeypatch.setattr(config, "WAKE_ALIASES", profile["aliases"])
    spec = importlib.util.spec_from_file_location("wake_text_both", ROOT / "wake_text.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("text", ["Джарвис, открой браузер", "Кеша, открой браузер", "чарвис открой браузер",
                                  "каша открой браузер"])
def test_both_names_wake(both, text):
    assert both.has_wake(text) and both.strip_wake(text) == "открой браузер"


def test_both_ignores_other_words(both):
    for text in ("сервис на завтра", "наша каша остыла", "открой браузер"):
        assert not both.has_wake(text), text
    assert both.near_kesha("меша") and both.near_kesha("джаривс") and not both.near_kesha("сервис")
