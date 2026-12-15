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
                             "безномера": {},
                             "дедушка по папе": {"phone": "+79000000002"},
                             "дедушка по маме": {"phone": "+79000000003", "aliases": ["дед по маме"]},
                             "бабушка": {"phone": "+79000000004", "aliases": ["бабушка по маме"]},
                             "дядя руслан": {"phone": "+79000000005"},
                             "джоскун эми": {"phone": "+79000000006"},
                             "юсуф гусейнов": {"phone": "+79000000007"},
                             "дарья дмитриевна": {"phone": "+79000000008"}}), encoding="utf-8")
    monkeypatch.setattr(contacts, "PATH", f)
    bg, opened = FakeBg(), []
    titles = {"79000000002": "Дедушка по папе", "79000000003": "дедушка по маме", "79000000004": "Бабушка 🌸",
              "79000000005": "Дядя Руслан", "79000000006": "Джоскун Эми", "79000000007": "Юсуф Гусейнов",
              "79000000008": "Дарья Дмитриевна"}
    monkeypatch.setattr(calls, "_bg", lambda: bg)
    monkeypatch.setattr(calls.os, "startfile", opened.append, raising=False)
    monkeypatch.setattr(calls, "current_woke", lambda: True)
    monkeypatch.setattr(calls, "_open_chat_title", lambda hwnd: titles.get(opened[-1].rsplit("=", 1)[-1], "Мама 💝"))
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


@pytest.mark.parametrize("phrase,phone,reply", [
    ("позвони дедушке по папе", "79000000002", "Звоню дедушке по папе в Вотсап"),
    ("позвони дедушке по маме", "79000000003", "Звоню дедушке по маме в Вотсап"),
    ("позвони деду по маме в вотсап", "79000000003", "Звоню деду по маме в Вотсап"),
    ("набери бабушке по маме", "79000000004", "Звоню бабушке по маме в Вотсап"),
    ("позвони дяде руслану", "79000000005", "Звоню дяде Руслану в Вотсап"),
    ("позвони джоскун эми", "79000000006", "Звоню Джоскун Эми в Вотсап"),
    ("позвони юсуфу гусейнову", "79000000007", "Звоню Юсуфу Гусейнову в Вотсап"),
    ("позвони дарье дмитриевне", "79000000008", "Звоню Дарье Дмитриевне в Вотсап"),
])
def test_multiword_names_wa(env, phrase, phone, reply):
    assert calls.call_contact(phrase) == reply + "."
    assert env.opened == [f"whatsapp://send?phone={phone}"]


def test_multiword_tail_is_not_confused_with_name(env):
    assert calls.call_contact("позвони дедушке по папе по телефону") == "Звоню дедушке по папе с телефона."
    assert env.opened == ["tel:+79000000002"]
    assert calls.call_contact("позвони дедушке по маме с телефона") == "Звоню дедушке по маме с телефона."
    assert env.opened[-1] == "tel:+79000000003"


@pytest.mark.parametrize("phrase,phone,reply", [
    ("открой чат с дядей русланом", "79000000005", "Открываю чат с дядей Русланом."),
    ("зайди в чат дедушки по папе", "79000000002", "Открываю чат дедушки по папе."),
    ("открой чат с мамой", "79001112233", "Открываю чат с мамой."),
])
def test_multiword_open_chat(env, phrase, phone, reply):
    assert calls.open_contact_chat(phrase) == reply
    assert env.opened == [f"whatsapp://send?phone={phone}"]


def test_four_words_is_not_a_name(env):
    assert calls.call_contact("позвони дедушке по папе пожалуйста срочно") is None
