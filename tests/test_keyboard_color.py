"""Подсветка клавиатуры ASUS TUF."""

import pytest

import settings
import state_manager
from core import handle_command
from features import keyboard_color as kc


class FakeKeyboard:
    def __init__(self):
        self.colors = []

    def set_color(self, r, g, b, **kwargs):
        self.colors.append((r, g, b))
        return True


@pytest.fixture
def fake_kb(monkeypatch):
    keyboard = FakeKeyboard()
    monkeypatch.setattr(kc, "_keyboard", keyboard)
    return keyboard


def test_direct_named_color(fake_kb):
    assert "изменён" in handle_command("поставь цвет клавы на красный", ai=False)
    assert fake_kb.colors[-1] == (255, 0, 0)


def test_direct_hex_color(fake_kb):
    assert "изменён" in handle_command("поставь цвет клавы на #336699", ai=False)
    assert fake_kb.colors[-1] == (0x33, 0x66, 0x99)


def test_short_green_keyboard_command(fake_kb):
    assert "изменён" in handle_command("клавиатура зелёной", ai=False)
    assert fake_kb.colors[-1] == (0, 255, 0)


def test_reset_color(fake_kb):
    kc.reset_color()
    assert fake_kb.colors[-1] == (0, 76, 255)


def test_reactor_state_sets_rgb(fake_kb):
    settings.set("reactor_naru", {"states": {"LISTENING": {"main": "#112233"}}})
    kc.apply_state({"state": "LISTENING"})
    assert fake_kb.colors[-1] == (0x11, 0x22, 0x33)


def test_thinking_and_speaking_use_their_own_rgb(fake_kb):
    settings.set("reactor_naru", {"states": {
        "THINKING": {"main": "#a78bfa"},
        "SPEAKING": {"main": "#e6ecff"},
    }})
    kc.apply_state({"state": "THINKING"})
    assert fake_kb.colors[-1] == (0xa7, 0x8b, 0xfa)
    kc.apply_state({"state": "SPEAKING"})
    assert fake_kb.colors[-1] == (0xe6, 0xec, 0xff)


def test_idle_state_uses_reset_rgb(fake_kb):
    settings.set("reactor_naru", {"states": {"IDLE": {"main": "#4361ee"}}})
    kc.apply_state({"state": "IDLE"})
    assert fake_kb.colors[-1] == (0, 76, 255)


def test_state_subscription(fake_kb):
    settings.set("reactor_naru", {"states": {"LISTENING": {"main": "#112233"}}})
    kc.start()
    state_manager.set_state(state_manager.State.LISTENING)
    assert fake_kb.colors[-1] == (0x11, 0x22, 0x33)


def test_direct_color_without_color(fake_kb):
    answer = handle_command("сделай клаву", ai=False)
    assert "Не понял цвет" in answer
    assert fake_kb.colors == []
