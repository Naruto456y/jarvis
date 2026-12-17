"""Звонки и чаты по номеру: os.startfile и BgControl подменены, настоящих звонков и окон нет."""
import json

import pytest

from features import calls, contacts


class FakeGui:
    def __init__(self, log):
        self.log = log

    def GetForegroundWindow(self):
        return 42

    def IsWindow(self, h):
        return True

    def SetForegroundWindow(self, h):
        self.log.append(("focus", h))


class FakeBg:
    def __init__(self):
        self.clicked, self.log, self.wa_running = [], [], True
        self.gui = FakeGui(self.log)

    def _deps(self):
        return None, None, self.gui

    def windows(self):
        wins = [{"hwnd": 5, "title": "(1) WhatsApp"}, {"hwnd": 9, "title": "Связь с телефоном"}]
        return wins + ([{"hwnd": 7, "title": "WhatsApp"}] if self.wa_running else [])

    def ghost(self, hwnd):
        self.log.append(("ghost", hwnd))

    def release(self, hwnd, minimize=False):
        self.log.append(("release", hwnd, minimize))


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
    monkeypatch.setattr(calls.os, "startfile", lambda u: (opened.append(u), bg.log.append(("startfile",))), raising=False)
    monkeypatch.setattr(calls, "_press", lambda hwnd, name, dry_run=False: (bg.log.append(("press", dry_run)),
                                                                              None if dry_run else bg.clicked.append((hwnd, name))))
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


# ---------- порядок действий, призрак, шапка ----------
def _events(env):
    return [e[0] if e[0] != "release" else ("release", e[1], e[2]) for e in env.log]


def test_order_ghost_link_check_invoke_focus_release(env):
    assert calls._wa_call("мама", contacts.lookup("маме")[1]) is None
    assert _events(env) == ["ghost", "startfile", "press", "focus", ("release", 7, True)]
    assert env.clicked == [(7, "Аудиозвонок")]
    assert ("focus", 42) in env.log                      # вернули фокус прежнему окну


def test_dry_run_presses_nothing_but_restores(env):
    assert calls._wa_call("мама", contacts.lookup("маме")[1], dry_run=True) is None
    assert env.clicked == [] and ("press", True) in env.log
    assert _events(env)[-2:] == ["focus", ("release", 7, True)]


def test_not_running_ghosts_right_after_launch(env):
    env.wa_running = False
    state = {}
    real = env.windows
    env.windows = lambda: real() + ([{"hwnd": 7, "title": "WhatsApp"}] if "started" in state else [])
    calls.os.startfile = lambda u: (state.setdefault("started", 1), env.opened.append(u), env.log.append(("startfile",)))
    assert calls._wa_call("мама", contacts.lookup("маме")[1]) is None
    assert _events(env)[:2] == ["startfile", "ghost"] and _events(env)[-1] == ("release", 7, True)


def test_ghost_released_on_error(env, monkeypatch):
    monkeypatch.setattr(calls, "_open_chat_title", lambda h: (_ for _ in ()).throw(RuntimeError("uia")))
    with pytest.raises(RuntimeError):
        calls._wa_call("мама", contacts.lookup("маме")[1])
    assert _events(env)[-1] == ("release", 7, True) and ("focus", 42) in env.log


def test_press_failure_is_reason_and_ghost_released(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("нет кнопки")
    monkeypatch.setattr(calls, "_press", boom)
    assert "не нашёл кнопку" in calls._wa_call("мама", contacts.lookup("маме")[1])
    assert _events(env)[-1] == ("release", 7, True)


def test_unreadable_header_does_not_call_blind(env, monkeypatch):
    monkeypatch.setattr(calls, "_open_chat_title", lambda h: "")
    monkeypatch.setattr(calls.time, "time", iter(range(0, 10**6, 5)).__next__)
    assert "шапка" in calls._wa_call("мама", contacts.lookup("маме")[1])
    assert env.clicked == [] and _events(env)[-1] == ("release", 7, True)


def test_header_found_by_prefix_deep_in_tree(monkeypatch):
    class El:
        def __init__(self, name, kind="ButtonControl"):
            self.Name, self.ControlTypeName = name, kind

    class Auto:
        def UIAutomationInitializerInThread(self):
            import contextlib
            return contextlib.nullcontext()

        def ControlFromHandle(self, h):
            return "root"

        def WalkControl(self, root, maxDepth=0):
            assert maxDepth >= 20                         # WinUI: шапка глубоко
            yield El("Аудиозвонок"), 3
            yield El("Данные контакта", "TextControl"), 9
            yield El("Данные контакта Бабушка (Папа)"), 19

    bg = type("B", (), {"_deps": staticmethod(lambda: (Auto(), None, None))})
    monkeypatch.setattr(calls, "_bg", lambda: bg)
    assert calls._open_chat_title(1) == "Бабушка (Папа)"
    assert contacts._norm(calls._open_chat_title(1)) == "бабушка папа"


def test_punctuation_only_wa_name_still_matches(env, monkeypatch):
    """Контакт, записанный в WhatsApp как «.» (репетитор), не должен терять звонок из-за пустого имени после _norm."""
    monkeypatch.setattr(contacts, "load", lambda: {"сюзанна": {"phone": "+79000000009", "wa_name": "."}})
    monkeypatch.setattr(calls, "_open_chat_title", lambda hwnd: ".")
    assert "Звоню" in calls.call_contact("позвони сюзанне")
    assert env.result is None and env.clicked == [(7, "Аудиозвонок")]
