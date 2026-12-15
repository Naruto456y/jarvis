"""
Заметки и список дел (волна 4): data/notes.json.

    «Джарвис, запиши: купить молоко»          -> заметка
    «добавь в список дел помыть посуду»    -> задача
    «мои заметки», «список дел»
    «выполнил задачу 2», «удали заметку 1», «очисти список дел»
"""

import json
import os
import re
import threading
import uuid
from datetime import datetime

import dialog
import session
from config import NOTES_FILE
from core import registry, current_source
from dialog import Question


class NotesStore:
    def __init__(self, path=NOTES_FILE):
        self.path = path
        self._lock = threading.RLock()
        self._items = None

    def _load(self):
        if self._items is not None:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            self._items = data.get("notes", []) if isinstance(data, dict) else []
        except (OSError, ValueError):
            self._items = []

    def _save(self):
        tmp = f"{self.path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"notes": self._items}, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.path)
        except OSError as e:
            print(f"[notes] не удалось сохранить: {e}")

    def add(self, text, kind="note"):
        item = {"id": uuid.uuid4().hex[:8], "text": text, "kind": kind, "done": False,
                "created": datetime.now().isoformat(timespec="seconds")}
        with self._lock:
            self._load()
            self._items.append(item)
            self._save()
        return item

    def items(self, kind, include_done=False):
        with self._lock:
            self._load()
            return [i for i in self._items if i["kind"] == kind and (include_done or not i["done"])]

    def update(self, item_id, **fields):
        with self._lock:
            self._load()
            for i in self._items:
                if i["id"] == item_id:
                    i.update(fields)
                    self._save()
                    return i
        return None

    def remove(self, ids):
        ids = set(ids)
        with self._lock:
            self._load()
            before = len(self._items)
            self._items = [i for i in self._items if i["id"] not in ids]
            self._save()
            return before - len(self._items)


store = NotesStore()

_NOTE_ADD = ["сделай заметку", "создай заметку", "добавь заметку", "новая заметка",
             "запиши в заметки", "запиши заметку", "запиши в заметку", "запиши", "запомни",
             "заметка"]
_TODO_ADD = ["добавь в список дел", "добавь в дела", "добавь задачу", "новая задача",
             "в список дел", "добавь в туду", "добавь в todo", "запиши в дела",
             "запиши задачу", "создай задачу"]
_FILLER = {"что", "это", "пожалуйста", "мне", "-", "надо", "нужно"}


def _strip(text, words):
    t = text
    for w in sorted(words, key=len, reverse=True):
        t = re.sub(r"(?<!\w)" + re.escape(w) + r"(?!\w)", " ", t)
    t = t.replace(":", " ")
    tokens = t.split()
    while tokens and tokens[0] in _FILLER:
        tokens.pop(0)
    return " ".join(tokens)


def _kind_of(text):
    return "todo" if re.search(r"\b(дел|дела|задач\w*|туду|todo)\b", text) else "note"


def _pick(items, text):
    """Порядковый или номер («вторую», «заметку 2», «последнюю») либо кусок текста («задачу молоко»)."""
    idx = dialog.parse_index(text, len(items))
    if idx is not None:
        return items[idx]
    words = [w for w in text.split() if len(w) > 3]
    for item in items:
        if any(w[:5] in item["text"].lower() for w in words):
            return item
    return None


# «удали первую заметку», «вычеркни вторую задачу»: порядковое внутри фразы

def _ordinal_phrases(verbs):
    out = []
    for stem, (fem, neut) in (("перв", ("ую", "ое")), ("втор", ("ую", "ое")), ("трет", ("ью", "ье")),
                              ("четвёрт", ("ую", "ое")), ("четверт", ("ую", "ое")),
                              ("пят", ("ую", "ое")), ("последн", ("юю", "ее"))):
        for v in verbs:
            out += [f"{v} {stem}{fem} заметку", f"{v} {stem}{fem} задачу", f"{v} {stem}{neut} дело"]
    return out


def _store_actions(kind, items):
    """Действия над последним показанным списком («удали вторую»)."""
    def delete(i):
        item = items[i]
        return dialog.confirm(f"Удалить «{item['text']}»?", lambda: _remove(item))

    def done(i):
        return _finish(items[i], len(items))

    return {"delete": delete, "done": done, "read": lambda i: items[i]["text"]}


def _remove(item):
    store.remove([item["id"]])
    return f"Удалил: {item['text']}"


def _finish(item, total):
    store.update(item["id"], done=True)
    return f"Отлично! «{item['text']}» выполнено. Осталось дел: {total - 1}."


