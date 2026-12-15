"""Звонки и чаты по номеру: os.startfile и BgControl подменены, настоящих звонков и окон нет."""
import json

import pytest

from features import calls, contacts


class FakeBg:
    def __init__(self):
        self.clicked = []

    def windows(self):
        return [{"hwnd": 5, "title": "(1) WhatsApp", "minimized": False, "ghost": False},
                {"hwnd": 7, "title": "WhatsApp", "minimized": False, "ghost": False},
                {"hwnd": 9, "title": "Связь с телефоном", "minimized": False, "ghost": False}]

    def click(self, window, name, control_type=""):
        self.clicked.append((window, name))
        return name


@pytest.fixture
def env(monkeypatch, tmp_path):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"мама": {"phone": "+7 900 111-22-33", "aliases": ["мамуля"], "wa_name": "Мама"},
                             "безномера": {}}), encoding="utf-8")
    monkeypatch.setattr(contacts, "PATH", f)
    bg, opened = FakeBg(), []
    monkeypatch.setattr(calls, "_bg", lambda: bg)
    monkeypatch.setattr(calls.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(calls, "current_woke", lambda: True)
    monkeypatch.setattr(calls, "_open_chat_title", lambda hwnd: "Мама 💝")
    monkeypatch.setattr(calls.time, "sleep", lambda s: None)
    monkeypatch.setattr(calls, "_async", lambda fn, *a: setattr(bg, "result", fn(*a)))
    bg.opened = opened
    return bg


@pytest.mark.parametrize("phrase", ["позвони маме", "набери маме", "позвони маме в вотсап", "позвони мамуле в вотсапе"])
def test_whatsapp_call_no_question(env, phrase):
    r = calls.call_contact(phrase)
    assert isinstance(r, str) and "Звоню" in r                       # не Question: без подтверждения
    assert env.opened == ["whatsapp://send?phone=79001112233"]
    assert env.clicked == [(7, "Аудиозвонок")] and env.result is None   # точное окно, не «(1) WhatsApp»


def test_wrong_chat_is_not_called(env, monkeypatch):
    monkeypatch.setattr(calls, "_open_chat_title", lambda hwnd: "Бабушка (Мама)")
    monkeypatch.setattr(calls.time, "time", iter(range(0, 10**6, 5)).__next__)       # быстро выйти по таймауту
    calls.call_contact("позвони маме")
    assert env.clicked == [] and "чат" in env.result


@pytest.mark.parametrize("phrase", ["позвони маме по телефону", "набери маме с телефона"])
def test_phone_link_call(env, phrase):
    assert "с телефона" in calls.call_contact(phrase)
    assert env.opened == ["tel:+79001112233"] and env.clicked == [(9, "Вызов")]


def test_unknown_and_no_number(env):
    assert "добавь его в data/contacts.json" in calls.call_contact("позвони васе")
    assert "нет номера" in calls.call_contact("позвони безномера")
    assert env.opened == []


def test_not_a_call_phrase_and_no_wake(env, monkeypatch):
    assert calls.call_contact("позвони маме и скажи привет") is None
    monkeypatch.setattr(calls, "current_woke", lambda: False)
    assert calls.call_contact("позвони маме") is None and env.opened == []


@pytest.mark.parametrize("phrase", ["открой чат с мамой", "зайди в чат мамы", "открой чат мамули"])
def test_open_chat(env, phrase):
    assert "Открываю чат" in calls.open_contact_chat(phrase)
    assert env.opened == ["whatsapp://send?phone=79001112233"] and env.clicked == []


def test_phrases_route_to_our_commands():
    import core
    import commands  # noqa: F401
    for phrase, name in [("позвони маме", "call_contact"), ("набери маме в вотсап", "call_contact"),
                         ("открой чат с мамой", "open_contact_chat")]:
        assert next(core._matching(phrase))["name"] == name
