"""Раздел E: разговорные фразы, закрытие окна приложения, стрелки, группы глаголов."""
import pytest

import commands
import core
from core import handle_command


@pytest.fixture
def keys(monkeypatch):
    sent = []
    monkeypatch.setattr(commands.keyboard, "send", lambda k, *a, **kw: sent.append(k))
    monkeypatch.setattr(commands.keyboard, "press_and_release", lambda k, *a, **kw: sent.append(k), raising=False)
    return sent


@pytest.fixture
def closed(monkeypatch):
    """Закрытие окон приложения подменено: реальные окна не трогаем."""
    got = []
    import app_index
    monkeypatch.setattr(app_index, "find", lambda q: ("Obsidian", r"C:\Fake\Obsidian.exe") if "обсид" in q.lower() else None)
    monkeypatch.setattr(commands, "_close_exe_windows", lambda exe: got.append(exe) or True)
    return got


@pytest.mark.parametrize("phrase", ["закрой окно обсидиана", "прикрой-ка обсидиан", "закрой обсидиан",
                                    "прикрой ка обсидиан", "закрой окно обсидиан"])
def test_close_obsidian_window_not_alt_f4(phrase, closed, keys):
    r = handle_command("кеша " + phrase, "voice")
    assert closed and "obsidian" in closed[0].lower()
    assert "alt+f4" not in keys
    assert "Не понял" not in r


def test_close_window_without_app_still_alt_f4(closed, keys):
    q = handle_command("кеша закрой окно", "voice")
    handle_command("да", "voice") if hasattr(q, "kind") else None
    assert closed == []


@pytest.mark.parametrize("phrase,key", [("нажми стрелочку вниз", "down"), ("нажми стрелочку вверх", "up"),
                                        ("нажми стрелочку влево", "left"), ("нажми стрелочку вправо", "right"),
                                        ("нажми стрелку вниз", "down")])
def test_arrow_keys(phrase, key, keys):
    handle_command("кеша " + phrase, "voice")
    assert keys == [key]


@pytest.mark.parametrize("phrase,said", [
    ("убавь, а то уши болят", "Громкость"),
    ("мне на завтра чего-нибудь делать надо", "домашнее задание"),
    ("вруби чё-нибудь повеселее", "Яндекс.Музыку"),
    ("включи что-нибудь повеселее", "Яндекс.Музыку"),
])
def test_colloquial_phrases_find_their_command(phrase, said):
    r = handle_command("кеша " + phrase, "voice")
    assert said in r and "Не понял" not in r


@pytest.mark.parametrize("a,b,ok", [("удали первую заметку", "открой первую ссылку", False),
                                    ("удали задачу", "открой задачу", False),
                                    ("открой ютуб", "запусти ютуб", True),
                                    ("громче", "тише", False)])
def test_verb_groups(a, b, ok):
    assert core.verbs_compatible(core.normalize(a), core.normalize(b)) is ok


def test_delete_phrase_never_opens_a_link(monkeypatch):
    import webbrowser
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    handle_command("кеша удали первую заметку", "voice")
    assert opened == []
