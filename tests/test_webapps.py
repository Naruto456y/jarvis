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
