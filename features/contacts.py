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


_LOWER = {"по", "в", "с", "на", "и", "мама", "папа", "дедушка", "бабушка", "дядя", "тётя", "тетя", "брат", "сестра",
          "дед", "баба", "сын", "дочь", "друг", "подруга"}      # слова имени, которые не пишем с большой буквы


def _cases(word):
    """Именительные формы слова: _nominatives плюс творительный («дядей» -> дядя, «русланом» -> руслан)."""
    from features.messenger import _nominatives
    w = word.lower().replace("ё", "е")
    out = {_norm(f) for f in _nominatives(w)}
    if w.endswith(("ей", "ой", "ою", "ом", "ем")):
        st = w[:-2]
        out |= {st, st + "а", st + "я", st + "ь", st + "й"}
    return out


def match(phrase):
    """«дедушке по папе» -> (ключ, запись, как зовут по-именительному: список слов) или None.
    Каждое слово склоняется (_nominatives) и сравнивается с ключами и алиасами; при споре - самое длинное."""
    words = _norm(phrase).split()
    if not words or len(words) > 3:
        return None
    forms = [_cases(w) for w in words]
    best = None
    for key, entry in load().items():
        for name in [key] + [_norm(a) for a in entry.get("aliases", [])]:
            nw = name.split()
            if len(nw) == len(words) and all(n in f for n, f in zip(nw, forms)):
                if best is None or len(nw) > len(best[2]):
                    best = (key, entry, nw)
    return best


def lookup(phrase):
    """«маме» / «дедушке по папе» -> (ключ, запись) или None."""
    m = match(phrase)
    return (m[0], m[1]) if m else None


def say_name(phrase):
    """Как назвать в ответе: слова пользователя, имена с большой буквы («с дядей Русланом»)."""
    m = match(phrase)
    if not m:
        return phrase
    return " ".join(w if n in _LOWER or _LOWER & _cases(w) else w.capitalize()
                    for w, n in zip(phrase.split(), m[2]))


def digits(entry):
    return re.sub(r"\D", "", str(entry.get("phone") or ""))


def wa_jid(entry):
    d = digits(entry)
    return f"{d}@s.whatsapp.net" if d else None


def names(key, entry):
    """Как контакт может называться в окне WhatsApp (для проверки, что открыт тот чат)."""
    wa = (entry.get("wa_name") or "").strip()                # имя из одних знаков («.») после _norm пустое - берём как есть
    return [n for n in [key, _norm(wa) or wa] + [_norm(a) for a in entry.get("aliases", [])] if n]
