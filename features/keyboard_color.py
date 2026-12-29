"""Подсветка клавиатуры ASUS TUF."""

import re
import os

import asus_tuf_keyboard

import settings
import state_manager
from core import registry


DEFAULT_COLOR = (0, 76, 255)
FALLBACK_COLORS = {
    "LISTENING": (0, 255, 170),
    "THINKING": (167, 139, 250),
    "SPEAKING": (230, 236, 255),
    "ERROR": (255, 51, 85),
}
_keyboard = None


def get_keyboard():
    global _keyboard
    if _keyboard is None:
        _keyboard = asus_tuf_keyboard.TUFKeyboard()
    return _keyboard


def set_color(r, g, b):
    return bool(get_keyboard().set_color(r, g, b))


def reset_color():
    set_color(*DEFAULT_COLOR)


def hex_to_rgb(code):
    code = code.lstrip("#").strip()
    if len(code) == 3:
        code = "".join(char * 2 for char in code)
    return tuple(int(code[index:index + 2], 16) for index in (0, 2, 4))


def state_color(state):
    if state == "IDLE":
        return DEFAULT_COLOR
    key = "reactor" if os.environ.get("JARVIS_UI", "ui_naru") == "ui" else "reactor_naru"
    config = settings.get(key) or {}
    states = config.get("states") if isinstance(config, dict) else None
    main = states.get(state, {}).get("main") if isinstance(states, dict) else None
    if isinstance(main, str):
        return hex_to_rgb(main)
    return FALLBACK_COLORS.get(state, DEFAULT_COLOR)


def apply_state(payload):
    state = payload.get("state", "IDLE")
    if state == "WAKE":
        state = "LISTENING"
    set_color(*state_color(state))


def start():
    state_manager.subscribe(apply_state)
    apply_state(state_manager.snapshot())


@registry.command(
    ["поставь цвет клавы", "поставь цвет клавиатуры", "поставь цвет подсветки",
     "сделай клаву", "сделай клавиатуру", "покрась клаву", "покрась клавиатуру",
     "клавиатура зелёной", "клавиатура зелёный", "клавиатура зелёная",
     "клавиатура на зелёный", "клавиатура на зелёную"],
    "Цвет подсветки клавиатуры", "Система", priority=12,
)
def keyboard_color(text):
    text = text.lower().replace("ё", "е")
    match = re.search(r"#([0-9a-f]{6}|[0-9a-f]{3})\b", text)
    if match:
        code = match.group(1)
        if len(code) == 3:
            code = "".join(char * 2 for char in code)
        rgb = tuple(int(code[index:index + 2], 16) for index in (0, 2, 4))
    else:
        rgb = None
        named = {
            "красн": (255, 0, 0), "зелен": (0, 255, 0), "син": (0, 0, 255),
            "бел": (255, 255, 255), "желт": (255, 255, 0), "голуб": (0, 255, 255),
            "оранж": (255, 120, 0), "фиолет": (138, 43, 226), "пурпур": (255, 0, 255),
            "розов": (255, 105, 180), "черн": (0, 0, 0), "выключ": (0, 0, 0),
            "отключ": (0, 0, 0), "погас": (0, 0, 0),
        }
        for stem, value in named.items():
            if re.search(rf"\b{stem}", text):
                rgb = value
                break

    if rgb is None:
        return "Не понял цвет. Скажи, например: красный, зелёный, синий, белый или #ff0000."
    if not set_color(*rgb):
        return "Не вышло перекрасить клавиатуру. Проверь права администратора."
    return "Готово, цвет подсветки клавиатуры изменён."
