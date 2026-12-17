"""
👻 Работа с программами в фоне: без мыши, клавиатуры и мигания окон.

«Джарвис, в фоне нажми сохранить в блокноте»
«Джарвис, в фоне введи привет в блокноте»
«Джарвис, запусти в фоне калькулятор»

Всё делает класс BgControl из help_manager (pycraft-tools) (UI Automation Invoke/Value, окно-«призрак»).
Если у элемента нет фонового действия, Джарвис так и скажет, а не полезет мышью.
"""
import os
import sys

import app_index
from core import registry
from dialog import Question
from features.click_button import ALIASES, clean_target

# 🔧 BgControl пока не на PyPI: если в установленном help_manager его нет, берём файл из папки библиотек
# (убрать после релиза pycraft-tools с BgControl)
HM_FILE = r"C:\Users\Yusuf\Programming\Python\libraries\help_manager\help_manager.py"

_hm = None


def get_hm():
    """🔌 Модуль help_manager с BgControl (один на процесс)."""
    global _hm
    if _hm is None:
        import importlib.util
        try:
            import help_manager as mod
            if not hasattr(mod, "BgControl"):
                raise ImportError
        except ImportError:
            spec = importlib.util.spec_from_file_location("help_manager_dev", HM_FILE)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["help_manager_dev"] = mod
            spec.loader.exec_module(mod)
        _hm = mod
    return _hm


def get_bg():
    """🔌 Класс BgControl."""
    return get_hm().BgControl


def _window(app):
    """🔍 hwnd окна по названию из речи; кириллицу пробуем и транслитом («хром» -> chrome)."""
    hm = get_hm()
    last = None
    for title in (app, app_index.translit(app)):
        try:
            return hm.BgControl._hwnd(title)
        except hm.BgControlError as e:
            last = e
    raise last


def press(app, button):
    """🖱️ Нажать кнопку в окне без мыши. -> текст ответа."""
    hm = get_hm()
    target = clean_target(button)
    try:
        hwnd = _window(app)
        err = None
        for variant in ALIASES.get(target, [target]):
            try:
                done = hm.BgControl.click(hwnd, variant)
                print(f"[bg_apps] нажато в окне {hwnd}: {done}")
                return f"Нажал «{variant}» в фоне"
            except hm.BgControlError as e:
                err = e
        return str(err)
    except hm.BgControlError as e:
        return str(e)


def enter(app, text):
    """⌨️ Вписать текст в поле окна без клавиатуры. -> текст ответа."""
    hm = get_hm()
    try:
        hwnd = _window(app)
        done = hm.BgControl.type_text(hwnd, text)
        print(f"[bg_apps] текст вписан в окно {hwnd}: {done}")
        return "Вписал в фоне"
    except hm.BgControlError as e:
        return str(e)


def start(app):
    """🚀 Запустить программу свёрнутой и невидимой. -> текст ответа."""
    hm = get_hm()
    hit = app_index.find(app)
    if not hit:
        return f"Не нашёл программу «{app}»"
    try:
        hwnd = hm.BgControl.launch(hit[1], hit[0], timeout=20)
        print(f"[bg_apps] запущено в фоне: {hit[0]} (окно {hwnd})")
        return f"Запустил {hit[0]} в фоне"
    except (hm.BgControlError, OSError) as e:
        return str(e)


def _after(text, words):
    """✂️ Что сказано после слов-активаторов."""
    t = text.lower()
    for w in sorted(words, key=len, reverse=True):
        if w in t:
            return t.split(w, 1)[1].strip()
    return ""


PRESS_WORDS = ["в фоне нажми", "в фоне нажать", "нажми в фоне"]
ENTER_WORDS = ["в фоне введи", "в фоне впиши", "в фоне напиши", "введи в фоне", "впиши в фоне"]
START_WORDS = ["запусти в фоне", "открой в фоне", "включи в фоне"]


@registry.command(PRESS_WORDS, "Нажать кнопку в программе в фоне, без мыши", "Система", priority=9)
def bg_press(text):
    rest = _after(text, PRESS_WORDS)
    button, sep, app = rest.rpartition(" в ")       # «сохранить в блокноте»
    if not sep or not button or not app:
        return Question("Что и в какой программе нажать? Например: в фоне нажми сохранить в блокноте")
    return press(app, button)


@registry.command(ENTER_WORDS, "Вписать текст в программу в фоне, без клавиатуры", "Система", priority=12)   # выше type_text (11): «в фоне введи» — не печать
def bg_enter(text):
    rest = _after(text, ENTER_WORDS)
    value, sep, app = rest.rpartition(" в ")
    if not sep or not value or not app:
        return Question("Что и в какой программе написать? Например: в фоне введи привет в блокноте")
    return enter(app, value)


@registry.command(START_WORDS, "Запустить программу невидимой", "Система", priority=9)
def bg_start(text):
    app = _after(text, START_WORDS)
    if not app:
        return Question("Какую программу запустить в фоне?")
    return start(app)
