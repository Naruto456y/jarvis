"""
Список дел и заметки через TickTick: Джарвис зовёт `claude -p` с облачным коннектором
claude.ai TickTick, Клод читает/создаёт задачи, а итог озвучивает Джарвис.

    «список дел», «что мне сделать»        -> невыполненные задачи
    «добавь задачу помыть посуду»          -> новая задача (Входящие)
    «запиши заметку: купить молоко»        -> задача в проекте «Заметки»
    «мои заметки»                          -> задачи проекта «Заметки»
    «выполнил задачу молоко»               -> задача завершена

Сначала прямой MCP (brain/mcp_client.py, вход: tools/mcp_login.py ticktick), без Клода и
без ожидания в фоне. Токена нет или он протух (refresh_token у сервера нет) - Джарвис говорит,
что нужно войти снова, и временно идёт прежним путём через `claude -p`.

Отдельных команд тут нет: обработчики в features/notes.py сначала зовут try_add /
try_list / try_done; если TickTick выключен (ENABLED = False) или фраза не подошла —
они возвращают None и работают локальные заметки.
Удалять задачи Клоду запрещено.
"""

import json
import os
import re
import shutil
import subprocess
import threading

from config import DATA_DIR
import time

import dialog
from core import announce, short_answer, current_source, mark_private
from dialog import Question
from features.notes import _NOTE_ADD, _TODO_ADD, _kind_of

MODEL = "claude-haiku-5-5"
TIMEOUT = 120
ENABLED = True              # запасной путь через claude -p
MCP_ENABLED = True          # прямой MCP
WORK_DIR = DATA_DIR / "claude_work"
NOTES_PROJECT = "Заметки"
CONNECTOR = "mcp__claude_ai_TickTick"

