"""
Личные контакты из data/contacts.json (в git не лежит): {"мама": {"phone": "+7...", "aliases": ["мамуля"], "wa_name": "Мама"}}.

Ищет по имени с падежами («маме», «мамы», «от мамы») и по алиасам. Общий для звонков (features/calls.py)
и чатов (features/chats.py): если у контакта есть номер, чат WhatsApp ищется по номеру, а не по имени.
"""
import json
import re
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "data" / "contacts.json"


def _norm(s):
    return " ".join(re.sub(r"[\W_]+", " ", (s or "").lower().replace("ё", "е")).split())


def load():
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {_norm(k): v for k, v in data.items() if isinstance(v, dict)}


def lookup(word):
    """«маме» -> ("мама", {...}) или None."""
    from features.messenger import _nominatives
    book = load()
    forms = [_norm(f) for f in _nominatives(word)]
    for key, entry in book.items():
        names = [key] + [_norm(a) for a in entry.get("aliases", [])]
        if any(f in names for f in forms):
            return key, entry
    return None


def digits(entry):
    return re.sub(r"\D", "", str(entry.get("phone") or ""))


def wa_jid(entry):
    d = digits(entry)
    return f"{d}@s.whatsapp.net" if d else None


def names(key, entry):
    """Как контакт может называться в окне WhatsApp (для проверки, что открыт тот чат)."""
    return [n for n in [key, _norm(entry.get("wa_name"))] + [_norm(a) for a in entry.get("aliases", [])] if n]
