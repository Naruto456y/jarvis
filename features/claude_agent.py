"""
«Скажи Клоду …»: задачи на компьютере и вопросы Клоду (Claude Sonnet через `claude -p`).

    «скажи клоду открыть проект и поправить README»  -> фон: сразу «Передал Клоду», итог озвучит Джарвис
    «скажи клоду ещё добавь тесты»                   -> продолжает ту же сессию (15 минут, --resume)
    «спроси клода почему небо голубое»               -> вопрос без инструментов, ответ сразу
    «клод, сделай …»                                 -> то же, что «скажи клоду …» (core._claude_first)

Безопасность: подписка, а не API-ключ (ANTHROPIC_API_KEY не передаём), bypassPermissions не используем,
без MCP (нечем слать сообщения), без записи файлов; удаление, выключение, отправка и пароли запрещены и
правилами Клода, и проверкой задачи здесь. С сайта и из навыка Алисы - только вопрос без инструментов.
«Открой клод» по-прежнему запускает приложение (commands.py).
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time

import config
from config import DATA_DIR, ROBOT_HOSTS, ROBOT_SSH, ROBOT_URL
import core
from core import registry, short_answer, current_source, current_woke
from dialog import Question

MODEL = "claude-sonnet-5-5"
TIMEOUT = 180                     # сек на всю задачу (робот по SSH - дольше)
ASK_TIMEOUT = 90
WORK_DIR = DATA_DIR / "claude_work"   # пустая папка: без CLAUDE.md проекта и лишнего контекста
ENABLED = True
LIMITED_SOURCES = {"website", "alice"}  # оттуда только вопрос без инструментов

ALLOWED_TOOLS = ["PowerShell", "Bash", "Read", "Glob", "Grep"]
DISALLOWED_TOOLS = [
    "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch", "Agent",
    *(f"{t}({c} *)" for t in ("PowerShell", "Bash") for c in (
        "Remove-Item", "rm", "del", "rd", "rmdir", "erase", "format", "Format-Volume",
        "Stop-Computer", "Restart-Computer", "shutdown", "git push", "reg delete",
        "Clear-RecycleBin", "Set-ExecutionPolicy")),
]

SYSTEM = (
    "Ты руки голосового помощника Джарвис на Windows-ноутбуке пользователя. Выполни задачу "
    "на компьютере быстро, минимумом шагов (PowerShell). Ничего не удаляй, не выключай "
    "и не перезагружай компьютер, не отправляй сообщения, не меняй системные настройки "
    "безопасности. Если задача опасная или непонятная - ничего не делай и так и скажи. "
    "Ответ: одно-два коротких предложения по-русски без эмодзи и разметки, что сделал "
    "(его озвучат голосом). "
    "Окно самого помощника называется «JARVIS» (процесс pythonw.exe, "
    "main.py): «своё окно», «себя» - это оно. "
    f"Робот: Yahboom Raspbot V2 на Raspberry Pi 5, ssh {ROBOT_SSH} (по ключу; если имя не "
    f"находится - по IP: {', '.join(ROBOT_HOSTS[1:])}), код в /home/pi "
    "(robot_web_final.py, класс Robot из myrobot), окружение ~/giga_env. Веб-API робота: "
    f"{ROBOT_URL} - POST /api/move с JSON cmd (forward, backward, left, right, rotate_left, "
    "rotate_right, stop) и speed 0-255; ещё /api/camera и /api/rgb. Подробности - в "
    r"C:\Users\Yusuf\.claude\projects-details.md. "
    "SSH запускай с -o BatchMode=yes -o ConnectTimeout=5. Движение - коротко "
    "(1-2 секунды) и обязательно остановка моторов в конце; файлы на Pi не меняй."
)
ASK_SYSTEM = ("Ты отвечаешь голосовому помощнику. По-русски, без markdown, списков и эмодзи, "
              "не длиннее двух коротких предложений.")

# опасное не доверяем даже Клоду - отказ ещё до запуска
_DANGER = re.compile(
    r"удал|сотр|стер|очист|формат|выключи (комп|ноут|пк)|перезагруз|отправ|напиши .*(сообщ|письм)|"
    r"пароль|реестр|antivir|антивир|defender|брандмауэр|firewall|купи|оплат|перевед", re.I)
_EMOJI = re.compile("[\U0001F000-\U0001FFFF☀-➿️‍]")
REFUSAL = "Такое не доверю даже Клоду."

_busy = threading.Event()
_session = {"id": None, "until": 0.0}          # сессия Клода для «скажи клоду ещё …»
_CONTINUE = re.compile(r"^(?:ещё|еще|и ещё|и еще|дальше|продолжай|а ещё|а еще)\b[\s,]*")


def is_dangerous(task: str) -> bool:
    return bool(_DANGER.search(task))


def _env():
    return {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}   # подписка, не API


def build_cmd(task: str, resume: str = None, tools: bool = True) -> list:
    """Командная строка `claude -p`. tools=False - просто вопрос: ни одного инструмента."""
    exe = shutil.which("claude") or "claude"
    cmd = [exe, "-p", task, "--model", MODEL, "--effort", "low", "--output-format", "json"]
    if tools:
        cmd += ["--strict-mcp-config", "--setting-sources", "project", "--append-system-prompt", SYSTEM,
                "--allowedTools", *ALLOWED_TOOLS, "--disallowedTools", *DISALLOWED_TOOLS]
        if resume:
            cmd += ["--resume", resume]
    else:
        cmd += ["--tools", "", "--no-session-persistence", "--append-system-prompt", ASK_SYSTEM]
    return cmd


def _run_claude(task: str, resume: str = None, tools: bool = True) -> "tuple[str, str | None]":
    """-> (текст ответа, id сессии). Тесты подменяют эту функцию."""
    if tools:
        WORK_DIR.mkdir(parents=True, exist_ok=True)
    out = subprocess.run(build_cmd(task, resume, tools), cwd=WORK_DIR if tools else tempfile.gettempdir(),
                         env=_env(), capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=TIMEOUT if tools else ASK_TIMEOUT, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        data = json.loads(out.stdout)
    except ValueError:
        raise RuntimeError((out.stderr or out.stdout or "нет ответа").strip()[:200])
    if data.get("is_error"):
        raise RuntimeError(str(data.get("result") or data.get("subtype"))[:200])
    return (data.get("result") or "").strip(), data.get("session_id")


def clean_reply(text: str) -> str:
    said = _EMOJI.sub("", (text or "").replace("`", "").replace("*", "").replace("#", ""))
    return " ".join(said.split()) or "Готово."


def ask(question: str) -> str:
    """Вопрос Клоду без инструментов -> короткий ответ для озвучки."""
    if not shutil.which("claude") and not ENABLED:
        return "Не нашёл Claude Code на компьютере"
    try:
        text, _sid = _run_claude(question, tools=False)
    except subprocess.TimeoutExpired:
        return "Клод долго думает, попробуй ещё раз"
    except Exception as e:
        print(f"[claude] {type(e).__name__}: {e}")
        return "Клод не ответил"
    return clean_reply(text) if text else "Клод не ответил"


def run(task: str, phrase: str, done, resume: bool = False) -> bool:
    """Задача с инструментами в фоне. done(text) вызовется с итогом. False - Клод уже занят."""
    if _busy.is_set():
        return False
    _busy.set()
    sid = _session["id"] if resume and time.time() < _session["until"] else None

    def work():
        try:
            text, new_sid = _run_claude(task, resume=sid)
            said = clean_reply(text)
            if new_sid:
                _session.update(id=new_sid, until=time.time() + config.CLAUDE_SESSION_SEC)
        except subprocess.TimeoutExpired:
            said = "Клод не успел, слишком долго."
        except Exception as e:
            print(f"[claude] {type(e).__name__}: {e}")
            said = "Клод не справился."
        finally:
            _busy.clear()
        done(said)

    threading.Thread(target=work, daemon=True, name="claude").start()
    return True


# ---------- команда ----------
_TELL = ["скажи клод", "передай клод", "попроси клод", "поручи клод"]


@registry.command(_TELL, "Передать задачу Клоду (Claude Sonnet)", "Специальные", priority=101)
def tell_claude(text):
    """«скажи клоду …» -> фон; «скажи клоду ещё …» продолжает сессию. С сайта/Алисы - только вопрос."""
    if not current_woke() or not ENABLED:
        return None
    task = text
    for w in sorted(_TELL, key=len, reverse=True):
        task = re.sub(rf"(?<!\w){re.escape(w)}\w*", " ", task, count=1)
    task = " ".join(task.replace(",", " ").split())
    resume = bool(_CONTINUE.match(task))
    task = _CONTINUE.sub("", task).strip()
    if not task:
        return Question("Что передать Клоду?", template="скажи клоду {answer}")
    if is_dangerous(task):
        return REFUSAL
    source = current_source()
    if source in LIMITED_SOURCES:
        return ask(task)

    def done(said):
        core.announce(short_answer(said, 40), title="Клод", speak=source == "voice")
        if source == "telegram":
            try:
                from features import messenger
                messenger.send_to_owners(said)
            except Exception as e:
                print(f"[claude] Telegram: {e}")

    return "Передал Клоду." if run(task, text, done, resume=resume) else "Клод ещё занят прошлой просьбой."