DISALLOWED_TOOLS = [f"{CONNECTOR}__delete_task", f"{CONNECTOR}__delete_tag",
                    f"{CONNECTOR}__delete_project_group", f"{CONNECTOR}__complete_tasks_in_project",
                    "Bash", "PowerShell", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch", "Agent"]

SYSTEM = (
    "Ты помощник голосового ассистента Джарвис. Работай ТОЛЬКО через инструменты TickTick. "
    "Задачи («дела») лежат в обычных проектах и во Входящих; заметки — задачи в проекте "
    f"«{NOTES_PROJECT}» (если проекта нет, создай его). Ничего не удаляй. Время и даты "
    "считай по Москве. Ответ озвучат голосом: максимум два коротких предложения по-русски, "
    "без эмодзи, markdown и списков с маркерами. Список перечисли через запятую, не больше "
    "7 пунктов, остальное — «и ещё N». Если пусто — так и скажи."
)

_LIST = ["мои заметки", "покажи заметки", "прочитай заметки", "какие заметки", "что в заметках",
         "список дел", "что в списке дел", "мои дела", "мои задачи", "какие задачи",
         "какие у меня дела", "что мне сделать", "что нужно сделать", "задачи на сегодня",
         "дела на сегодня", "что на сегодня", "что у меня в тикток", "что в тик ток"]
_DONE = ["выполнил задачу", "выполнила задачу", "сделал задачу", "сделала задачу",
         "задача выполнена", "отметь задачу", "вычеркни задачу", "вычеркни", "готово задача"]
_ADD_VERB = r"\b(?:запиши|добавь|сделай|создай|запомни|новая|новую)\b"

LIST_CACHE_SEC = 300        # повторное «список дел» за 5 минут отвечаем сразу, без Клода
_list_cache = {}            # задание Клоду -> (ответ, когда получен)
_busy = threading.Event()
_EMOJI = re.compile("[\U0001F000-\U0001FFFF☀-➿️‍]")


def _build_cmd(task: str) -> list:
    exe = shutil.which("claude") or "claude"
    return [exe, "-p", task, "--model", MODEL, "--effort", "low",
            "--output-format", "json", "--no-session-persistence",
            "--setting-sources", "project", "--append-system-prompt", SYSTEM,
            "--allowedTools", CONNECTOR, "--disallowedTools", *DISALLOWED_TOOLS]


def _run_claude(task: str) -> str:
    """-> текст ответа Клода. Подписка, а не API: ANTHROPIC_API_KEY не передаём."""
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    out = subprocess.run(_build_cmd(task), cwd=WORK_DIR, env=env, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=TIMEOUT,
                         stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        data = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError((out.stderr or out.stdout or "нет ответа").strip()[:200])
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result") or data.get("subtype"))[:200])
    return (data.get("result") or "").strip()


def _clean(text: str) -> str:
    text = _EMOJI.sub("", text.replace("`", "").replace("*", "").replace("#", ""))
    return re.sub(r"\s+", " ", text).strip() or "Готово."


def _ask(task: str, wait: str, cache: bool = False) -> str:
    """Запустить Клода в фоне; итог придёт через announce. -> что сказать сейчас.
    cache=True — чтение списка: свежий ответ отдаём сразу; любая запись кэш сбрасывает."""
    import time
    if cache:
        hit = _list_cache.get(task)
        if hit and time.time() - hit[1] < LIST_CACHE_SEC:
            return hit[0]
    else:
        _list_cache.clear()
    if _busy.is_set():
        return "TickTick ещё занят прошлой просьбой."
    _busy.set()
    source = current_source()

    def work():
        try:
            said = _clean(_run_claude(task))
            if cache:
                _list_cache[task] = (short_answer(said, 30), time.time())
        except subprocess.TimeoutExpired:
            said = "TickTick не ответил вовремя."
        except Exception as e:
            print(f"[ticktick] {e}")
            said = "Не получилось связаться с TickTick."
        finally:
            _busy.clear()
        announce(short_answer(said, 30), title="TickTick", speak=source == "voice")

    threading.Thread(target=work, daemon=True, name="ticktick").start()
    return wait


# ---------- прямой MCP ----------
_auth_dead_until = 0.0


def _hub():
    from brain.mcp_client import hub
    return hub


def direct_ready() -> bool:
    """Можно ли идти в TickTick напрямую: есть пакет mcp, токен в keyring и он не протух."""
    if not MCP_ENABLED or time.time() < _auth_dead_until:
        return False
    try:
        return _hub().available("ticktick")
    except Exception:
        return False


def _mark_auth_dead():
    global _auth_dead_until
    _auth_dead_until = time.time() + 600


NEED_LOGIN = "Нужно войти в TickTick заново. Запусти tools/mcp_login.py ticktick."

_SERVICE = re.compile(
    r"(?:\b(?:в|во|на|для)\s+)?\b(?:тик[\s-]?(?:тик|так|ток)\w*|тек[\s-]?тик\w*|tick[\s-]?tick|"
    r"tek[\s-]?tik|tik[\s-]?tik|ticktick|tiktok|tektik)\b", re.I)
_UH = re.compile(r"\b(?:э+(?:-э+)*|эм+|м{2,}|ну)\b")
_LEAD = {"значит", "типа", "короче", "так", "получается", "вот", "пожалуйста", "мне", "надо", "нужно",
         "что", "это", "задачу", "задача", "чтобы", "а", "и"}


def clean_title(text: str) -> str:
    """Название задачи без мусора распознавания: «э-э в tektik получается найти очки» -> «найти очки»."""
    t = _SERVICE.sub(" ", (text or "").lower())
    t = _UH.sub(" ", t).replace(":", " ")
    words = t.split()
    while words and words[0] in _LEAD:
        words.pop(0)
    return " ".join(words).strip(" ,.-")


def _walk(node, out):
    if isinstance(node, dict):
        if node.get("title") and node.get("id"):
            out.append({"id": str(node["id"]), "title": str(node["title"]),
                        "project_id": str(node.get("projectId") or node.get("project_id") or "")})
        else:
            for v in node.values():
                _walk(v, out)
    elif isinstance(node, list):
        for v in node:
            _walk(v, out)


def parse_tasks(text: str) -> list:
    """Ответ MCP (JSON) -> [{"id", "title", "project_id"}]."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    out = []
    _walk(data, out)
    return out


def fetch_tasks() -> list:
    """Невыполненные задачи. McpError - как есть."""
    text = _hub().call("ticktick", "filter_tasks", {"filter": {"status": [0]},
                                                    "client_timezone": "Europe/Moscow"})
    return parse_tasks(text)


def find_tasks(query: str):
    """Задачи, подходящие под описание; строка - ошибка для модели."""
    from brain.mcp_client import McpError
    try:
        tasks = fetch_tasks()
    except McpError as e:
        return f"Ошибка: {e}"
    words = [w[:5] for w in re.findall(r"\w{3,}", query.lower())]
    return [t for t in tasks if words and all(w in t["title"].lower() for w in words)]


def list_for_model() -> str:
    from brain.mcp_client import McpError
    try:
        tasks = fetch_tasks()
    except McpError as e:
        return f"Ошибка: {e}"
    return "; ".join(t["title"] for t in tasks[:15]) or "Невыполненных задач нет."


def add_task(title: str, due=None) -> str:
    task = {"title": title}
    if due is not None:
        task["dueDate"] = due.strftime("%Y-%m-%dT%H:%M:%S+0300")
        task["timeZone"] = "Europe/Moscow"
    _list_cache.clear()
    _hub().call("ticktick", "create_task", {"task": task, "client_timezone": "Europe/Moscow"})
    return f"Добавил в TickTick: {title}"


def complete_task(task: dict) -> str:
    _list_cache.clear()
    _hub().call("ticktick", "complete_task", {"project_id": task["project_id"], "task_id": task["id"]})
    return f"Отметил выполненной: {task['title']}"


def delete_task(task: dict) -> str:
    _list_cache.clear()
    _hub().call("ticktick", "delete_task", {"project_id": task["project_id"], "task_id": task["id"]})
    return f"Удалил из TickTick: {task['title']}"


def _guard(fn):
    """Прямой вызов: -> (ответ, True) или (текст про вход, False), если пора идти через Клода."""
    from brain.mcp_client import McpAuthRequired, McpError
    try:
        return fn(), True
    except McpAuthRequired:
        _mark_auth_dead()
        return NEED_LOGIN, False
    except McpError as e:
        return f"TickTick: {e}.", True


def _spoken_tasks(tasks, limit=7) -> str:
    names = [t["title"] for t in tasks]
    if not names:
        return "Невыполненных задач нет."
    text = f"Задач {len(names)}: " + ", ".join(names[:limit])
    return text + (f" и ещё {len(names) - limit}" if len(names) > limit else "") + "."


def _task_actions(tasks):
    def pick(fn, one):
        return lambda i: dialog.confirm(f"{one} «{tasks[i]['title']}»?", lambda: _guard(lambda: fn(tasks[i]))[0])
    return {"delete": pick(delete_task, "Удалить"),
            "done": lambda i: _guard(lambda: complete_task(tasks[i]))[0],
            "read": lambda i: tasks[i]["title"]}


def _direct_list(text):
    from core import current_source
    import session
    tasks_or, ok = _guard(fetch_tasks)
    if not ok:
        return tasks_or, False
    if isinstance(tasks_or, str):
        return tasks_or, True
    mark_private()
    session.get(current_source()).set_list("ticktick", [t["title"] for t in tasks_or], _task_actions(tasks_or))
    return _spoken_tasks(tasks_or), True


def _add_via_claude(text, body):
    if not ENABLED:
        return ""
    return _ask(f"Добавь во Входящие TickTick задачу: «{body}». Если названа дата или время — поставь срок.",
                "Записываю в TickTick.")


def try_add(text):
    if not ENABLED and not direct_ready():
        return None
    from features.notes import _strip
    body = _strip(text, _TODO_ADD + _NOTE_ADD)
    if not body:
        return None                    # пусть спросит локальная команда: «Что записать?»
    if _kind_of(text) == "todo" and direct_ready():
        from datetime import datetime
        from timeparse import parse_when
        when = parse_when(body, datetime.now())
        title = clean_title(when.rest if when and when.rest else body)
        if not title:
            return None
        res, ok = _guard(lambda: add_task(title, when.dt if when else None))
        if ok:
            return res
        return res + " Пока спрошу Клода. " + _add_via_claude(text, title)
    if not ENABLED:
        return None
    if _kind_of(text) == "todo":
        body = clean_title(body) or body
        task = f"Добавь во Входящие TickTick задачу: «{body}». Если названа дата или время — поставь срок."
    else:
        task = f"Добавь в проект «{NOTES_PROJECT}» TickTick заметку (задачу) с названием: «{body}»."
    return _ask(task, "Записываю в TickTick.")


def try_list(text):
    if re.search(_ADD_VERB, text):
        return None
    if "замет" not in text and direct_ready():
        res, ok = _direct_list(text)
        if ok:
            return res
        prefix = NEED_LOGIN + " Пока спрошу Клода. "
        return prefix + (_via_claude_list(text) or "") if ENABLED else NEED_LOGIN
    if not ENABLED:
        return None
    return _via_claude_list(text)


def _via_claude_list(text):
    if "замет" in text:
        task = f"Прочитай заметки: невыполненные задачи проекта «{NOTES_PROJECT}» в TickTick."
    elif "сегодня" in text:
        task = "Прочитай мои невыполненные задачи в TickTick на сегодня и просроченные."
    else:
        task = ("Прочитай мои невыполненные задачи в TickTick: сначала просроченные и на сегодня, "
                f"потом остальные ближайшие. Задачи проекта «{NOTES_PROJECT}» пропусти.")
    return _ask(task, "Смотрю TickTick.", cache=True)


_DONE_WORDS = ["задачу", "задача", "выполнил", "выполнила", "сделал", "сделала",
               "выполнена", "отметь", "вычеркни", "готово"]


def _pick_direct(text, verb_words, noun_prompt, one, act, confirmed=None):
    """Общий выбор задачи для «выполнил» / «удали»: номер, кусок названия или вопрос с вариантами."""
    from features.notes import _strip
    tasks_or, ok = _guard(fetch_tasks)
    if not ok:
        return tasks_or, False
    if isinstance(tasks_or, str):
        return tasks_or, True
    mark_private()
    tasks = tasks_or
    if not tasks:
        return "Невыполненных задач нет.", True
    body = _strip(text, verb_words)
    idx = dialog.parse_index(body, len(tasks)) if body else None
    if idx is None and body:
        found = [t for t in tasks if all(w[:5] in t["title"].lower() for w in re.findall(r"\w{3,}", body))]
        idx = tasks.index(found[0]) if len(found) == 1 else None
        if len(found) > 1:
            tasks = found
    if idx is not None:
        return act(tasks[idx]), True
    q = dialog.choose(noun_prompt, [t["title"] for t in tasks], lambda i: act(tasks[i]), one=one,
                      confirmed=(lambda i: confirmed(tasks[i])) if confirmed else None)
    return q, True


def try_done(text):
    if direct_ready():
        res, ok = _pick_direct(text, _DONE_WORDS, "Какую задачу отметить?", "Отметить выполненной",
                               lambda t: _guard(lambda: complete_task(t))[0])
        if ok:
            return res
    if not ENABLED:
        return None
    from features.notes import _strip
    body = _strip(text, _DONE_WORDS)
    if not body:
        return None
    return _ask(f"Найди в TickTick невыполненную задачу по описанию «{body}» и отметь её "
                "выполненной. Если подходящих несколько или нет ни одной — ничего не меняй, "
                "а скажи об этом.", "Отмечаю в TickTick.")


def try_delete(text):
    """«удали задачу» при прямом MCP: выбор из списка и подтверждение. Нет входа - None (локальные)."""
    if not direct_ready():
        return None
    res, ok = _pick_direct(text, ["удали", "задачу", "задача"],
                           "Какую задачу удалить?", "Удалить",
                           lambda t: dialog.confirm(f"Удалить «{t['title']}» из TickTick?",
                                                    lambda: _guard(lambda: delete_task(t))[0]),
                           confirmed=lambda t: _guard(lambda: delete_task(t))[0])
    return res if ok else None
