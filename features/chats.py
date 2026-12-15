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
# семья: в контактах не «папа», а имя. Номера - в data/contacts.json (features/contacts.py), по номеру чат Вотсапа точный
ALIASES = {"папа": ["valeh"]}
_JUNK = re.compile(r"https?://\S+|www\.\S+")
_KEEP = re.compile(r"[^\w\s.,!?:;+%/@№-]|_")


def say_clean(text, limit=0):
    """Текст сообщения для озвучки: без эмодзи, кавычек, скобок и ссылок."""
    t = _KEEP.sub(" ", _JUNK.sub(" ссылка ", str(text or "")))
    t = " ".join(t.split())
    if limit and len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return t


def _norm(s):
    return " ".join(re.sub(r"[\W_]+", " ", (s or "").lower().replace("ё", "е")).split())


def _score(name, form):
    n = _norm(name)
    return 3 if n == form else 2 if n.startswith(form) else 1 if form in n else 0


def _best(rows, forms, name_of):
    """Строка, чьё имя лучше всего совпало с одной из форм (точное > начало > вхождение; личный чат > группа)."""
    best, top = None, 0
    for form in forms:
        for r in rows:
            sc = _score(name_of(r), form) - (0.5 if r.get("is_group") or str(r.get("type", "")) in ("CHAT", "CHANNEL") else 0)
            if sc > top:
                best, top = r, sc
    return best if top >= 1 else None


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
        f = _norm(f)
        if f and f not in seen:
            seen.append(f)
    for f in list(seen):
        seen += [a for a in ALIASES.get(f, []) if a not in seen]
    return seen


def detect(text):
    return next((k for k, rx in _CHANNEL_RE.items() if rx.search(text)), None)


def find_chat(key, name):
    """-> (ссылка на чат для сервера, как зовут) или None."""
    from features import contacts
    forms = _forms(name)
    known = contacts.lookup(name)
    if known:
        forms += [f for f in [known[0]] + [_norm(a) for a in known[1].get("aliases", [])] if f not in forms]
    pool = []
    for form in forms:
        try:
            if key == "telegram":
                pool += [dict(r, _n=r.get("name") or form) for r in
                         json.loads(hub.call("telegram", "search_contacts", {"query": form})).get("results", [])]
            elif key == "max":
                pool += [dict(r, _n=r.get("title") or form) for r in
                         blocks(hub.call("max", "max_list_chats", {"title_contains": form, "limit": 8}))]
            else:
                break
        except (McpError, ValueError, KeyError):
            continue
        hit = _best(pool, forms, lambda r: r["_n"])
        if hit and _score(hit["_n"], forms[0]) == 3:
            break                                   # точное совпадение - дальше не ищем
    if key == "whatsapp":
        try:
            rows = json.loads(hub.call("whatsapp", "wa_list_chats", {"limit": 200})).get("chats", [])
        except (McpError, ValueError, KeyError):
            return None
        from features import contacts
        found = contacts.lookup(name)
        jid = contacts.wa_jid(found[1]) if found else None
        if jid:
            return jid, next((c["name"] for c in rows if c.get("chat_jid") == jid), found[0].capitalize())
        hit = _best(rows, forms, lambda r: r.get("name"))
        return (hit["chat_jid"], hit["name"]) if hit else None
    hit = _best(pool, forms, lambda r: r["_n"]) or (pool[0] if pool and key == "telegram" else None)
    if not hit:
        return None
    return (hit["id"], hit["_n"])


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
        rows = [(str(m.get("sender_name") or m.get("sender") or m.get("sender_id") or ""),
                 m.get("text") or ("отправил вложение" if m.get("attaches") else ""))
                for m in blocks(hub.call("max", "max_get_messages", {"chat_id": chat_ref, "count": n}))]
    return ". ".join(f"{say_clean(who) or 'Он'}: {say_clean(t, 120)}" for who, t in rows if say_clean(t))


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
    from features import contacts
    n = next((n for n in (3, 2) if len(words) > n and contacts.lookup(" ".join(words[:n]))), 1)
    who, rest = " ".join(words[:n]), words[n:]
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
    from features import contacts
    clean = _CHANNEL_RE[detect(text)].sub(" ", text) if detect(text) else text
    m = re.search(r"(?:\bот|написал[аи]?|пишет)\s+((?:\w+\s*){1,3})", clean)
    if not m:
        return None
    words = m.group(1).split()
    n = next((n for n in (3, 2) if len(words) >= n and contacts.lookup(" ".join(words[:n]))), 1)
    who = " ".join(words[:n])
    keys = [detect(text)] if detect(text) else list(NAMES)
    mark_private()
    for key in keys:
        try:
            found = find_chat(key, who)
            if not found:
                continue
            msgs = last_messages(key, found[0], 3)
        except (McpError, ValueError):
            continue
        if msgs:
            return say_clean(f"{say_clean(found[1]) or who} в {NAMES[key]}. {msgs}", 330)
    return f"Не нашёл сообщений от «{who}»."
