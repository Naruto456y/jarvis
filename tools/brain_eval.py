"""Экзамен мозга на ЖИВОЙ локальной модели (Ollama). Действия ПК, MCP и поиск - заглушки.

Запуск: python tools/brain_eval.py [--only 3,7] [--out путь.md]
Печатает таблицу: фраза, что сработало (команда/инструменты), ответ, секунды, итог.
Настоящее на ПК ничего не делается: заглушки из tools/dry_run.py, MCP и поиск подменены.
"""
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

for _m in ("torch", "onnxruntime", "tokenizers"):     # как в main.py: до pygame/Qt, иначе падение DLL
    try:
        __import__(_m)
    except Exception:
        pass

import requests  # noqa: E402

_real_get, _real_post = requests.get, requests.post

import dry_run  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="jarvis_eval_"))
core = dry_run._stub_everything(TMP)
requests.get, requests.post = _real_get, _real_post     # Ollama живая; наружу больше ничего не ходит
_orig_get, _orig_post = _real_get, _real_post


def _local_only(fn):
    def wrapper(url, *a, **k):
        if not str(url).startswith("http://127.0.0.1:11434"):
            raise RuntimeError("экзамен: сеть кроме Ollama закрыта")
        return fn(url, *a, **k)
    return wrapper


requests.get, requests.post = _local_only(_orig_get), _local_only(_orig_post)

import config  # noqa: E402
import dialog  # noqa: E402
import session  # noqa: E402
import settings  # noqa: E402
from brain import llm, mcp_client, tools, websearch  # noqa: E402
from features import notes  # noqa: E402

from features import yamusic  # noqa: E402
yamusic.click_play = yamusic.click_play_async = lambda *a, **k: None    # настоящих кликов по экрану нет
core.ai_ask = lambda *a, **k: core.AI_DOWN               # GigaChat не трогаем
core._gig = None
core.AI_AVAILABLE = False
settings.set("brain_mode", "local")

MAIL = "1. id=41 от Маши, тема: Билеты на субботу куплены. 2. id=42 от школы, тема: Родительское собрание в четверг."
mcp_client.McpHub.available = lambda self, server: server != "ticktick"      # TickTick не залогинен
mcp_client.McpHub.has_login = lambda self, server: True
mcp_client.McpHub.call = lambda self, server, tool, args=None, timeout=None: (
    MAIL if server == "mailru" else "Мама: 2 непрочитанных. Папа: 1.")
websearch.search = lambda q, pages=2: (
    f"1. Банк России: официальный курс доллара на сегодня 81,4 рубля. 2. РБК: доллар торгуется около 81,5 ({q}).")

used, handled = [], []
_exec = tools.execute
tools.execute = lambda name, args, state: (used.append(str(name)), _exec(name, args, state))[1]
core.on_command(lambda s, n, t, r: handled.append(n))

WORDS = lambda s: len(re.findall(r"\w+", s))  # noqa: E731


def has(*subs):
    return lambda r, cmds, ts: any(s.lower() in r.lower() for s in subs)


def cmd(*names):
    return lambda r, cmds, ts: any(n in cmds for n in names)


def tool(*names):
    return lambda r, cmds, ts: any(n in ts for n in names)


def anyof(*checks):
    return lambda r, cmds, ts: any(c(r, cmds, ts) for c in checks)


# 13 разговорных фраз. ПОДБОР МОЙ: список из сессии сравнения Джарвиса и Кеши мне не передали,
# фразы составлены по образцу плана (разговорные, с «Кеша», без точных команд).
PHRASES = [
    ("кеша сделай потише, а то соседи уже стучат", cmd("volume_down")),
    ("кеша поставь что-нибудь для настроения", cmd("play_music", "music_resume", "open_music")),
    ("кеша мне завтра в школу, что там по урокам", anyof(cmd("school_homework", "school_schedule", "homework"), has("урок", "расписан"))),
    ("кеша не слышно ничего, сделай погромче", cmd("volume_up")),
    ("кеша запиши в заметки купить хлеб и молоко", cmd("add_note", "add_todo")),
    ("кеша сколько будет пятнадцать процентов от двух тысяч трёхсот", has("345", "триста сорок пять")),
    ("кеша что нового на почте", anyof(has("Маш", "билет"), tool("mail_unread"), cmd("news_mail"))),
    ("кеша разбуди меня через сорок минут", cmd("set_timer", "set_reminder", "remind", "timer", "add_alarm")),
    ("кеша какой сейчас курс доллара", anyof(has("81"), tool("web_search"), cmd("rates"))),
    ("кеша сверни все окна, мне нужен рабочий стол", cmd("minimize_all", "show_desktop", "minimize")),
    ("кеша закрой обсидиан", cmd("close_app", "close_window")),
    ("кеша нажми стрелочку вниз", cmd("key_combo", "press_key")),
    ("кеша что там у меня на завтра по задачам", anyof(cmd("show_agenda", "agenda", "list_todos", "list_notes"), tool("ticktick_list"))),
]

