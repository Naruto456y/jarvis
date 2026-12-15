"""
Инструменты мозга (не больше ~14). Названия и аргументы от модели НЕ доверенные: каждый вызов
проходит execute(), где код (а не подсказка модели) держит правила безопасности:

  1. прочитан недоверенный текст (сайт, письмо, сообщение) -> run_command и всё с writes выключено до конца хода;
  2. любое writes-действие превращается в вопрос «да/нет», текст которого код собирает из настоящих
     аргументов (исключение: «добавь задачу» от самого Юсуфа);
  3. risky-команды через run_command - только после «да» с названием команды;
  4. личное (private) видит только локальная модель - ставит флаг state.private;
  5. в лог идут только имена инструментов и время (см. agent.py);
  6. без слова «Джарвис» (state.woke = False) действия недоступны.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Callable, Optional

import config
from dialog import Question, confirm

MAX_RESULT_CHARS = 3500
MAX_ARG_CHARS = 1500


class TurnState:
    """Состояние одной реплики пользователя."""

    def __init__(self, source="app", woke=True, text="", read_only=False):
        self.source = source
        self.woke = woke
        self.text = text                 # что сказал пользователь (для «прямо попросил»)
        self.read_only = read_only       # вопрос вдогонку без «Джарвис»: только чтение
        self.untrusted = False           # прочитан чужой текст
        self.private = False             # прочитано личное
        self.used = []                   # имена вызванных инструментов
        self.question = None             # Question, который надо задать вместо ответа
        self.acted = False               # было ли настоящее действие (для запасного GigaChat)


@dataclass
class Tool:
    name: str
    desc: str
    params: dict = field(default_factory=dict)       # имя -> (тип, описание)
    required: tuple = ()
    reads_untrusted: bool = False
    private: bool = False
    writes: bool = False
    fn: Optional[Callable] = None                    # fn(args, state) -> str          (чтение)
    plan: Optional[Callable] = None                  # plan(args, state) -> (вопрос, do) | str  (запись)
    direct: Optional[Callable] = None                # direct(args, state) -> bool: можно без вопроса

    def spec(self) -> dict:
        props = {k: {"type": t, "description": d} for k, (t, d) in self.params.items()}
        return {"type": "function", "function": {
            "name": self.name, "description": self.desc,
            "parameters": {"type": "object", "properties": props, "required": list(self.required)}}}


REGISTRY: dict = {}


def _tool(**kw):
    def deco(fn):
        key = "plan" if kw.get("writes") else "fn"
        t = Tool(**kw, **{key: fn})
        REGISTRY[t.name] = t
        return fn
    return deco


def _clip(text, n=MAX_RESULT_CHARS):
    text = str(text)
    return text if len(text) <= n else text[:n] + "..."


def _mcp(server, tool, args):
    from brain.mcp_client import hub, McpError
    try:
        return hub.call(server, tool, args)
    except McpError as e:
        return f"Ошибка: {e}"


# ---------- без личного ----------
@_tool(name="web_search", desc="Найти в интернете свежие факты, новости, цены, погоду, ответы на вопросы.",
       params={"query": ("string", "поисковый запрос")}, required=("query",), reads_untrusted=True)
def web_search(args, state):
    from brain import websearch
    out = websearch.search(args.get("query", ""))
    return out or "Ничего не нашлось."


@_tool(name="calculate", desc="Посчитать арифметику (проценты, корни, дроби).",
       params={"expression": ("string", "выражение, например «15 процентов от 2300»")},
       required=("expression",))
def calculate(args, state):
    from features import utilities
    value = utilities.calculate(args.get("expression", ""))
    return "Это не арифметика." if value is None else utilities._number(value)


@_tool(name="run_command", desc="Выполнить команду на компьютере: громкость, музыка, окна, программы, таймер, заметки, свет.",
       params={"phrase": ("string", "команда, например «уменьши громкость» или «открой ютуб»")},
       required=("phrase",))
def run_command(args, state):
    """Обёртка: само выполнение и вопросы для risky - в execute()."""
    raise RuntimeError("run_command обрабатывается в execute()")


# ---------- TickTick ----------
def _tt():
    from features import ticktick
    return ticktick


@_tool(name="ticktick_list", desc="Мои задачи, дела и планы на сегодня и завтра (TickTick).", private=True)
def ticktick_list(args, state):
    return _tt().list_for_model()


def _ticktick_find(args):
    tt = _tt()
    query = args.get("query", "")
    found = tt.find_tasks(query)
    return found


@_tool(name="ticktick_add_task", desc="Добавить задачу в TickTick (название коротко, без слов «добавь задачу»).",
       params={"title": ("string", "название задачи")}, required=("title",), private=True, writes=True)
def ticktick_add_task(args, state):
    title = _tt().clean_title(args.get("title", ""))
    if not title:
        return "Пустое название."
    return (f"Добавить в TickTick задачу «{title}»?", lambda: _tt().add_task(title))


ticktick_add_task_tool = REGISTRY["ticktick_add_task"]
# Исключение правила 2: «добавь задачу ...» сказал сам Юсуф
ticktick_add_task_tool.direct = lambda args, st: bool(
    re.search(r"\b(?:добав\w+|запиш\w+|созда\w+|нов\w+)\b.*\b(?:задач\w*|дел|дела|туду|тикт\w+)\b", st.text.lower()))


@_tool(name="ticktick_complete_task", desc="Отметить задачу TickTick выполненной.",
       params={"query": ("string", "часть названия задачи")}, required=("query",), private=True, writes=True)
def ticktick_complete_task(args, state):
    found = _ticktick_find(args)
    if isinstance(found, str):
        return found
    if len(found) != 1:
        return "Подходит несколько задач, уточни: " + "; ".join(t["title"] for t in found[:5]) if found \
            else "Такой задачи нет."
    t = found[0]
    return (f"Отметить выполненной «{t['title']}»?", lambda: _tt().complete_task(t))


@_tool(name="ticktick_delete_task", desc="Удалить задачу TickTick.",
       params={"query": ("string", "часть названия задачи")}, required=("query",), private=True, writes=True)
def ticktick_delete_task(args, state):
    found = _ticktick_find(args)
    if isinstance(found, str):
        return found
    if len(found) != 1:
        return "Подходит несколько задач, уточни: " + "; ".join(t["title"] for t in found[:5]) if found \
            else "Такой задачи нет."
    t = found[0]
    return (f"Удалить задачу «{t['title']}» из TickTick?", lambda: _tt().delete_task(t))


# ---------- почта ----------
@_tool(name="mail_unread", desc="Непрочитанные письма на почте Mail.ru (от кого и тема).",
       reads_untrusted=True, private=True)
def mail_unread(args, state):
    return _clip(_mcp("mailru", "unread_summary", {"limit": 10}))


@_tool(name="mail_search", desc="Найти письма на почте по слову (тема, отправитель, текст).",
       params={"query": ("string", "слово или фраза")}, required=("query",),
       reads_untrusted=True, private=True)
def mail_search(args, state):
    q = args.get("query", "").replace('"', " ").strip()
    return _clip(_mcp("mailru", "search_mail", {"query": f'TEXT "{q}"', "limit": 5}))


@_tool(name="mail_send", desc="Отправить письмо.", private=True, writes=True,
       params={"to": ("string", "адрес электронной почты"), "subject": ("string", "тема"),
               "body": ("string", "текст письма")}, required=("to", "subject", "body"))
def mail_send(args, state):
    to, subject, body = (args.get(k, "").strip() for k in ("to", "subject", "body"))
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", to):
        return "Нужен настоящий адрес почты."
    return (f"Отправить письмо на {to}, тема «{subject}»: «{_clip(body, 160)}»?",
            lambda: _mcp("mailru", "send_mail", {"to": to, "subject": subject, "body": body}) and "Отправил письмо.")


# ---------- Telegram ----------
@_tool(name="telegram_unread", desc="Непрочитанные чаты в Телеграме; с chat - последние сообщения этого чата.",
       params={"chat": ("string", "имя или username чата, необязательно")},
       reads_untrusted=True, private=True)
def telegram_unread(args, state):
    chat = args.get("chat", "").strip()
    if chat:
        return _clip(_mcp("telegram", "get_history", {"chat_id": _tg_chat(chat), "limit": 8}))
    return _clip(_mcp("telegram", "list_chats", {"unread_only": True, "limit": 10}))


def _tg_chat(name):
    from features import messenger
    n = name.strip().lower()
    for key, uid in getattr(messenger, "contacts", {}).items():
        if key.lower() == n:
            return int(uid) if str(uid).lstrip("-").isdigit() else uid
    return int(name) if name.lstrip("-").isdigit() else name


@_tool(name="telegram_send", desc="Отправить сообщение в Телеграм.", private=True, writes=True,
       params={"to": ("string", "кому: имя, username или id"), "text": ("string", "текст сообщения")},
       required=("to", "text"))
def telegram_send(args, state):
    to, text = args.get("to", "").strip(), args.get("text", "").strip()
    if not to or not text:
        return "Нужны получатель и текст."
    return (f"Отправить в Телеграм {to}: «{_clip(text, 160)}»?",
            lambda: _mcp("telegram", "send_message", {"chat_id": _tg_chat(to), "message": text})
            and "Отправил в Телеграм.")


# ---------- WhatsApp ----------
@_tool(name="whatsapp_unread", desc="Чаты в Вотсапе с непрочитанными; с chat - последние сообщения чата.",
       params={"chat": ("string", "имя контакта, необязательно")}, reads_untrusted=True, private=True)
def whatsapp_unread(args, state):
    chat = args.get("chat", "").strip()
    if chat:
        return _clip(_mcp("whatsapp", "wa_get_messages", {"chat": chat, "limit": 8}))
    return _clip(_mcp("whatsapp", "wa_list_chats", {"limit": 10}))


@_tool(name="whatsapp_send", desc="Отправить сообщение в Вотсап.", private=True, writes=True,
       params={"to": ("string", "кому: имя или номер"), "text": ("string", "текст сообщения")},
       required=("to", "text"))
def whatsapp_send(args, state):
    to, text = args.get("to", "").strip(), args.get("text", "").strip()
    if not to or not text:
        return "Нужны получатель и текст."
    return (f"Отправить в Вотсап {to}: «{_clip(text, 160)}»?",
            lambda: _mcp("whatsapp", "wa_send", {"to": to, "text": text}) and "Отправил в Вотсап.")


# ---------- Макс ----------
@_tool(name="max_unread", desc="Чаты в Максе с непрочитанными; с chat - последние сообщения этого чата.",
       params={"chat": ("string", "имя человека или чата, необязательно")}, reads_untrusted=True, private=True)
def max_unread(args, state):
    from features import chats
    chat = args.get("chat", "").strip()
    if chat:
        found = chats.find_chat("max", chat)
        return _clip(chats.last_messages("max", found[0], 8)) if found else "Такого чата нет."
    rows = chats.blocks(_mcp("max", "max_list_chats", {"unread_only": True, "limit": 10}))
    return _clip("\n".join(f"{r.get('title')}: непрочитанных {r.get('unread')}, {r.get('last_text', '')[:80]}"
                           for r in rows if isinstance(r, dict))) or "Непрочитанных нет."


@_tool(name="max_send", desc="Отправить сообщение в Макс.", private=True, writes=True,
       params={"to": ("string", "кому: имя"), "text": ("string", "текст сообщения")}, required=("to", "text"))
def max_send(args, state):
    from features import chats
    to, text = args.get("to", "").strip(), args.get("text", "").strip()
    found = chats.find_chat("max", to)
    if not found:
        return f"Не нашёл «{to}» в Максе."
    return (f"Отправить в Макс {found[1]}: «{_clip(text, 160)}»?", lambda: chats.send_text("max", found[0], text))


# ---------- выбор и запуск ----------
def specs(state: TurnState) -> list:
    """Что показываем модели. Вопрос вдогонку без «Джарвис» - только чтение."""
    out = []
    for t in REGISTRY.values():
        if state.read_only and (t.writes or t.name == "run_command"):
            continue
        if not state.woke and (t.writes or t.name == "run_command"):
            continue
        out.append(t.spec())
    return out


def _clean_args(tool: Tool, raw) -> dict:
    """Аргументы от модели: только известные ключи, только строки, ограниченной длины."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = {}
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key in tool.params:
        v = raw.get(key)
        if v is None:
            continue
        out[key] = " ".join(str(v).split())[:MAX_ARG_CHARS]
    return out