@registry.command(_TODO_ADD, "Добавить задачу", "Заметки", priority=8)
def add_todo(text):
    from features import ticktick
    if (r := ticktick.try_add(text)):
        return r
    body = _strip(text, _TODO_ADD)
    if not body:
        return Question("Какую задачу добавить?")
    store.add(body, "todo")
    return f"Добавил в список дел: {body}"


@registry.command(_NOTE_ADD, "Записать заметку", "Заметки", priority=6)
def add_note(text):
    from features import ticktick
    if (r := ticktick.try_add(text)):
        return r
    body = _strip(text, _NOTE_ADD)
    if not body:
        return Question("Что записать?")
    store.add(body, "note")
    return f"Записал: {body}"


@registry.command(
    ["мои заметки", "покажи заметки", "прочитай заметки", "какие заметки", "что в заметках",
     "список дел", "что в списке дел", "мои дела", "мои задачи", "какие задачи",
     "какие у меня дела", "что мне сделать", "что нужно сделать",
     "что у меня на завтра по задачам", "что там у меня на завтра по задачам", "что там у меня по задачам", "что у меня по задачам", "какие у меня задачи",
     "какие у меня задачи на завтра", "что у меня на сегодня по задачам", "что у меня по делам",
     "что у меня в тиктике", "что в тиктике", "что у меня в тик тике", "что в тик тике", "что у меня в тикток",
     "что в тикток", "мои задачи в тиктике", "покажи задачи в тиктике", "где заметка", "где заметки", "где мои заметки", "покажи заметку"],
    "Прочитать заметки/дела", "Заметки", priority=7,
)
def list_notes(text):
    if re.search(r"\b(?:запиши|добавь|сделай|создай|запомни|новая)\b", text):
        return None            # «запиши в заметки ...» — это add_note
    from features import ticktick
    if (r := ticktick.try_list(text)):
        return r
    kind = _kind_of(text) if "замет" not in text else "note"
    if "что мне сделать" in text or "что нужно сделать" in text:
        kind = "todo"
    items = store.items(kind)
    if not items:
        return "Список дел пуст." if kind == "todo" else "Заметок нет."
    session.get(current_source()).set_list(kind, [i["text"] for i in items], _store_actions(kind, items))
    head = "Дела" if kind == "todo" else "Заметки"
    return head + ":\n" + "\n".join(f"{n}. {i['text']}" for n, i in enumerate(items, 1))


_DONE_VERBS = ["выполнил задачу", "выполнила задачу", "сделал задачу", "сделала задачу",
               "задача выполнена", "отметь задачу", "вычеркни задачу", "вычеркни", "готово задача"]


@registry.command(
    _DONE_VERBS + _ordinal_phrases(["выполни", "выполнил", "вычеркни", "сделал", "отметь"]),
    "Отметить задачу выполненной", "Заметки", priority=8,
)
def done_todo(text):
    from features import ticktick
    if (r := ticktick.try_done(text)):
        return r
    items = store.items("todo")
    if not items:
        return "Список дел пуст."
    item = _pick(items, _strip(text, ["задачу", "задача", "задачи", "дело", "выполнил", "выполнила",
                                      "выполни", "сделал", "сделала", "выполнена", "отметь", "вычеркни"]))
    if item is None:
        return dialog.choose("Какую задачу отметить?", [i["text"] for i in items],
                             lambda i: _finish(items[i], len(items)), one="Отметить выполненной")
    return _finish(item, len(items))


@registry.command(
    ["удали заметку", "удали задачу", "очисти заметки", "удали все заметки",
     "очисти список дел", "удали все задачи", "удали все дела"] + _ordinal_phrases(["удали"]),
    "Удалить заметку/задачу", "Заметки", priority=8,
)
def delete_notes(text):
    kind = "todo" if re.search(r"\b(задач\w*|дел|дела|дело)\b", text) else "note"
    if kind == "todo" and not re.search(r"\b(очисти|все)\b", text):
        from features import ticktick
        if (r := ticktick.try_delete(text)):
            return r
    items = store.items(kind, include_done=True)
    if not items:
        return "Список дел пуст." if kind == "todo" else "Заметок нет."
    if "очисти" in text or "все" in text.split():
        store.remove([i["id"] for i in items])
        return "Список дел очищен." if kind == "todo" else "Все заметки удалены."
    live = store.items(kind)
    item = _pick(live, _strip(text, ["удали", "заметку", "задачу", "дело"]))
    if item is None:
        what = "задачу" if kind == "todo" else "заметку"
        return dialog.choose(f"Какую {what} удалить?", [i["text"] for i in live],
                             lambda i: dialog.confirm(f"Удалить «{live[i]['text']}»?", lambda: _remove(live[i])),
                             one="Удалить", confirmed=lambda i: _remove(live[i])) or ("Список дел пуст." if kind == "todo" else "Заметок нет.")
    return _remove(item)
