"""
Мессенджеры через MCP (brain/mcp_client.py): «прочитай последнее от мамы», «напиши маме в вотсап ...»,
«что нового в максе». Серверы: telegram, whatsapp, max (mcp_servers.json).

Чтение - сразу (личное: только со словом «Джарвис», в журнал без содержимого). Отправка - только точной
фразой (risky) и после вопроса «да/нет» с настоящим текстом. Звонков у этих MCP-серверов нет: честно говорим.
"""

import json
import re

from brain.mcp_client import hub, McpError
from core import registry, current_woke, mark_private
from dialog import Question, confirm

NAMES = {"telegram": "Телеграм", "whatsapp": "Вотсап", "max": "Макс"}
_CHANNELS = {
    "telegram": r"телеграмм?\w*|телег\w+|telegram",
    "whatsapp": r"вот?сап\w*|ват?сап\w*|вацап\w*|whatsapp",
    "max": r"макс\w*|max",
}
_CHANNEL_RE = {k: re.compile(r"(?:\b(?:в|через|по)\s+)(?:мессенджер\w*\s+)?(?:" + v + r")\b") for k, v in _CHANNELS.items()}
_VERB = r"^(?:напиши|отправь|скинь|передай|скажи|сообщи|черкни|отпиши|позвони|набери)\s+"
_FILLER = {"что", "сообщение", "-", "мол", "пожалуйста", "ему", "ей"}


def blocks(text):
    """MCP отдаёт список как несколько JSON-блоков подряд: собираем в список объектов."""
    dec, i, out = json.JSONDecoder(), 0, []
    text = text or ""
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return out
        try:
            obj, i = dec.raw_decode(text, i)
        except ValueError:
            return out
        out.extend(obj if isinstance(obj, list) else [obj])


def _forms(name):
    from features.messenger import _nominatives
    seen = []
    for f in _nominatives(name):
        if f and f not in seen:
            seen.append(f)
    return seen


def detect(text):
    return next((k for k, rx in _CHANNEL_RE.items() if rx.search(text)), None)


def find_chat(key, name):
    """-> (ссылка на чат для сервера, как зовут) или None."""
    for form in _forms(name):
        try:
            if key == "telegram":
                res = json.loads(hub.call("telegram", "search_contacts", {"query": form})).get("results", [])
                if res:
                    return res[0]["id"], res[0].get("name") or form
            elif key == "whatsapp":
                data = json.loads(hub.call("whatsapp", "wa_list_chats", {"limit": 200}))
                for c in data.get("chats", []):
                    if form in (c.get("name") or "").lower():
                        return c["chat_jid"], c["name"]
            else:
                res = blocks(hub.call("max", "max_list_chats", {"title_contains": form, "limit": 5}))
                if res:
                    return res[0]["id"], res[0].get("title") or form
        except (McpError, ValueError, KeyError):
            continue
    return None


def last_messages(key, chat_ref, n=3):
    """Последние сообщения чата строкой «кто: текст», старые сверху."""
    if key == "telegram":
        rows = json.loads(hub.call("telegram", "get_history", {"chat_id": chat_ref, "limit": n})).get("results", [])
        rows = [(r.get("sender", ""), r.get("text", "")) for r in rows]
    elif key == "whatsapp":
        data = json.loads(hub.call("whatsapp", "wa_get_messages", {"chat": chat_ref, "limit": n}))
        rows = [("я" if m.get("from_me") else (m.get("sender_name") or ""), m.get("text") or "")
                for m in data.get("messages", [])]
    else:
        rows = [(str(m.get("sender_name") or m.get("sender") or m.get("sender_id") or ""), m.get("text", ""))
                for m in blocks(hub.call("max", "max_get_messages", {"chat_id": chat_ref, "count": n}))]
    return "\n".join(f"{who}: {' '.join(str(t).split())[:300]}" for who, t in rows if t)


def send_text(key, chat_ref, text):
    if key == "telegram":
        hub.call("telegram", "send_message", {"chat_id": chat_ref, "message": text})
    elif key == "whatsapp":
        hub.call("whatsapp", "wa_send", {"to": chat_ref, "text": text})
    else:
        hub.call("max", "max_send_message", {"chat_id": chat_ref, "text": text, "confirm": True})
    return f"Отправил в {NAMES[key]}."


def parse(text, key):
    """-> (получатель, сообщение) или None."""
    t = " ".join(_CHANNEL_RE[key].sub(" ", text.lower(), count=1).split())
    t = re.sub(_VERB, "", t)
    words = t.replace(",", " ").replace(":", " ").split()
    if len(words) < 2:
        return None
    who, rest = words[0], words[1:]
    while rest and rest[0] in _FILLER:
        rest.pop(0)
    return (who, " ".join(rest)) if rest else None


def _phrases():
    # Телеграм здесь не ловим: «напиши маме в телеграм» остаётся у messenger.send_message (бот)
    return ["в вотсап", "в вотсапе", "в ватсап", "в ватсапе", "в вацап", "в вацапе", "в whatsapp", "в макс", "в максе",
            "через вотсап", "через макс", "в мессенджер макс", "в мессенджере макс"]


@registry.command(_phrases(), "Написать в мессенджер или позвонить (с подтверждением)", "Связь",
                  priority=13, risky=True)
def chat_message(text):
    key = detect(text)
    verb = re.search(r"\b(напиши|отправь|скинь|передай|скажи|сообщи|черкни|отпиши|позвони|набери)\b", text)
    if not key or not verb:
        return None
    if verb.group(1) in ("позвони", "набери"):
        return f"Звонить через {NAMES[key]} я не умею: у сервера нет звонков."
    parsed = parse(text, key)
    if parsed is None:
        return Question(f"Кому и что написать в {NAMES[key]}?")
    who, message = parsed
    if key == "telegram":
        from features import messenger
        if messenger.resolve(who):
            return None                      # знакомый боту человек: старый путь
    if not current_woke():
        return None
    mark_private()
    try:
        found = find_chat(key, who)
    except McpError as e:
        return f"Не получилось: {e}"
    if not found:
        return f"Не нашёл «{who}» в {NAMES[key]}."
    ref, title = found
    message = message[0].upper() + message[1:]
    return confirm(f"Отправить {title} в {NAMES[key]}: «{message[:160]}»?", lambda: _send_safe(key, ref, message))


def _send_safe(key, ref, message):
    try:
        return send_text(key, ref, message)
    except McpError as e:
        return f"Не удалось отправить: {e}"


@registry.command(["прочитай последнее от", "прочитай последнее сообщение от", "последнее сообщение от",
                   "что написал", "что написала", "что мне написал", "что мне написала",
                   "прочитай сообщение от", "прочитай сообщения от"],
                  "Последние сообщения от человека", "Сообщения", priority=14)
def chat_last(text):
    if not current_woke():
        return None
    m = re.search(r"(?:\bот|написал[аи]?|пишет)\s+(\w+)", text)
    if not m:
        return None
    who = m.group(1)
    keys = [detect(text)] if detect(text) else list(NAMES)
    mark_private()
    for key in keys:
        try:
            found = find_chat(key, who)
            if not found:
                continue
            msgs = last_messages(key, found[1] if key == "whatsapp" else found[0], 3)
        except (McpError, ValueError):
            continue
        if msgs:
            return f"{found[1]} в {NAMES[key]}:\n{msgs}"
    return f"Не нашёл сообщений от «{who}»."
