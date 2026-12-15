"""
Звонки и чаты по номеру из data/contacts.json (features/contacts.py), всё в фоне через BgControl.

    «позвони маме», «набери маме», «позвони маме в вотсап»  -> звонок в WhatsApp, без вопроса
    «позвони маме по телефону», «... с телефона»            -> обычный звонок через «Связь с телефоном»
    «открой чат с мамой», «зайди в чат мамы»                -> открыть чат WhatsApp (окно показывается)

WhatsApp Desktop: whatsapp://send?phone=<номер> открывает чат, потом кнопка «Аудиозвонок» нажимается через
UI Automation (Invoke), без мыши. Перед нажатием проверяем, что открыт именно этот чат (иначе позвонили бы не тому).
Протокол сам выводит окно WhatsApp вперёд: это делает Windows при запуске ссылки, не BgControl.
"""
import os
import re
import threading
import time

from core import registry, current_woke
from features import contacts

WA_CALL_BUTTON = "Аудиозвонок"
WA_HEADER = "Данные контакта"                       # кнопка в шапке открытого чата: «Данные контакта Мама»
PHONE_BUTTONS = ("Вызов", "Позвонить", "Call", "Набрать")
PHONE_WINDOW = "Связь с телефоном"

_VERB = r"(?:позвони|набери|позвонить)"
# имя - до 3 слов; хвост «по телефону / с телефона / в вотсап» отделяется только в самом конце («по папе» - часть имени)
_CALL = re.compile(rf"^(?:ну\s+)?{_VERB}\s+(?:на\s+номер\s+)?(\w+(?:\s+\w+){{0,2}}?)(?:\s+(в\s+вот?сап\w*|в\s+ват?сап\w*|в\s+вацап\w*|по\s+телефону|с\s+телефона))?[\s.!]*$")
_CHAT = re.compile(r"^(?:открой|покажи|зайди\s+в|открыть)\s+чат\s+(с\s+)?(\w+(?:\s+\w+){0,2}?)(?:\s+в\s+(?:вот?сап\w*|ват?сап\w*|вацап\w*))?[\s.!]*$")


def _bg():
    from features import bg_apps
    return bg_apps.get_bg()


def _find_window(title, timeout, exact=True):
    """hwnd окна по заголовку (точному: у «(1) WhatsApp» в браузере тот же корень) или None."""
    bg = _bg()
    end = time.time() + timeout
    while True:
        for w in bg.windows():
            t = w["title"].strip().lower()
            if (t == title.lower()) if exact else (title.lower() in t):
                return w["hwnd"]
        if time.time() >= end:
            return None
        time.sleep(0.4)


def _open_chat_title(hwnd):
    """Имя в шапке открытого чата WhatsApp (из «Данные контакта X») или ''."""
    bg = _bg()
    auto = bg._deps()[0]
    with auto.UIAutomationInitializerInThread():
        el = bg._search(auto.ControlFromHandle(hwnd), WA_HEADER)
        return (el.Name or "").replace(WA_HEADER, "").strip() if el else ""


def _wa_call(key, entry, timeout=12):
    """-> None, если позвонили, иначе причина (для голоса)."""
    bg = _bg()
    os.startfile(f"whatsapp://send?phone={contacts.digits(entry)}")
    hwnd = _find_window("WhatsApp", timeout)
    if hwnd is None:
        return "не открылся WhatsApp"
    want = contacts.names(key, entry)
    end = time.time() + timeout
    while time.time() < end:                              # чат открывается не сразу
        shown = contacts._norm(_open_chat_title(hwnd))
        if shown and shown in want:
            try:
                bg.click(hwnd, WA_CALL_BUTTON)
                return None
            except Exception as e:
                return f"не нашёл кнопку звонка ({type(e).__name__})"
        time.sleep(0.6)
    return "не открылся нужный чат"


def _phone_call(entry, timeout=12):
    bg = _bg()
    os.startfile(f"tel:+{contacts.digits(entry)}")
    hwnd = _find_window(PHONE_WINDOW, timeout, exact=False)
    if hwnd is None:
        return "не открылась «Связь с телефоном»"
    end = time.time() + timeout
    while time.time() < end:
        for name in PHONE_BUTTONS:
            try:
                bg.click(hwnd, name, "ButtonControl")
                return None
            except Exception:
                pass
        time.sleep(0.6)
    return "не нашёл кнопку вызова"


def _open_chat(entry):
    os.startfile(f"whatsapp://send?phone={contacts.digits(entry)}")


def _async(fn, *args):
    def run():
        try:
            why = fn(*args)
        except Exception as e:
            why = f"{type(e).__name__}"
        if why:
            print(f"[calls] {why}")
            from voice import say
            say(f"Не получилось: {why}.")
    threading.Thread(target=run, daemon=True, name="call").start()


def _who(word):
    """-> (ключ, запись, None) или (None, None, фраза-ответ)."""
    found = contacts.lookup(word)
    if not found:
        return None, None, f"Не знаю номер {word}, добавь его в data/contacts.json."
    if not contacts.digits(found[1]):
        return None, None, f"У контакта {found[0]} нет номера, добавь его в data/contacts.json."
    return found[0], found[1], None


@registry.command(["позвони", "набери", "позвонить"], "Позвонить контакту из data/contacts.json (без вопроса)",
                  "Связь", priority=20, risky=True)
def call_contact(text):
    m = _CALL.match(" ".join(text.lower().split()))
    if not m or not current_woke():
        return None
    said = contacts.say_name(m.group(1))
    key, entry, err = _who(m.group(1))
    if err:
        return err
    if m.group(2) and ("телефон" in m.group(2)):
        _async(_phone_call, entry)
        return f"Звоню {said} с телефона."
    _async(_wa_call, key, entry)
    return f"Звоню {said} в Вотсап."


@registry.command(["открой чат", "покажи чат", "зайди в чат", "открыть чат"], "Открыть чат WhatsApp с контактом",
                  "Связь", priority=20)
def open_contact_chat(text):
    m = _CHAT.match(" ".join(text.lower().split()))
    if not m or not current_woke():
        return None
    key, entry, err = _who(m.group(2))
    if err:
        return err
    _open_chat(entry)
    return f"Открываю чат {m.group(1) or ''}{contacts.say_name(m.group(2))}."