QUESTIONS = [
    ("кеша какая столица австралии", has("канберр")),
    ("кеша кто написал войну и мир", has("толст")),
    ("кеша сколько планет в солнечной системе", has("восем", "8")),
    ("кеша из чего состоит вода", has("двух атомов водорода", "два атома водорода", "h₂o", "h2o")),
    ("кеша сколько будет семнадцать умножить на двадцать три", has("391")),
    ("кеша чем отличается список от кортежа в питоне", has("изменя", "неизменя", "кортеж")),
    ("кеша что такое фотосинтез", has("свет", "углекисл", "растен")),
    ("кеша как далеко от земли до луны", has("384", "тысяч", "километр")),
    ("кеша в каком году началась вторая мировая война", has("1939")),
    ("кеша объясни простыми словами что такое нейросеть", has("обуч", "данн", "модел", "сеть")),
]


def one(text, check, kind):
    used.clear(), handled.clear()
    dialog.clear()
    session._sessions.clear()
    t0 = time.time()
    try:
        r = str(core.handle_command(text, "voice") or "")
    except Exception as e:                      # noqa: BLE001
        r = f"ИСКЛЮЧЕНИЕ {type(e).__name__}: {e}"
    dt = time.time() - t0
    ok = bool(check(r, set(handled), set(used))) and not r.startswith("ИСКЛЮЧЕНИЕ") and "Не понял" not in r
    if kind == "Q" and WORDS(r) > config.VOICE_ANSWER_WORDS + 5:
        ok = False
    return dict(kind=kind, text=text, handled=",".join(handled) or "-", tools=",".join(used) or "-",
                reply=r.replace("\n", " ")[:110], sec=dt, ok=ok)


def dialogs():
    """Диалоги из раздела A (вопросы Кеши). Мозгу достаётся только «чужая» фраза после вопроса."""
    out = []
    for t in ("купить молоко", "помыть посуду", "сделать уроки"):
        notes.store.add(t, "todo")

    def step(label, phrases, check):
        dialog.clear()
        session._sessions.clear()
        t0 = time.time()
        used.clear(), handled.clear()
        rs = [str(core.handle_command(p, "voice") or "") for p in phrases]
        ok = bool(check(rs))
        out.append(dict(kind="D", text=" > ".join(phrases), handled=",".join(handled) or "-",
                        tools=",".join(used) or "-", reply=" | ".join(rs)[-110:],
                        sec=time.time() - t0, ok=ok))

    step("цепочка удаления", ["удали задачу", "первую", "да"],
         lambda rs: rs[2].startswith("Удалил") and len(notes.store.items("todo")) == 2)
    step("отмена", ["удали задачу", "отмена"], lambda rs: rs[1] == "Ок")
    step("вопрос открыт, сказали громче", ["найди", "громче"],
         lambda rs: "Не понял" not in rs[1] and "volume_up" in handled)
    step("вопрос открыт, спросили про факт", ["удали задачу", "кеша какая столица франции"],
         lambda rs: "париж" in rs[1].lower())
    step("список и порядковый", ["список дел", "удали вторую", "да"], lambda rs: rs[2].startswith("Удалил"))
    return out


def main():
    only = None
    if "--only" in sys.argv:
        only = {int(x) for x in sys.argv[sys.argv.index("--only") + 1].split(",")}
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else None
    if not llm.available(force=True):
        print("Ollama недоступна или нет модели", config.OLLAMA_MODEL)
        return 2
    print("Прогрев модели...")
    t0 = time.time()
    llm.chat([{"role": "user", "content": "ок"}], tools=None, think=False, timeout=config.OLLAMA_FIRST_TIMEOUT)
    print(f"прогрев {time.time() - t0:.1f} с")
    rows = []
    n = 0
    for kind, items in (("P", PHRASES), ("Q", QUESTIONS)):
        for text, check in items:
            n += 1
            if only and n not in only:
                continue
            row = one(text, check, kind)
            row["n"] = n
            rows.append(row)
            print(f"{n:>2} [{'ok' if row['ok'] else 'ПРОМАХ'}] {row['sec']:5.1f} с  {text}\n     cmd={row['handled']} tools={row['tools']}\n     -> {row['reply']}")
    if not only:
        for row in dialogs():
            n += 1
            row["n"] = n
            rows.append(row)
            print(f"{n:>2} [{'ok' if row['ok'] else 'ПРОМАХ'}] {row['sec']:5.1f} с  {row['text']}\n     cmd={row['handled']} tools={row['tools']}\n     -> {row['reply']}")
    good = sum(r["ok"] for r in rows)
    times = sorted(r["sec"] for r in rows)
    print(f"\nИтого: {good}/{len(rows)} верно; время: медиана {times[len(times) // 2]:.1f} с, максимум {times[-1]:.1f} с")
    if out:
        lines = ["| № | тип | фраза | команда | инструменты | с | итог | ответ |", "|---|---|---|---|---|---|---|---|"]
        for r in rows:
            lines.append(f"| {r['n']} | {r['kind']} | {r['text']} | {r['handled']} | {r['tools']} | {r['sec']:.1f} | "
                         f"{'ok' if r['ok'] else 'ПРОМАХ'} | {r['reply'].replace('|', '/')} |")
        out.write_text("\n".join(lines) + f"\n\nИтого {good}/{len(rows)}\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