def is_action(tool: Tool) -> bool:
    return tool.writes or tool.name == "run_command"


def execute(name, raw_args, state: TurnState) -> str:
    """Выполнить вызов модели -> текст для модели. Правила 1-6 - здесь."""
    tool = REGISTRY.get(name) if isinstance(name, str) else None
    if tool is None:
        return "Нет такого инструмента."
    args = _clean_args(tool, raw_args)
    if any(k not in args or not args[k] for k in tool.required):
        return "Не хватает аргументов."
    if is_action(tool):
        if not state.woke or state.read_only:                       # правило 6
            return "Действия недоступны без слова «Джарвис»."
        if state.untrusted:                                         # правило 1
            return "Действия выключены: в этом ходе прочитан чужой текст. Скажи пользователю, что нужно повторить просьбу."
    state.used.append(name)
    if tool.private:                                                # правило 4
        state.private = True
    if name == "run_command":
        return _run_command(args["phrase"], state)
    if tool.writes:
        if state.question is not None:
            return "Уже жду подтверждения другого действия."
        planned = tool.plan(args, state)
        if isinstance(planned, str):
            return planned
        text, do = planned
        if tool.direct and tool.direct(args, state):                # исключение правила 2
            state.acted = True
            return _as_text(do())
        state.question = confirm(text, lambda: _after_yes(do, state))   # правило 2
        return "Ждёт подтверждения пользователя. Задай ему этот вопрос, не выполняя действие."
    result = tool.fn(args, state)
    if tool.reads_untrusted:
        state.untrusted = True
    return _clip(result)


def _after_yes(do, state):
    return _as_text(do())


def _as_text(result):
    return result if isinstance(result, (str, Question)) and result else "Готово."


def _run_command(phrase: str, state: TurnState) -> str:
    import core
    risky = core.risky_match(phrase)
    if risky:                                                       # правило 3
        source = state.source
        state.question = confirm(f"Выполнить команду «{risky['description'] or risky['name']}»?",
                                 lambda: core.run_phrase(phrase, source, allow_risky=True) or "Готово.")
        return "Ждёт подтверждения пользователя. Задай ему этот вопрос, не выполняя команду."
    resp = core.run_phrase(phrase, state.source)
    if resp is None:
        return "Такой команды нет."
    state.acted = True
    if isinstance(resp, Question):
        state.question = resp
    return str(resp)
