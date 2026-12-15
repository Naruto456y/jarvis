"""
Ядро проекта Джарвис.
Реестр команд + handle_command + шина событий + AI fallback.

Конвейер распознавания handle_command (волна 2):
  1. точное совпадение паттерна
  2. синонимы        («вруби лампу»  -> «включи лампу»)
  3. follow-up       («а в Питере?»  -> «погода в питере»)
  4. нечёткий поиск  (опечатки, искажения распознавания)
  5. мозг            (локальная нейросеть с инструментами, brain/); нет её - GigaChat
                     (перефразировать в команду ИЛИ ответить на вопрос)
Шаги 2–5 никогда не запускают опасные команды (risky=True) —
их можно вызвать только точной фразой.
"""

from dotenv import load_dotenv
load_dotenv()  # загружаем .env из корня проекта

import contextvars
import json
import re
from pathlib import Path
import time

import klog
import persona
from persona import name_for
import session
import settings
from ai_cache import cache as ai_cache
from config import (NAME, WAKE_WORDS, AI_COMMANDS_MAX_WORDS, AI_MAX_WORDS, AI_FIX_COMMANDS, AI_FIX_MAX_WORDS,
                    AI_ONLY_ON_ASK, BRAIN_ENABLED)
from nlu import (normalize, apply_synonyms, fuzzy_find, is_question, has_negation,
                 has_latin, fix_mixed_script)
import intent
import dialog
from dialog import Question


import corrector


