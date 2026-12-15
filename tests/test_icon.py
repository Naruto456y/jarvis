"""Настройки маленького значка: мусор из студии не должен ломать виджет."""
import pytest


def test_icon_config_clamps_garbage(monkeypatch):
    pytest.importorskip("PyQt6")
    import settings
    from desktop import floating
    raw = {"size": 9999, "ring": "x", "glow": float("nan"), "colors": {"IDLE": "#ff00aa", "THINKING": "red"}}
    monkeypatch.setattr(settings, "get", lambda key: raw if key == "icon" else None)
    cfg = floating.icon_config()
    assert (cfg["size"], cfg["ring"], cfg["glow"]) == (160, 3, 1)
    assert cfg["colors"] == {"IDLE": "#ff00aa"}


def test_wake_looks_like_listening(monkeypatch):
    pytest.importorskip("PyQt6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QApplication
    from desktop import floating
    import state_manager
    import settings
    global _app                      # без ссылки Qt умрёт вместе с тестом и уронит весь прогон
    _app = QApplication.instance() or QApplication([])
    w = floating.FloatingReactor()
    # не оставлять виджет подписанным: другие тесты меняют настройки и состояние
    state_manager.unsubscribe(w._on_state)
    settings.unsubscribe(w._on_setting)
    w._apply_state("WAKE")
    assert w.state == "LISTENING"
    w.deleteLater()
