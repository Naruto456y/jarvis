"""
«Что нового»: почта, Телеграм, Вотсап, Макс (через MCP, brain/mcp_client.py).

    «что нового на почте», «непрочитанные в телеграме», «что пишут в вотсапе», «что нового»

Инструменты зовёт код и сам собирает короткую фразу для озвучки (без JSON и эмодзи, до ~300 знаков).
Ответ личный: не уходит в GigaChat, в журнал пишется без содержимого.
"""

import json
import re
from email.utils import parseaddr

from brain.mcp_client import hub, McpError, McpUnavailable, McpAuthRequired
from core import registry, current_woke, mark_private
from features.chats import blocks, say_clean

CAP = 300


def _n(n, one, few, many):
    n = abs(int(n))
    return one if n % 10 == 1 and n % 100 != 11 else few if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else many


def _sender(raw):
    name, addr = parseaddr(str(raw or ""))
    name = say_clean(name, 30)
    return name or say_clean(addr.split("@")[0], 30) or "неизвестного"


def _fit(head, items, cap=CAP, sep=", ", tail="."):
    """Голова и столько пунктов списка, сколько влезет в cap."""
    items = list(items)
    while items and len(head + sep.join(items) + tail) > cap:
        items.pop()
    return head + sep.join(items) + tail if items else head.rstrip(": ") + "."


def _mail(top=3):
    data = json.loads(hub.call("mailru", "unread_summary", {"limit": top}))
    total = int(data.get("unread_total") or 0)
    if not total:
        return "На почте непрочитанных нет."
    rows = [f"от {_sender(m.get('from'))}: {say_clean(m.get('subject'), 45) or 'без темы'}"
            for m in data.get("latest", [])[:top]]
    return _fit(f"На почте {total} {_n(total, 'непрочитанное', 'непрочитанных', 'непрочитанных')}. Последние: ",
                rows, sep="; ")


def _chat_rows(label, rows, top):
    rows = sorted((r for r in rows if r["unread"]), key=lambda r: -r["unread"])
    if not rows:
        return f"{label}: непрочитанных нет."
    items = [f"{say_clean(r['name'], 25) or 'без имени'} {r['unread']}" for r in rows[:top]]
    return _fit(f"{label}: непрочитанное в {len(rows)} {_n(len(rows), 'чате', 'чатах', 'чатах')}. ", items)


def _telegram(top=3):
    try:
        rows = json.loads(hub.call("telegram", "list_chats", {"unread_only": True, "limit": 60})).get("results", [])
    except ValueError:                      # сервер пишет «No chats found...» простым текстом
        rows = []
    rows = [{"name": r.get("title") or r.get("name"), "unread": int(r.get("unread") or 0)}
            for r in rows if not r.get("muted") and not r.get("archived")]
    return _chat_rows("В Телеграме", rows, top)


def _whatsapp(top=3):
    total = int(json.loads(hub.call("whatsapp", "wa_unread", {})).get("unread") or 0)
    if not total:
        return "В Вотсапе непрочитанных нет."
    rows = json.loads(hub.call("whatsapp", "wa_list_chats", {"limit": 100})).get("chats", [])
    rows = sorted((r for r in rows if r.get("unread") and not r.get("archived")),
                  key=lambda r: (bool(r.get("is_group")), -r["unread"]))
    head = f"В Вотсапе {total} {_n(total, 'непрочитанное', 'непрочитанных', 'непрочитанных')}"
    items = [f"{say_clean(r.get('name'), 25) or 'без имени'} {r['unread']}" for r in rows[:top]]
    return _fit(head + ". Больше всего: ", items) if items else head + "."


def _max(top=3):
    rows = blocks(hub.call("max", "max_list_chats", {"unread_only": True, "limit": 30}))
    return _chat_rows("В Максе", [{"name": r.get("title"), "unread": int(r.get("unread") or 0)}
                                  for r in rows if isinstance(r, dict)], top)


def _fail(label, e):
    if isinstance(e, (McpUnavailable, McpAuthRequired)):
        return say_clean(f"{label}: {e}", 160)
    if isinstance(e, McpError):
        return f"{label}: сервер не ответил вовремя." if "вовремя" in str(e) else f"{label} сейчас недоступен."
    return f"{label}: не разобрал ответ сервера."


def _digest(parts, top=3, cap=CAP):
    if not current_woke():                 # без «Джарвис» личное вслух не читаем
        return None
    mark_private()
    out = []
    for fn, label in parts:
        try:
            out.append(fn(top))
        except (McpError, ValueError, KeyError, TypeError, AttributeError) as e:
            out.append(_fail(label, e))
    return " ".join(out)[:cap].rsplit(" ", 1)[0] if len(" ".join(out)) > cap else " ".join(out)


_MAIL = (_mail, "Почта")
_TG = (_telegram, "Телеграм")
_WA = (_whatsapp, "Вотсап")
_MAX = (_max, "Макс")


@registry.command(["что нового на почте", "что нового в почте", "что на почте", "новые письма",
                   "непрочитанные письма", "что пришло на почту", "есть новые письма",
                   "непрочитанные на почте"],
                  "Что нового на почте", "Почта", priority=15)
def news_mail(text):
    return _digest([_MAIL])


@registry.command(["непрочитанные в телеграме", "непрочитанные в телеграм", "что нового в телеграме",
                   "что в телеграме", "что пишут в телеграме", "новые сообщения в телеграме",
                   "что нового в телеграм", "непрочитанные в телеге", "что пишут в телеге"],
                  "Непрочитанные в Телеграме", "Сообщения", priority=15)
def news_telegram(text):
    return _digest([_TG])


@registry.command(["что пишут в вотсапе", "что пишут в ватсапе", "что нового в вотсапе",
                   "что нового в ватсапе", "непрочитанные в вотсапе", "непрочитанные в ватсапе",
                   "новые сообщения в вотсапе", "новые сообщения в ватсапе", "что пишут в вотсап",
                   "что пишут в ватсап", "что нового в вацапе", "что пишут в вацапе"],
                  "Что пишут в Вотсапе", "Сообщения", priority=15)
def news_whatsapp(text):
    return _digest([_WA])


@registry.command(["что нового в максе", "что нового в макс", "непрочитанные в максе", "непрочитанные в макс",
                   "что пишут в максе", "что в максе", "новые сообщения в максе"],
                  "Непрочитанные в Максе", "Сообщения", priority=15)
def news_max(text):
    return _digest([_MAX])


@registry.command(["что нового"], "Что нового: почта и мессенджеры сразу", "Сообщения", priority=14)
def news_all(text):
    # только сама фраза: «что нового в мире» - вопрос для нейросети с поиском
    if not re.fullmatch(r"(?:ну\s+)?(?:и\s+)?что\s+(?:у\s+меня\s+)?нового(?:\s+у\s+меня)?[\s?.!]*", text.strip()):
        return None
    return _digest([_MAIL, _TG, _WA, _MAX], top=1, cap=480)