# ============================================================
#  РЕЕСТР КОМАНД
# ============================================================
class CommandRegistry:
    """Хранит все команды проекта.
    Каждая команда регистрируется через декоратор @registry.command(...)"""

    def __init__(self):
        self.commands = []

    def command(self, patterns, description="", category="Общее", priority=0,
                risky=False, followup=None):
        """risky   — опасная команда: только точная фраза, без fuzzy/синонимов/GigaChat.
        followup — шаблон уточнения для «а в Питере?», например "погода в {arg}"."""
        def decorator(func):
            lowered = [p.lower() for p in patterns]
            alternatives = "|".join(re.escape(p) for p in sorted(lowered, key=len, reverse=True))
            self.commands.append({
                "patterns": lowered,
                "regex": re.compile(r"\b(?:" + alternatives + r")\b"),
                "func": func,
                "description": description,
                "category": category,
                "priority": priority,
                "risky": risky,
                "followup": followup,
                "name": func.__name__,
            })
            self.commands.sort(key=lambda c: -c.get("priority", 0))
            return func
        return decorator

    def get_all(self):
        return list(self.commands)

    # --- пользовательские паттерны (правятся из UI, хранятся в patterns_user.json) ---
    OVERRIDES_FILE = Path(__file__).parent / "patterns_user.json"
    _overrides_loaded = False

    def _rebuild(self, cmd, patterns):
        lowered = [p.strip().lower() for p in patterns if p.strip()]
        alternatives = "|".join(re.escape(p) for p in sorted(lowered, key=len, reverse=True))
        cmd["patterns"] = lowered
        cmd["regex"] = re.compile(r"\b(?:" + alternatives + r")\b") if lowered else re.compile(r"(?!x)x")

    def ensure_overrides(self):
        """Один раз применить сохранённые правки паттернов (после регистрации всех команд)."""
        if self._overrides_loaded or not self.commands:
            return
        self._overrides_loaded = True
        try:
            data = json.loads(self.OVERRIDES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for cmd in self.commands:
            if cmd["name"] in data:
                cmd.setdefault("default_patterns", list(cmd["patterns"]))
                self._rebuild(cmd, data[cmd["name"]])

    def set_patterns(self, name, patterns):
        """Задать паттерны команды (None — вернуть исходные) и сохранить в файл."""
        self.ensure_overrides()
        cmd = next((c for c in self.commands if c["name"] == name), None)
        if not cmd:
            return False
        cmd.setdefault("default_patterns", list(cmd["patterns"]))
        try:
            data = json.loads(self.OVERRIDES_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if patterns is None:
            data.pop(name, None)
            self._rebuild(cmd, cmd["default_patterns"])
        else:
            self._rebuild(cmd, patterns)
            data[name] = cmd["patterns"]
        self.OVERRIDES_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        return True


# Глобальный реестр — единственный на весь проект
registry = CommandRegistry()


# ============================================================
#  ШИНА СОБЫТИЙ
# ============================================================
_subscribers = []


def subscribe(callback):
    """Подписаться на события ядра.
    callback(source: str, text: str, response: str)"""
    if callback not in _subscribers:
        _subscribers.append(callback)


def unsubscribe(callback):
    if callback in _subscribers:
        _subscribers.remove(callback)


def emit_event(source: str, text: str, response: str):
    """Разослать событие всем подписчикам."""
    response = name_for(response)
    for cb in list(_subscribers):
        try:
            cb(source, text, response)
        except Exception as e:
            print(f"[emit_event] Ошибка в подписчике {cb}: {e}")


# Хуки выполненных команд (статистика и т.п.): cb(source, name, text, response).
# name — имя функции команды или "ai" для ответа GigaChat.
_command_hooks = []


def on_command(callback):
    if callback not in _command_hooks:
        _command_hooks.append(callback)


def _run_command_hooks(source, name, text, response):
    for cb in list(_command_hooks):
        try:
            cb(source, name, text, response)
        except Exception as e:
            print(f"[on_command] Ошибка в хуке {cb}: {e}")


# Откуда пришла текущая команда — нужно командам вроде «напомни»
# (напоминание из Telegram вернётся в Telegram).
_source = contextvars.ContextVar("jarvis_source", default="app")


def current_source() -> str:
    return _source.get()


# False — голос без слова «Джарвис» (фон, ТВ): опасные команды вроде «пока» не выполняем.
_woke = contextvars.ContextVar("jarvis_woke", default=True)


def current_woke() -> bool:
    return _woke.get()


def announce(text: str, title: str = NAME, speak: bool = True, notify_user: bool = True):
    """Джарвис говорит сам, без запроса: напоминание, будильник, таймер.
    Сообщение уходит в UI (источник "jarvis"), во всплывашку Windows и в динамики."""
    text = localize(text)
    emit_event("jarvis", "", text)
    if notify_user:
        try:
            from notify import notify
            notify(title, text)
        except Exception as e:
            print(f"[announce] уведомление: {e}")
    if speak:
        try:
            from voice import say
            say(text)
        except Exception as e:
            print(f"[announce] озвучка: {e}")


# ============================================================
#  AI HELPER (GigaChat)
# ============================================================
try:
    from help_manager import GigaChat
    _gig = GigaChat()
    AI_AVAILABLE = True
except ImportError:
    print("[core] help_manager (pycraft-tools) не установлен — ИИ-ответы отключены, "
          "остальное работает. Поставить: pip install pycraft-tools")
    _gig = None
    AI_AVAILABLE = False
except Exception as e:
    print(f"[core] GigaChat недоступен ({e}) — ИИ-ответы отключены, остальное работает")
    _gig = None
    AI_AVAILABLE = False


AI_DOWN = "Нейросеть сейчас недоступна."


def gig_chat(gig, prompt: str) -> str:
    """Токен GigaChat живёт 30 минут, а help_manager берёт его один раз.
    Протух (401) — сбрасываем, chat() возьмёт новый, и пробуем ещё раз."""
    try:
        return gig.chat(prompt)
    except Exception as e:
        if "401" not in str(e) and "expired" not in str(e).lower():
            raise
        gig._token = None
        return gig.chat(prompt)

_CMD_REPLY = re.compile(r"^\s*CMD\s*:\s*(.+?)\s*$", re.I | re.S)


def _commands_hint() -> str:
    """Безопасные команды для GigaChat — только фразы (с описаниями модель путается
    и отвечает описанием): «- включи свет / включи лампу / зажги свет»."""
    lines = []
    for c in registry.commands:
        if c.get("risky"):
            continue
        lines.append("- " + " / ".join(c["patterns"][:3]))
    return "\n".join(lines)


_AI_RULES = (
    "Ниже фразы-команды, которые Джарвис умеет выполнять. Если пользователь просит одну из них "
    "другими словами (перефразирование, сленг, опечатка), ответь ровно одной строкой: "
    "CMD: <фраза из списка> — добавь параметры пользователя (запрос, город, число), "
    "больше ничего не пиши. Если это вопрос или разговор, а не команда — просто ответь, без CMD. "
    "Фразу распознали по голосу: если она бессмысленная, обрывочная или непонятно, чего хотят, "
    "ответь ровно: Не понял.\n"
    "Примеры:\n"
    "«врубай что-нибудь послушать» -> CMD: включи музыку\n"
    "«сделай звук потише» -> CMD: тише\n"
    "«глянь, что там с погодой в Сочи» -> CMD: погода в сочи\n"
    "«какая столица Франции?» -> Париж.\n"
)


def _build_prompt(text: str, context: str, with_commands: bool) -> str:
    parts = [f"Ты голосовой помощник {NAME}. Отвечай кратко и по делу. Без смайликов. "
             f"Ответ — одно короткое предложение, не длиннее {AI_MAX_WORDS} слов."]
    if settings.get("language") == "en":
        parts.append("Отвечай на английском языке.")
    if with_commands:
        parts.append(_AI_RULES + "Команды:\n" + _commands_hint())
    try:
        from features import learning
        known = learning.facts_for_prompt()
    except Exception:
        known = ""
    if known:
        parts.append("Что ты знаешь о пользователе (используй, если спрашивают про него):\n" + known)
    if context:
        parts.append("Предыдущий диалог:\n" + context)
    parts.append("Фраза пользователя: " + text)
    return "\n\n".join(parts)


def short_answer(answer: str, limit: int = None) -> str:
    """Голосом длинное слушать не хочется: не больше limit слов. Первое предложение,
    если оно влезает, иначе первые слова."""
    limit = limit or AI_MAX_WORDS
    words = answer.split()
    if len(words) <= limit:
        return answer
    first = re.split(r"(?<=[.!?])\s", answer, maxsplit=1)[0]
    if len(first.split()) <= limit:
        return first
    return " ".join(words[:limit]).rstrip(",;:—-") + "."


def ai_answer(question: str) -> str:
    """«Спроси …»: просто ответ ИИ, без поиска команд."""
    if not AI_AVAILABLE or _gig is None:
        return "ИИ сейчас недоступен."
    key = "ask:" + normalize(question)
    cached = ai_cache.get(key)
    if cached is None:
        try:
            cached = (gig_chat(_gig, _build_prompt(question, "", with_commands=False)) or "").strip()
        except Exception as e:
            print(f"[ai_answer] {e}")
            return "ИИ не ответил."
        for ch in '*%»`#$"':
            cached = cached.replace(ch, "")
        if cached:
            ai_cache.put(key, cached)
    return short_answer(cached) if cached else "ИИ не ответил."


def ai_ask(text: str, context: str = "") -> str:
    """Спросить GigaChat. Ответ вида «CMD: <команда>» значит, что фраза — команда
    (разбирает handle_command). Одинаковые вопросы берём из кэша (без контекста)."""
    if not AI_AVAILABLE or _gig is None:
        return AI_DOWN
    key = "" if context else normalize(text)
    if key and settings.get("language") != "ru":
        key = f"{settings.get('language')}:{key}"
    cached = ai_cache.get(key)
    if cached is not None:
        return cached
    try:
        with_commands = len(text.split()) <= AI_COMMANDS_MAX_WORDS
        answer = gig_chat(_gig, _build_prompt(text, context, with_commands))
        answer = (answer or "").strip()
        if not answer:
            return AI_DOWN
        if not _CMD_REPLY.match(answer):
            for ch in '*%»`#$"':
                answer = answer.replace(ch, "")
            answer = answer.strip()
        ai_cache.put(key, answer)
        return answer
    except Exception as e:
        print(f"[ai_ask] {e}")
        return AI_DOWN


_LANG_NAMES = {"en": "английский"}


def translate(text: str, lang: str = "en") -> str:
    """Перевести ответ Джарвиса (GigaChat, с кэшем). Не вышло — вернуть как есть."""
    if not text or not AI_AVAILABLE or _gig is None:
        return text
    key = f"tr:{lang}:{text}"
    cached = ai_cache.get(key)
    if cached is not None:
        return cached
    try:
        answer = gig_chat(_gig, f"Переведи на {_LANG_NAMES.get(lang, lang)} язык. "
                           f"Ответь только переводом, без пояснений и кавычек: {text}")
        answer = (answer or "").strip().strip('"«»')
        if answer:
            ai_cache.put(key, answer)
            return answer
    except Exception as e:
        print(f"[translate] {e}")
    return text


def localize(response: str) -> str:
    """В английском режиме переводим русские ответы команд."""
    if settings.get("language") == "ru" or not response or has_latin(response):
        return response
    return translate(response, settings.get("language"))


# ============================================================
#  ХЕЛПЕРЫ
# ============================================================
def remove_wake_words(text: str) -> str:
    # «Джарвис, запиши: ...» -> «запиши: ...»; знаки в конце не трогаем — их печатает «напечатай».
    # По целым словам: «очисти кэш» и «кешбэк» больше не портятся.
    from wake_text import strip_wake
    return strip_wake(text.lower())


def _matching(text: str, allow_risky: bool = True):
    """Команды, чей паттерн встречается в тексте, по убыванию приоритета."""
    for cmd in registry.commands:
        if cmd.get("risky") and not allow_risky:
            continue
        if cmd["regex"].search(text):
            yield cmd


def _exact(text: str, allow_risky: bool = True):
    """Выполнить первую подошедшую команду. -> (cmd, ответ) или None.
    Команда может вернуть None — «не моё», тогда пробуем следующую."""
    for cmd in _matching(text, allow_risky):
        try:
            response = cmd["func"](text)
        except Exception as e:
            print(f"[{cmd['name']}] Ошибка: {e}")
            continue
        if response is not None:
            return cmd, response
    return None


# управление компьютером без «Джарвис», как у Алисы: «громче», «пауза», «дальше», «скролл вниз»
QUICK_CONTROL = {
    "volume_up", "volume_down", "set_volume", "mute", "unmute",
    "music_pause", "music_resume", "music_next", "music_prev",
    "click_left", "click_right", "double_click", "scroll_up", "scroll_down",
    "mouse_up", "mouse_down", "mouse_left", "mouse_right", "minimize_window",
}
QUICK_MAX_WORDS = 4


def quick_control(text: str):
    """Короткая фраза — только команда управления (± одно слово вроде «ну»/«кеш»).
    -> (имя, ответ) или None. Длинную речь (видео, разговор) не трогаем."""
    registry.ensure_overrides()
    q = " ".join(re.sub(r"[^\w\s]", " ", corrector.apply(remove_wake_words(text or ""))).split())
    words = q.split()
    if not words or len(words) > QUICK_MAX_WORDS:
        return None
    for cmd in registry.commands:
        if cmd["name"] not in QUICK_CONTROL:
            continue
        m = cmd["regex"].search(q)
        if not m or len(words) > len(m.group(0).split()) + 1:
            continue
        try:
            resp = cmd["func"](q)
        except Exception as e:
            print(f"[{cmd['name']}] Ошибка: {e}")
            continue
        if resp is not None:
            klog.phrase("RUN", "voice", q, f"{cmd['name']} без «Джарвис»")
            return cmd["name"], resp
    return None


# Группы глаголов: классификатор и нечёткий поиск не должны менять действие на противоположное
# или чужое («удали первую ссылку» -> «открой первую ссылку»). Глагол фразы и глагол найденной
# команды обязаны быть из одной группы; нет глагола из групп - ограничения нет.
_VERB_GROUPS = {
    "delete": "удали удалить удаляй сотри стереть очисти очистить выбрось",
    "open": "открой открыть запусти запустить включи включить покажи показать зайди найди",
    "close": "закрой закрыть выключи выключить отключи отключить заверши завершить останови прикрой выруби",
    "add": "запиши записать создай создать",
    "up": "прибавь увеличь повысь подними погромче громче",
    "down": "убавь уменьши снизь понизь сбавь потише тише приглуши",
}
_VERB_OF = {w: g for g, ws in _VERB_GROUPS.items() for w in ws.split()}


def _verb_group(norm: str):
    for w in norm.split()[:3]:
        if w in _VERB_OF:
            return _VERB_OF[w]
    return None


def verbs_compatible(phrase_norm: str, pattern: str) -> bool:
    a, b = _verb_group(phrase_norm), _verb_group(normalize(pattern))
    return a is None or b is None or a == b


def _understand(clean: str, source: str, sess):
    """Шаги 2–4: синонимы, follow-up, fuzzy. -> (cmd, ответ) или None."""
    norm = normalize(clean)
    if not norm or has_negation(norm):
        return None

    # follow-up: «а в питере»
    followup = sess.resolve_followup(norm)
    if followup:
        hit = _exact(followup, allow_risky=False)
        if hit:
            klog.phrase("FOLLOWUP", source, clean, f"{followup} -> {hit[0]['name']}")
            return hit

    if is_question(norm):
        # «какая пагода»: fuzzy только если паттерн начинается с того же вопросительного слова,
        # иначе «как дела у мамы» превратилось бы в команду
        m = fuzzy_find(norm, registry.commands)
        if m and normalize(m.pattern).split()[0] == norm.split()[0] and verbs_compatible(norm, m.pattern):
            hit = _exact(m.rewritten, allow_risky=False)
            if hit:
                klog.phrase("FUZZY", source, clean, f"{m.pattern!r} {m.score:.2f} -> {hit[0]['name']}")
                return hit
        return _by_meaning(norm, clean, source)   # «что там с погодой»

    # синонимы: «вруби лампу»
    syn = apply_synonyms(norm)
    if syn != norm:
        hit = _exact(syn, allow_risky=False)
        if hit:
            klog.phrase("SYNONYM", source, clean, f"{syn} -> {hit[0]['name']}")
            return hit

    # fuzzy: «включи лапму»
    m = fuzzy_find(syn, registry.commands)
    if m and verbs_compatible(syn, m.pattern):
        hit = _exact(m.rewritten, allow_risky=False)
        if hit:
            klog.phrase("FUZZY", source, clean,
                        f"{m.pattern!r} {m.score:.2f} -> {hit[0]['name']}")
            return hit

    # по смыслу: «а можно погромче», «вруби музон» (идея из Jarvis)
    return _by_meaning(norm, clean, source)


def _by_meaning(norm: str, clean: str, source: str):
    """Шаг 4б: классификатор намерений (rubert-tiny2). -> (cmd, ответ) или None."""
    m = intent.find(norm, registry.commands)
    if not m:
        return None
    if not verbs_compatible(norm, m.pattern):
        klog.phrase("UNKNOWN", source, clean, f"по смыслу {m.pattern!r}, но глагол из другой группы - не выполняю")
        return None
    hit = _exact(m.pattern, allow_risky=False)
    if hit:
        klog.phrase("MEANING", source, clean, f"{m.pattern!r} {m.score:.2f} -> {hit[0]['name']}")
    return hit


def _answer_as_command(answer: str):
    """GigaChat иногда забывает «CMD:» и отвечает самой фразой команды
    («Включи музыку», «узнай погоду | какая погода»). Если короткий ответ
    дословно равен фразе безопасной команды — считаем это командой."""
    if len(answer.split()) > 6:
        return None
    for piece in re.split(r"[|/;\n]", answer):
        phrase = normalize(piece)
        if not phrase:
            continue
        for cmd in registry.commands:
            if not cmd.get("risky") and any(normalize(p) == phrase for p in cmd["patterns"]):
                return phrase
    return None


def _brain(clean: str, source: str, sess, woke: bool, read_only: bool = False, detail: bool = False):
    """Локальная нейросеть с инструментами (brain/). -> (cmd, ответ) или None, если её нет."""
    if not BRAIN_ENABLED:
        return None
    try:
        from brain import agent
        return agent.run(clean, source, sess, woke=woke, read_only=read_only, detail=detail)
    except Exception as e:
        print(f"[brain] {type(e).__name__}: {e}")
        return None


def _ask_ai(clean: str, source: str, sess):
    """Шаг 5. -> (cmd или None, ответ). Мозг (Ollama) -> запасной GigaChat -> «недоступна»."""
    if AI_ONLY_ON_ASK:      # старый режим: нейросеть только по «спроси …» (features/web.py -> ai_answer)
        klog.phrase("UNKNOWN", source, clean, "нейросеть только по «спроси»")
        return None, "Не понял команду. Если это вопрос, скажи «спроси …»."
    hit = _brain(clean, source, sess, woke=current_woke())
    if hit is not None:
        return hit
    from brain import llm
    if llm.mode() == "local":
        klog.phrase("UNKNOWN", source, clean, "локальная нейросеть недоступна")
        return None, AI_DOWN
    norm = normalize(clean)
    ctx = sess.context() if session.looks_like_followup(norm) else ""
    answer = ai_ask(clean, context=ctx) if ctx else ai_ask(clean)
    m = _CMD_REPLY.match(answer)
    rewritten = m.group(1).strip(" \"'«»`.").lower() if m else _answer_as_command(answer)
    if rewritten is None:
        if answer == AI_DOWN:
            klog.phrase("UNKNOWN", source, clean, "нейросеть недоступна")
            return None, AI_DOWN
        klog.phrase("UNKNOWN", source, clean, "ответ: " + answer[:80])
        return None, short_answer(answer)

    hit = _exact(rewritten, allow_risky=False)
    if hit:
        klog.phrase("AI_CMD", source, clean, f"{rewritten!r} -> {hit[0]['name']}")
        _learn_fix(clean, rewritten, source)
        return hit
    klog.phrase("UNKNOWN", source, clean, f"AI предложил {rewritten!r}, но команды нет")
    return None, "Не понял команду."


def _ai_fix(clean: str, source: str, sess):
    """Фраза без «Джарвис» в окне команд (сразу после команды), локально не поняли.
    GigaChat только исправляет её в команду («новая вкладочка» -> «новая вкладка»);
    свободный ответ не озвучиваем — это мог быть фон."""
    if not AI_FIX_COMMANDS or len(clean.split()) > AI_FIX_MAX_WORDS or not AI_AVAILABLE:
        klog.phrase("UNKNOWN", source, clean, "без слова «Джарвис» — GigaChat не спрашиваю")
        return None
    norm = normalize(clean)
    ctx = sess.context() if session.looks_like_followup(norm) else ""
    answer = ai_ask(clean, context=ctx) if ctx else ai_ask(clean)
    m = _CMD_REPLY.match(answer)
    rewritten = m.group(1).strip(" \"'«»`.").lower() if m else _answer_as_command(answer)
    # исправление, а не выдумка: в команде должно остаться слово, похожее на сказанное
    # («вкл муззыку» -> «включи музыку» да; «ребята теай» -> «скролл вниз» — нет, это фон)
    if not rewritten or not _shares_word(norm, normalize(rewritten)):
        klog.phrase("UNKNOWN", source, clean, f"без «Джарвис»: ИИ предложил {rewritten!r} — не похоже, не выполняю")
        return None
    hit = _exact(rewritten, allow_risky=False)
    if hit:
        klog.phrase("AI_FIX", source, clean, f"{rewritten!r} -> {hit[0]['name']}")
        _learn_fix(clean, rewritten, source)
    return hit


_vocab_cache = (0, frozenset())


def _command_vocab():
    """Слова всех команд и синонимов: такое слово не «ошибка распознавания»."""
    global _vocab_cache
    if _vocab_cache[0] != len(registry.commands):
        from nlu import SYNONYMS
        words = set()
        for c in registry.commands:
            for p in c["patterns"]:
                words.update(normalize(p).split())
        for canon, variants in SYNONYMS.items():
            words.add(canon)
            words.update(variants.split())
        _vocab_cache = (len(registry.commands), frozenset(words))
    return _vocab_cache[1]


corrector.vocab = _command_vocab


def _learn_fix(heard: str, right: str, source: str):
    """Пара «услышано -> команда»: со второго раза Джарвис чинит её сам, без GigaChat."""
    try:
        if corrector.note_fix(heard, right):
            klog.phrase("LEARNED_FIX", source, heard, f"теперь это «{right}»")
    except Exception as e:
        print(f"[corrector] {e}")


def _shares_word(a: str, b: str) -> bool:
    from difflib import SequenceMatcher
    return any(SequenceMatcher(None, x, y).ratio() >= 0.6
               for x in a.split() if len(x) >= 3 for y in b.split() if len(y) >= 3)


# «и» / «потом» / «затем» между двумя командами: каждая часть должна сама быть командой
_SPLIT_RE = re.compile(r"\s*,?\s*\b(?:а потом|и потом|потом|затем|после этого|а ещё|а еще|и)\b\s*|\s*[,;]\s*")
NO_SPLIT = {"open_first_link", "add_note", "add_todo", "type_text", "send_message", "translate_free",
            "obsidian_add", "obsidian_idea", "teach_correction", "remember_fact"}


def split_commands(clean: str) -> list:
    """«открой ютуб и найди котиков» -> ["открой ютуб", "найди котиков"]. Не делим, если
    хоть одна часть не команда («включи свет и музыку») или вся фраза — текст для команды
    («запиши: купить хлеб и молоко»)."""
    if not _SPLIT_RE.search(clean):
        return [clean]
    first = next(_matching(clean), None)
    if first is not None and first["name"] in NO_SPLIT:
        return [clean]
    parts = [p.strip(" ,.") for p in _SPLIT_RE.split(clean) if p and p.strip(" ,.")]
    if len(parts) < 2 or not all(next(_matching(p), None) is not None for p in parts):
        return [clean]
    names = [next(_matching(p))["name"] for p in parts]
    if len(set(names)) == 1:                 # «не слышно, сделай погромче» - одна просьба, а не две
        return [parts[0]]
    return parts


# ============================================================
#  ГЛАВНАЯ ФУНКЦИЯ
# ============================================================
# ---------- вопросы Джарвиса и ответы на них (dialog.py) ----------
ASK_TTL = dialog.TTL


def ask_yes_no(on_yes, ttl=ASK_TTL):
    """Команда задала вопрос текстом: следующий «да» вызовет on_yes(), «нет» ответит «Ок»."""
    dialog.set_pending(current_source(), Question("", kind="yes_no", on_answer=lambda _yes: on_yes()), ttl)


def ai_ready() -> bool:
    """Есть чем думать: локальная нейросеть или GigaChat (по выбранному режиму)."""
    try:
        from brain import llm
        mode = llm.mode()
        if BRAIN_ENABLED and llm.available():
            return True
        return mode != "local" and AI_AVAILABLE and _gig is not None
    except Exception:
        return AI_AVAILABLE and _gig is not None


def has_pending(source: str = "voice") -> bool:
    """Джарвис ждёт ответа на вопрос: слово «Джарвис» не нужно (голосовой цикл)."""
    return dialog.peek(source) is not None


def followup_open(source: str = "voice") -> bool:
    """Нейросеть только что ответила: короткий вопрос вдогонку принимается без «Джарвис»."""
    return session.get(source).followup_open()


class _Rerun:
    """Ответ без своего обработчика: исходная фраза + ответ выполняется заново."""
    def __init__(self, phrase):
        self.phrase = phrase


def _covers_command(norm: str) -> bool:
    """Фраза почти целиком - точная фраза какой-то команды («открой ютуб», «громче»)."""
    n = len(norm.split())
    for cmd in registry.commands:
        m = cmd["regex"].search(norm)
        if m and len(m.group(0).split()) >= n - 1:
            return True
    return False


def _answer_question(clean, source):
    """Ответ на вопрос Джарвиса -> строка / Question / _Rerun, или None: это не ответ (вопрос закрыт)."""
    q = dialog.pop(source)                          # любая следующая фраза закрывает вопрос
    if q is None:
        return None
    status, value = dialog.resolve(q, clean, is_command=_covers_command)
    if status == "none":
        return None
    if status == "cancel":
        return "Ок"
    if q.on_answer is None:
        return _Rerun(q.template.format(phrase=q.phrase, answer=clean).strip())
    token = _source.set(source)
    try:
        result = q.on_answer(value)
    finally:
        _source.reset(token)
    return "Ок" if result is None or result == "" and not isinstance(result, Question) else result


_LIST_VERBS = {
    "delete": {"удали", "удалить", "сотри", "убери", "выбрось"},
    "done": {"выполни", "выполнил", "выполнила", "сделал", "сделала", "вычеркни", "отметь", "готово"},
    "read": {"прочитай", "читай", "зачитай", "открой", "покажи", "что в"},
}
_LIST_NOUNS = {"заметку", "заметка", "задачу", "задача", "дело", "пункт", "письмо", "сообщение", "номер",
               "под", "номером", "как", "выполненной", "выполненное", "из", "списка", "его", "ее"}


def _list_reference(clean, sess):
    """«удали вторую», «выполнил первую», «прочитай третье» по последнему показанному списку."""
    shown = sess.last_list()
    if not shown:
        return None
    words = normalize(clean).split()
    if len(words) < 2:
        return None
    verb = next((v for v, vs in _LIST_VERBS.items() if words[0] in vs), None)
    if verb is None or verb not in shown["actions"]:
        return None
    rest = words[1:]
    named = {("note" if w.startswith("заметк") else "mail" if w.startswith(("письм", "сообщен")) else "todo")
             for w in rest if w.startswith(("заметк", "задач", "дел", "письм", "сообщен"))}
    if named and ({"ticktick": "todo"}.get(shown["kind"], shown["kind"]) not in named):
        return None                              # «удали заметку 1» после списка дел - про заметки
    ref = [w for w in rest if w not in _LIST_NOUNS]
    if len(ref) != 1:
        return None
    idx = dialog.parse_index(ref[0], len(shown["items"]))
    if idx is None:
        return None
    return shown["actions"][verb](idx)


def _deliver(source, text, clean, response, name):
    """Ответ на вопрос или ссылку на список: журнал, события, продолжение вопроса."""
    if isinstance(response, Question):
        response.phrase = clean
        dialog.set_pending(source, response)
    klog.phrase("RUN", source, clean, f"{name} -> {str(response)[:70]}")
    emit_event(source, text, response)
    return response


# как STT слышит «Клод»: cloud, claude, клауд, клоуд, клаут…
_CLAUDE_STT = re.compile(r"(?<![\w])(?:cloud|claude|clode|клауд\w*|клоуд\w*|клаут\w*|клод\w*)(?![\w])", re.I)
_CLAUDE_ASK = re.compile(r"^\s*(?:спроси\s+(?:у\s+)?)?клод\s+(?!открой|запусти|включи|закрой)(.+)$")


_CLAUDE_TELL = re.compile(
    r"^(?:(?:скажи|передай|попроси|поручи)\s+клод\s+(?P<a>.+)|"
    r"клод\s+(?P<b>(?:сделай|найди|проверь|посмотри|исправь|поправь|создай|подготовь|разберись|напиши|"
    r"отредактируй|запусти тесты|добавь)\b.+))$")


def _claude_first(clean: str) -> str:
    """«Cloud» в любом написании -> «клод». «Скажи клоду …» и «клод, сделай …» -> «скажи клод …» (задача);
    «клод <вопрос>» и «спроси клода <вопрос>» - первыми: вопрос уходит Клоду, а не расползается по другим
    командам. «Открой клод» остаётся запуском приложения."""
    if not _CLAUDE_STT.search(clean):
        return clean
    text = _CLAUDE_STT.sub("клод", clean)
    flat = " ".join(text.lower().replace(",", " ").split())
    t = _CLAUDE_TELL.match(flat)
    if t:
        return "скажи клод " + (t.group("a") or t.group("b"))
    m = _CLAUDE_ASK.match(flat)
    return "спроси клода " + m.group(1) if m else text


_DETAIL = {"подробнее", "расскажи подробнее", "а подробнее", "давай подробнее", "поподробнее",
           "расскажи поподробнее"}

# личное в ответе (почта, мессенджеры, TickTick): ответ не пишем в журнал и не отдаём облачной нейросети
_private = contextvars.ContextVar("jarvis_private", default=False)


def mark_private():
    """Команда прочитала личное: ответ не уйдёт в GigaChat (перевод, история) и в журнал."""
    _private.set(True)


def risky_match(phrase: str):
    """Опасная команда, которую поймала бы эта фраза, или None (для run_command мозга)."""
    registry.ensure_overrides()
    text = remove_wake_words((phrase or "").strip())
    return next((c for c in _matching(text) if c.get("risky")), None)


def run_phrase(phrase: str, source: str = "app", allow_risky: bool = False):
    """Выполнить фразу как команду (для мозга): -> ответ, Question или None, если команды нет.
    Опасные команды (risky) - только с allow_risky=True, то есть после «да» пользователя."""
    registry.ensure_overrides()
    text = remove_wake_words((phrase or "").strip())
    if not text:
        return None
    sess = session.get(source)
    token, woke = _source.set(source), _woke.set(True)
    try:
        hit = _exact(text, allow_risky=allow_risky) or (None if allow_risky else _understand(text, source, sess))
    finally:
        _woke.reset(woke)
        _source.reset(token)
    if not hit:
        return None
    klog.phrase("RUN", source, text, f"{hit[0]['name']} (через нейросеть)")
    return hit[1]


def _followup_brain(clean, source, sess):
    """Фраза без «Джарвис» сразу после ответа нейросети («а сколько ему лет?»): только чтение."""
    norm = normalize(clean)
    if not sess.followup_open() or len(norm.split()) > 8:
        return None
    if not (is_question(norm) or session.looks_like_followup(norm)):
        return None
    return _brain(clean, source, sess, woke=False, read_only=True)


def handle_command(text: str, source: str = "app", ai: bool = True, _shown: str = None) -> str:
    """Принимает команду от любого интерфейса (см. _handle_command); имя в ответе — как у выбранного ассистента."""
    return name_for(_handle_command(text, source, ai, _shown))


def _handle_command(text: str, source: str = "app", ai: bool = True, _shown: str = None) -> str:
    """
    Принимает команду от любого интерфейса.
    :param source: "app" | "telegram" | "alice" | "website" | "voice"
    :param ai: False — только локальные команды, без нейросети (голос без слова «Джарвис»:
               фоновая речь из телевизора не должна превращаться в команды). Не нашлось — "".
    Возвращает строку; если Джарвис задал вопрос, это dialog.Question (подкласс str).
    """
    if not text or not text.strip():
        return ""
    registry.ensure_overrides()
    shown = _shown or text

    clean = _claude_first(fix_mixed_script(remove_wake_words(text)))
    fixed = corrector.apply(clean)
    if fixed != clean:
        klog.phrase("FIXED", source, clean, f"-> {fixed}")
        clean = fixed
    sess = session.get(source)
    answer = _answer_question(clean, source)
    if isinstance(answer, _Rerun):                  # «найди» -> «котиков» = «найди котиков»
        return handle_command(answer.phrase, source=source, ai=ai, _shown=shown)
    if answer is not None:
        return _deliver(source, shown, clean, answer, "ответ на вопрос")
    token = _source.set(source)
    try:
        answer = _list_reference(clean, sess)       # «удали вторую» по последнему списку
    finally:
        _source.reset(token)
    if answer is not None:
        return _deliver(source, shown, clean, answer, "list_reference")
    from features import robot
    answer = robot.followup(clean)              # «назад» сразу после «робот вперёд» — роботу
    if answer is not None:
        klog.phrase("RUN", source, clean, f"robot_followup -> {answer}")
        emit_event(source, shown, answer)
        return answer
    parts = split_commands(clean)
    if len(parts) > 1:                  # «включи музыку и сделай громче»
        klog.phrase("MULTI", source, clean, " | ".join(parts))
        answers = [handle_command(p, source=source, ai=ai) for p in parts]
        return " ".join(a for a in answers if a)
    token = _source.set(source)
    woke_token = _woke.set(ai)
    priv_token = _private.set(False)
    try:
        hit = None
        if normalize(clean) in _DETAIL and sess.last_brain_text and sess.recent():
            hit = _brain(sess.last_brain_text, source, sess, woke=ai, detail=True)
        hit = hit or _exact(clean) or _understand(clean, source, sess)
        if hit:
            if corrector.note_success(source, clean):
                klog.phrase("LEARNED_FIX", source, clean, "выучено по повтору непонятой фразы")
        else:
            corrector.note_failure(source, clean)
        if not hit and not ai:
            hit = _followup_brain(clean, source, sess) or _ai_fix(clean, source, sess)
            if not hit:
                return ""
        cmd, response = hit if hit else _ask_ai(clean, source, sess)
        private = _private.get() or bool(cmd and cmd.get("private"))
    finally:
        _private.reset(priv_token)
        _woke.reset(woke_token)
        _source.reset(token)

    if isinstance(response, Question):
        response.phrase = clean
        dialog.set_pending(source, response)
    sess.remember(clean, response, cmd.get("followup") if cmd else None, private=private)
    if cmd:
        klog.phrase("RUN", source, clean, f"{cmd['name']} -> "
                    + ("(личное)" if private else (response or "")[:70]))
    _run_command_hooks(source, cmd["name"] if cmd else "ai", clean, "" if private else response)

    if not private and not isinstance(response, Question):
        response = localize(response)
    emit_event(source, shown, response)
    return response


# ============================================================
#  УТИЛИТЫ
# ============================================================
def list_commands():
    """Вывести все зарегистрированные команды."""
    if not registry.commands:
        print("[core] Реестр пуст. Подключи commands.py в main.py.")
        return
    print(f"\n[core] Зарегистрировано команд: {len(registry.commands)}")
    print("=" * 60)
    for cmd in registry.commands:
        patterns = ", ".join(cmd["patterns"])
        print(f"  [{cmd['category']:12}] {cmd['name']:20} ← {patterns}")
    print("=" * 60)


if __name__ == "__main__":
    print("Проверка core.py")
    print("AI доступен:", AI_AVAILABLE)

    def test_sub(source, text, response):
        print(f"  [event] {source}: '{text}' -> '{response}'")

    subscribe(test_sub)

    print("\nТест handle_command:")
    result = handle_command("привет", source="app")
    print(f"  Ответ: {result}")
