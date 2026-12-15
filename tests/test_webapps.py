"""Браузер, веб-приложения Max/TickTick, обзор окон: без реальных окон и процессов."""
import commands
import core


def _names(text):
    return [c["name"] for c in core._matching(text)]


def test_webapp_aumid():
    assert commands._aumid_is_webapp("Yandex._crx_pihfmmchfeaiahfoijakpppkkoafkbnp")
    assert not commands._aumid_is_webapp("Yandex")
    assert not commands._aumid_is_webapp("")
    assert not commands._aumid_is_webapp(None)


def test_open_browser_launches_plain_window_when_only_webapps(monkeypatch):
    calls = []
    monkeypatch.setattr(commands, "_focus_existing_browser", lambda *a: False)
    monkeypatch.setattr(commands.subprocess, "Popen", lambda cmd, *a, **k: calls.append(cmd))
    monkeypatch.setattr(commands.os.path, "exists", lambda p: True)
    assert commands.open_browser("открой браузер") == "Браузер открыт"
    assert calls and calls[0][-1] == "--new-window"


def test_open_webapp_uses_app_id_then_fallback(monkeypatch):
    calls = []
    monkeypatch.setattr(commands, "_focus_existing_browser", lambda *a: False)
    monkeypatch.setattr(commands.subprocess, "Popen", lambda cmd, *a, **k: calls.append(cmd))
    monkeypatch.setattr(commands, "_webapp_id", lambda name: "abc")
    commands.open_max("открой макс")
    assert "--app-id=abc" in calls[-1]
    monkeypatch.setattr(commands, "_webapp_id", lambda name: None)
    commands.open_ticktick("открой тиктик")
    assert "--app=https://ticktick.com/webapp" in calls[-1]


def test_open_webapp_focuses_existing(monkeypatch):
    monkeypatch.setattr(commands, "_webapp_id", lambda name: "abc")
    monkeypatch.setattr(commands, "_focus_existing_browser", lambda app_id=None: app_id == "abc")
    monkeypatch.setattr(commands.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(AssertionError))
    assert commands.open_max("открой макс") == "Max открыт"


def test_phrases_routing():
    for t in ["открой макс", "открой мессенджер макс", "запусти мах"]:
        assert _names(t)[0] == "open_max", t
    for t in ["открой тиктик", "открой тик ток задачи", "открой тик так", "открой ticktick"]:
        assert _names(t)[0] == "open_ticktick", t
    assert _names("открой тикток") == ["open_app"]          # TikTok - сайт, не TickTick
    for t in ["обзор окон", "покажи все окна", "все окна", "переключение окон", "покажи окна"]:
        assert _names(t)[0] == "task_view", t


def test_task_view_sends_win_tab(monkeypatch):
    sent = []
    monkeypatch.setattr(commands.keyboard, "send", lambda k: sent.append(k))
    assert commands.task_view("обзор окон")
    assert sent == ["win+tab"]
    assert commands.task_view("закрой все окна") is None
