"""
Персонализация по времени (волна 5): утром «Доброе утро», вечером «Добрый вечер».
"""

import random
import re
from datetime import datetime

from config import ASSISTANT

_GREET = {               # одна фраза, без «как дела» и «пора спать»
    "morning": ["Доброе утро!"],
    "day":     ["Добрый день!", "Привет!"],
    "evening": ["Добрый вечер!"],
    "night":   ["Доброй ночи!"],
}


def part_of_day(now: datetime) -> str:
    h = now.hour
    if 5 <= h < 12:
        return "morning"
    if 12 <= h < 18:
        return "day"
    if 18 <= h < 23:
        return "evening"
    return "night"


def greeting(now: "datetime | None" = None) -> str:
    return random.choice(_GREET[part_of_day(now or datetime.now())])


def startup_phrase(now: "datetime | None" = None) -> str:
    if ASSISTANT != "kesha":
        return "Здравствуйте, сэр, я готов к работе."
    return f"{greeting(now)} Готов к работе."


# Весь код и тексты написаны на «Джарвис». В режиме Кеши имя подменяется по пути к пользователю.
_FORMS = {"ом": "ей", "е": "е", "у": "е", "а": "и", "": "а"}   # shortcut: «Джарвиса» всегда как родительный
_NAME_RE = re.compile(r"Джарвис(ом|е|у|а)?")


def name_for(text):
    """Текст для пользователя с именем выбранного ассистента (ASSISTANT в main.py)."""
    if ASSISTANT != "kesha" or type(text) is not str:       # Question (dialog) и прочее не трогаем
        return text
    return _NAME_RE.sub(lambda m: "Кеш" + _FORMS[m.group(1) or ""], text)
